#!/usr/bin/env python3
"""Fault campaigns for controller A (spec_faults.md T4, R5, R6).

Subcommands:

* ``run`` builds the run list and writes it before the first run (R6.3), runs
  the determinism checks of R5.2, the clean twins and then the faulted runs,
  in lockstep with the controller in-process (as ``eval_controllers.py``),
  and classifies each faulted run against its twin (R5.3-R5.5). Output:
  ``runs/faults_<UTC>_<campaign>/`` with ``runlist.csv``, ``campaign.csv``
  (one row per completed run, no timing, so a resumed campaign gives the same
  file), ``timing.csv``, ``tables.md`` and ``runs/<run_id>/``.
* ``compare A B`` compares ``periods.csv`` in every non-timing column between
  the runs of two folders, matched by scenario, seed and fault (R3.4, R7.2).
* ``ctl-us DIR...`` prints the pooled ``ctl_us`` p50 of each folder's runs.

Storage (R6.4): every run keeps ``meta.json``, ``summary.json`` and
``result.json``; twins keep ``periods.csv``; a faulted run keeps
``periods.csv.xz`` only if its outcome isn't masked at the campaign's band.
``periods.csv`` of a faulted run is held in memory and written only when it's
kept, so nothing is written and then removed. Any run masked at band b is
masked at every wider band, so the kept files are enough to reclassify the
campaign at a wider band later.

Ctrl-C stops the campaign: runs in progress end at the next period boundary
(sim R7.5) and are marked ``INCOMPLETE``; ``run --resume DIR`` skips the
completed runs and reruns the rest.

Examples::

    .venv/bin/python scripts/fault_campaign.py run --campaign single --jobs 6
    .venv/bin/python scripts/fault_campaign.py run --campaign rate --jobs 6
    .venv/bin/python scripts/fault_campaign.py run --resume runs/faults_<UTC>_single --jobs 6
    .venv/bin/python scripts/fault_campaign.py compare runs/eval_A runs/eval_B
"""

from __future__ import annotations

import argparse
import csv
import functools
import gzip
import io
import json
import lzma
import math
import multiprocessing as mp
import os
import resource
import signal
import sys
import time
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))  # run from the checkout, installed or not

from jn_sim import camera, faults, provenance, runlog, testctl  # noqa: E402
from jn_sim.classical import FAULT_SITES  # noqa: E402
from jn_sim.config import resolve_config  # noqa: E402
from jn_sim.host import Host  # noqa: E402
from jn_sim.link import InProcLink  # noqa: E402
from jn_sim.runlog import PERIOD_COLUMNS, TIMING_COLUMNS, RunLogger  # noqa: E402
from jn_sim.sim import Simulator  # noqa: E402

# --------------------------------------------------------------------------- #
# Defaults (spec_faults.md §3 Defaults)
# --------------------------------------------------------------------------- #
CAMPAIGN_SEED = 20261120
WINDOW = (200, 2000)  # k0 in periods: [2 s, 20 s) of the 30 s episode at 100 Hz
DEV_BAND_DEG = 0.1  # b
DEV_HOLD = 50  # h, periods
TRIALS = 10  # per site and bit (5 sine, 5 random)
RATES = (1e-4, 1e-3, 1e-2)
SEEDS = tuple(range(10))
A_SITES = ("meas", "kf_x", "kf_P", "pid_i", "cmd")
ALL_SITES = A_SITES + ("cmd_bitflip",)
SITES = faults.sites_for(FAULT_SITES)
SINGLE_SCENARIOS = ("track-sine-v1", "track-random-v1")
RATE_SCENARIOS = ("track-sine-v1", "track-random-v1", "track-step-v1")
SHORT = {"track-sine-v1": "sine", "track-random-v1": "random", "track-step-v1": "step",
         "track-static-v1": "static"}
CONTROLLER = "classical"

OUTCOMES = ("masked", "recovered", "lost_reacquired", "lost_not_recovered", "degraded",
            "crash", "not_injected")
RUNLIST_COLUMNS = ["run_id", "kind", "site", "elem", "bit", "bit_class", "trial", "p",
                   "detect", "scenario", "seed", "fault", "twin"]
RESULT_COLUMNS = RUNLIST_COLUMNS + [
    "status", "k0", "outcome", "persistence", "max_dev_deg", "final_dev_deg",
    "extra_losses", "in_view_end", "value_before", "value_after",
    "cmd_invalid", "cmd_clamped", "twin_cmd_invalid", "twin_cmd_clamped",
    "det_fired", "det_first_k", "det_latency", "det_n", "rec_n", "det_false",
    "n_applied", "n_dropped",
    "rms_deg", "max_deg", "d_rms_deg", "d_max_deg", "in_fov", "losses", "unrecovered",
    "reacq_mean_s", "reacq_max_s", "success", "crash_k", "crash", "kept_periods",
    "n_periods", "dev_records",
]
TIMING_FIELDS = ["run_id", "wall_s", "cpu_s", "ctl_us_p50"]


# --------------------------------------------------------------------------- #
# Run list (R6.1-R6.3)
# --------------------------------------------------------------------------- #
def twin_id(scenario: str, seed: int, detect: int) -> str:
    return f"t_{SHORT[scenario]}_s{seed}_d{detect}"


def _twin(scenario: str, seed: int, detect: int) -> dict[str, Any]:
    return {"run_id": twin_id(scenario, seed, detect), "kind": "twin", "site": "", "elem": "",
            "bit": "", "bit_class": "", "trial": "", "p": "", "detect": detect,
            "scenario": scenario, "seed": seed, "fault": "", "twin": ""}


def k0_draw(site: str, bit: int, trial: int, window=WINDOW, seed=CAMPAIGN_SEED) -> int:
    """k of a single fault, uniform over the window, from the campaign seed.

    Keyed by (site, bit, trial), so a subset of the campaign draws the same
    k as the full one, and detector off and on share it."""
    ss = np.random.SeedSequence(seed, spawn_key=(zlib.crc32(site.encode("ascii")), bit, trial))
    return int(np.random.default_rng(ss).integers(window[0], window[1]))


def single_runs(trials: int = TRIALS, seeds=SEEDS, sites=ALL_SITES, bits=None,
                window=WINDOW, detects=(0, 1)) -> list[dict[str, Any]]:
    """R6.1: per site and bit, ``trials`` runs, detector off and on.

    Within a site the runs are ordered by (bit, trial), j = bit * trials +
    trial, and pair = j // 2:

    * the scenario alternates sine, random (j % 2), so each bit gets half of
      each;
    * the element cycles with the pair, so both runs of a pair flip the same
      element and the element isn't tied to the scenario;
    * the seed cycles 0-9 with the pair, shifted by one every 10 pairs, so
      both scenarios see every seed and the seed isn't tied to the element.

    ``cmd_bitflip`` runs with the detector off only: the wire is outside what
    A's detector can see.
    """
    seeds = list(seeds)
    runs = []
    for detect in detects:
        for site in sites:
            if site == "cmd_bitflip" and detect:
                continue
            info = SITES[site]
            for bit in range(info.width):
                if bits is not None and bit not in bits:
                    continue
                for trial in range(trials):
                    j = bit * trials + trial
                    pair = j // 2
                    scenario = SINGLE_SCENARIOS[j % 2]
                    seed = seeds[(pair + pair // len(seeds)) % len(seeds)]
                    elem = pair % info.n_elem
                    k = k0_draw(site, bit, trial, window)
                    runs.append({
                        "run_id": f"s_{site}_b{bit:02d}_t{trial}_d{detect}", "kind": "single",
                        "site": site, "elem": elem, "bit": bit,
                        "bit_class": faults.bit_class(bit, info.width), "trial": trial, "p": "",
                        "detect": detect, "scenario": scenario, "seed": seed,
                        "fault": f"{site}:k={k},elem={elem},bit={bit}",
                        "twin": twin_id(scenario, seed, detect),
                    })
    return runs


def rate_runs(rates=RATES, seeds=SEEDS, sites=ALL_SITES,
              scenarios=RATE_SCENARIOS, detects=(0, 1)) -> list[dict[str, Any]]:
    """R6.2: each site at each rate on sine, random and step, every seed; A's
    five sites again with the detector on."""
    runs = []
    for detect in detects:
        for site in sites:
            if site == "cmd_bitflip" and detect:
                continue
            for p in rates:
                for scenario in scenarios:
                    for seed in seeds:
                        runs.append({
                            "run_id": f"r_{site}_p{p:.0e}_{SHORT[scenario]}_s{seed}_d{detect}",
                            "kind": "rate", "site": site, "elem": "", "bit": "", "bit_class": "",
                            "trial": "", "p": p, "detect": detect, "scenario": scenario,
                            "seed": seed, "fault": f"{site}:p={p!r}",
                            "twin": twin_id(scenario, seed, detect),
                        })
    return runs


def with_twins(faulted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Twins first (R5.1: one per scenario, seed and detector setting), then
    the faulted runs."""
    twins: dict[str, dict] = {}
    for r in faulted:
        twins.setdefault(r["twin"], _twin(r["scenario"], r["seed"], r["detect"]))
    return sorted(twins.values(), key=lambda t: (t["detect"], t["scenario"], t["seed"])) + faulted


# --------------------------------------------------------------------------- #
# One run (in a worker process)
# --------------------------------------------------------------------------- #
class _CampaignLogger(RunLogger):
    """``RunLogger`` with a fixed run directory, ``periods.csv`` held in memory
    and the columns the outcome needs kept as lists.

    :meth:`start` mirrors ``RunLogger.start`` with the CSV going to a buffer;
    the tests check the bytes match a plain ``RunLogger``'s.
    """

    KEEP = ("pan", "tilt", "in_fov", "ctl_flags", "cmd_invalid", "cmd_clamped", "ctl_us")

    def __init__(self, run_dir: Path, *args: Any, **kwargs: Any) -> None:
        super().__init__(run_dir.parent, *args, **kwargs)
        self._fixed_dir = run_dir
        self.cols: dict[str, list] = {c: [] for c in self.KEEP}
        self.csv_text = ""
        self._buf: io.StringIO | None = None

    def _make_run_dir(self, base: str) -> Path:
        self._fixed_dir.mkdir(parents=True, exist_ok=False)
        return self._fixed_dir

    def start(self, controller_meta, trajectory, controller_name) -> None:
        self.run_dir = self._make_run_dir("")
        self._controller_meta = controller_meta
        self._summary = runlog._Summary(
            period_s=self.cfg.loop.period_s, warmup_s=self.warmup_s,
            success_in_fov=self.success_in_fov, fx=self.cfg.intrinsics().fx,
        )
        self._buf = io.StringIO()
        self._csv_fh = self._buf
        self._csv_writer = csv.writer(self._buf)
        self._csv_writer.writerow(PERIOD_COLUMNS)

    def log_period(self, row: dict, events) -> None:
        super().log_period(row, events)
        for c in self.KEEP:
            self.cols[c].append(row[c])

    def finalize(self, status: str, reason: str | None) -> None:
        if self._buf is not None:
            self.csv_text = self._buf.getvalue()
        super().finalize(status, reason)


def _cache_git() -> None:
    """Cache provenance's git lookups in this worker: each run would otherwise
    call git four times. The checkout doesn't change during a campaign."""
    if not hasattr(provenance.git_info, "cache_info"):
        provenance.git_info = functools.lru_cache(maxsize=None)(provenance.git_info)


def _columns(cols: dict[str, list]) -> dict[str, np.ndarray]:
    return {
        "pan": np.asarray(cols["pan"], dtype=float),
        "tilt": np.asarray(cols["tilt"], dtype=float),
        "in_fov": np.asarray(cols["in_fov"], dtype=np.int64),
        "ctl_flags": np.asarray(cols["ctl_flags"], dtype=np.int64),
        "cmd_invalid": np.asarray(cols["cmd_invalid"], dtype=np.int64),
        "cmd_clamped": np.asarray(cols["cmd_clamped"], dtype=np.int64),
        "ctl_us": np.asarray(cols["ctl_us"], dtype=float),
    }


def read_periods(path: Path) -> list[dict[str, str]]:
    """Rows of a ``periods.csv``, ``.csv.gz`` or ``.csv.xz`` as text."""
    opener = {".gz": gzip.open, ".xz": lzma.open}.get(path.suffix, open)
    with opener(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _periods_path(run_dir: Path) -> Path | None:
    for name in ("periods.csv", "periods.csv.xz", "periods.csv.gz"):
        if (run_dir / name).exists():
            return run_dir / name
    return None


_TWINS: dict[str, tuple[dict[str, np.ndarray], dict]] = {}


def load_twin(runs_dir: Path, tid: str) -> tuple[dict[str, np.ndarray], dict]:
    """A twin's columns and result, cached per worker."""
    key = str(runs_dir / tid)
    if key not in _TWINS:
        rows = read_periods(runs_dir / tid / "periods.csv")
        cols = {c: [float(r[c]) for r in rows] for c in _CampaignLogger.KEEP}
        result = json.loads((runs_dir / tid / "result.json").read_text())
        _TWINS[key] = (_columns(cols), result)
    return _TWINS[key]


def deviation_rad(a: dict[str, np.ndarray], b: dict[str, np.ndarray]) -> np.ndarray:
    """d_k (R5.3): the angle between the two camera boresights at the end of
    each period, from the pan and tilt columns, via ``camera.camera_axes``."""
    n = min(len(a["pan"]), len(b["pan"]))
    _, _, fa = camera.camera_axes(a["pan"][:n], a["tilt"][:n])
    _, _, fb = camera.camera_axes(b["pan"][:n], b["tilt"][:n])
    cross = np.linalg.norm(np.cross(fa, fb), axis=-1)
    return np.arctan2(cross, np.sum(fa * fb, axis=-1))  # accurate at small angles


def extra_loss_ks(f_in: np.ndarray, t_in: np.ndarray, k_from: int) -> np.ndarray:
    """Periods k >= k_from with an in-FOV 1 -> 0 transition in the faulted run
    where the twin is in view (R5.4)."""
    n = min(len(f_in), len(t_in))
    k = np.arange(max(1, k_from), n)
    m = (f_in[k - 1] == 1) & (f_in[k] == 0) & (t_in[k] == 1)
    return k[m]


def classify(f: dict[str, np.ndarray], t: dict[str, np.ndarray], *, band_deg: float = DEV_BAND_DEG,
             hold: int = DEV_HOLD, crashed: bool = False) -> dict[str, Any]:
    """Outcome of a single fault against its clean twin (R5.4).

    k0 is the first decision with flag bit 0. With b the band and h the hold:

    * masked: d_k <= b for every k >= k0 and no extra loss;
    * recovered: d exceeded b and, from the last period over b, stayed <= b
      for at least h periods to the episode's end; no extra loss;
    * lost_reacquired: an extra loss, then in view at the end with d settled
      as above;
    * lost_not_recovered: an extra loss, and out of view or d not settled at
      the end;
    * degraded: no extra loss, but d not settled at the end (d > b at the end,
      or back in the band for fewer than h periods);
    * crash: the controller raised (in TCP, ``jn-sim ctl`` drops the
      connection); not a class of R5.4;
    * not_injected: no decision had flag bit 0.

    Persistence is the periods from k0 to the last period with d > b, plus
    one: defined for recovered and reacquired runs, 0 for masked ones.
    """
    out: dict[str, Any] = {"k0": "", "outcome": "not_injected", "persistence": "",
                           "max_dev_deg": "", "final_dev_deg": "", "extra_losses": 0,
                           "in_view_end": "", "n_periods": 0, "dev_records": "[]"}
    flags = f["ctl_flags"]
    hits = np.flatnonzero(flags & protocol_flags.FAULT)
    n = len(flags)
    out["n_periods"] = n
    if hits.size == 0:
        if crashed:
            out["outcome"] = "crash"
        return out
    k0 = int(hits[0])
    d = np.degrees(deviation_rad(f, t))
    extra = extra_loss_ks(f["in_fov"], t["in_fov"], k0)
    records = dev_records(d, k0)
    out.update(k0=k0, max_dev_deg=records[0][1] if records else 0.0,
               final_dev_deg=float(d[-1]) if d.size else 0.0,
               extra_losses=int(extra.size), in_view_end=int(f["in_fov"][-1]),
               dev_records=json.dumps(records))
    if crashed:
        out["outcome"] = "crash"
        return out
    outcome, persistence = outcome_at(records, k0, n, int(extra.size), int(f["in_fov"][-1]),
                                      band_deg, hold)
    out.update(outcome=outcome, persistence=persistence)
    return out


def dev_records(d_deg: np.ndarray, k0: int) -> list[list]:
    """The suffix maxima of d from k0 on: each [k, d_k] with d_k larger than
    every later d. They fix the outcome at every band b: d exceeds b after k0
    iff the largest record does, and the last period over b is the latest
    record over b. Ordered by k, so d descends."""
    dk = d_deg[k0:]
    if dk.size == 0:
        return []
    later_max = np.append(np.maximum.accumulate(dk[::-1])[::-1][1:], -np.inf)
    idx = np.flatnonzero(dk > later_max)
    return [[int(k0 + i), float(dk[i])] for i in idx]


def outcome_at(records: list[list], k0: int, n: int, extra_losses: int, in_view_end: int,
               band_deg: float, hold: int) -> tuple[str, Any]:
    """Outcome and persistence at band b and hold h (R5.4), from the records."""
    over = [k for k, dv in records if dv > band_deg]
    last_over = max(over) if over else None
    settled = last_over is None or (n - 1 - last_over) >= hold
    if extra_losses == 0:
        outcome = "masked" if last_over is None else ("recovered" if settled else "degraded")
    else:
        outcome = "lost_reacquired" if (settled and in_view_end == 1) else "lost_not_recovered"
    if outcome in ("masked", "recovered", "lost_reacquired"):
        # periods from k0 until d stays <= b; 0 if it never left the band
        return outcome, (0 if last_over is None else last_over + 1 - k0)
    return outcome, ""


def detection(flags: np.ndarray, k0: int | None) -> dict[str, Any]:
    """With the detector on (R5.4): whether it fired, after how many periods,
    and whether it fired with no fault pending.

    A single fault is pending from k0 until the first recovery at or after
    k0 (A's recovery re-initialises every state site). A detection before k0
    or after that recovery's decision is a false alarm."""
    det = np.flatnonzero(flags & protocol_flags.DETECT)
    rec = np.flatnonzero(flags & protocol_flags.RECOVER)
    out = {"det_n": int(det.size), "rec_n": int(rec.size), "det_fired": 0, "det_first_k": "",
           "det_latency": "", "det_false": 0}
    if k0 is None:
        out["det_false"] = int(det.size)
        return out
    after = det[det >= k0]
    if after.size:
        out.update(det_fired=1, det_first_k=int(after[0]), det_latency=int(after[0] - k0))
    rec_after = rec[rec >= k0]
    end = int(rec_after[0]) if rec_after.size else len(flags)
    out["det_false"] = int(np.count_nonzero((det < k0) | (det > end)))
    return out


class protocol_flags:  # noqa: N801 - a namespace for the CMD flag bits (sim R8.11)
    FAULT = 1
    DETECT = 2
    RECOVER = 4


def _summary_metrics(summary: dict) -> dict[str, Any]:
    o = summary["overall"]
    err, mis = o["error"], o["mission"]
    return {
        "rms_deg": err["rms_deg"], "max_deg": err["max_deg"], "in_fov": mis["in_fov_fraction"],
        "losses": mis["target_losses"], "unrecovered": mis["unrecovered_losses"],
        "reacq_mean_s": mis["reacquire_mean_s"], "reacq_max_s": mis["reacquire_max_s"],
        "success": int(bool(mis["success"])), "cmd_invalid": o["cmd_invalid"],
        "cmd_clamped": o["cmd_clamped"],
    }


def _rename_aside(run_dir: Path) -> None:
    """Keep an earlier, incomplete attempt's folder under another name."""
    n = 1
    while True:
        aside = run_dir.with_name(f"{run_dir.name}.incomplete{n}")
        if not aside.exists():
            run_dir.rename(aside)
            return
        n += 1


def _write_json_atomic(path: Path, obj: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def execute(job: dict[str, Any]) -> dict[str, Any]:
    """One lockstep in-process run, classified against its twin; writes
    ``result.json`` last, so its presence marks a completed run."""
    _cache_git()
    cdir = Path(job["campaign_dir"])
    settings = job["settings"]
    run_dir = cdir / job.get("subdir", "runs") / job["run_id"]
    if run_dir.exists():
        _rename_aside(run_dir)
    resolved = resolve_config(scenario=job["scenario"], sets=list(settings.get("sets", [])),
                              seed=int(job["seed"]), duration=settings.get("duration"))
    cfg = resolved.config
    params = {"detect": 1} if int(job["detect"]) else {}
    spec = faults.parse_spec(job["fault"]) if job["fault"] else None
    ctl = testctl.make_controller(CONTROLLER, params, fault=spec)
    injector = getattr(ctl, "injector", None)
    repeat = int(job.get("repeat", 1))
    fault_meta = None
    if spec is not None:
        injector.repeat = repeat  # 2: the null fault of R5.2
        fault_meta = spec.to_dict() if repeat == 1 else {**spec.to_dict(), "repeat": repeat}
    link = InProcLink(ctl)
    link.controller_meta = provenance.controller_metadata(CONTROLLER, ctl.params, fault=fault_meta)
    logger = _CampaignLogger(
        run_dir, cfg, seed=cfg.run.seed, scenario=resolved.scenario,
        overrides=resolved.overrides, scenario_exact=resolved.scenario_exact,
        endpoint_type="inproc", warmup_s=cfg.run.warmup_s, success_in_fov=cfg.run.success_in_fov,
    )
    cpu0, wall0 = time.process_time(), time.perf_counter()
    crash = ""
    try:
        res = Simulator(cfg, cfg.run.seed).run(
            "lockstep", link, episodes=1, duration_s=cfg.run.episode_length_s, host=Host(),
            logger=logger,
        )
        status = res.status
    except Exception as exc:  # noqa: BLE001 - a crashing controller is an outcome
        status, crash = "crash", f"{type(exc).__name__}: {exc}"
    cpu, wall = time.process_time() - cpu0, time.perf_counter() - wall0
    base = {k: job[k] for k in RUNLIST_COLUMNS}
    if status not in ("completed", "crash"):
        if logger.run_dir is not None:
            (run_dir / "INCOMPLETE").write_text(f"{status}\n", encoding="utf-8")
        return {**base, "status": status}

    cols = _columns(logger.cols)
    summary = logger.summary or json.loads((run_dir / "summary.json").read_text())
    row: dict[str, Any] = {**base, "status": status, "crash": crash,
                           **_summary_metrics(summary)}
    if crash:
        row["crash_k"] = len(cols["pan"])  # the decision that raised
    if injector is not None:
        row["n_applied"], row["n_dropped"] = injector.n_applied, injector.n_dropped
        if job["kind"] == "single" and injector.log:
            row["value_before"], row["value_after"] = repr(injector.log[0][3]), repr(injector.log[0][4])
    if job["kind"] == "twin":
        (run_dir / "periods.csv").write_text(logger.csv_text, encoding="utf-8", newline="")
        row.update(det_n=int(np.count_nonzero(cols["ctl_flags"] & protocol_flags.DETECT)),
                   rec_n=int(np.count_nonzero(cols["ctl_flags"] & protocol_flags.RECOVER)),
                   kept_periods=1)
    else:
        twin, tres = load_twin(cdir / job.get("twin_dir", "runs"), job["twin"])
        t_n = len(cols["pan"])
        row["twin_cmd_invalid"] = int(twin["cmd_invalid"][:t_n].sum())
        row["twin_cmd_clamped"] = int(twin["cmd_clamped"][:t_n].sum())
        row["d_rms_deg"] = _diff(row["rms_deg"], tres["rms_deg"])
        row["d_max_deg"] = _diff(row["max_deg"], tres["max_deg"])
        if job["kind"] in ("single", "check"):
            out = classify(f=cols, t=twin, band_deg=settings["band_deg"], hold=settings["hold"],
                           crashed=bool(crash))
            row.update(out)
            if int(job["detect"]):
                row.update(detection(cols["ctl_flags"], out["k0"] if out["k0"] != "" else None))
            masked = out["outcome"] == "masked"
        else:  # rate (R5.5)
            d = deviation_rad(cols, twin)
            extra = extra_loss_ks(cols["in_fov"], twin["in_fov"], 0)
            masked = not crash and extra.size == 0 and not np.any(d > math.radians(settings["band_deg"]))
            row.update(max_dev_deg=float(np.degrees(d.max())) if d.size else 0.0,
                       final_dev_deg=float(np.degrees(d[-1])) if d.size else 0.0,
                       extra_losses=int(extra.size), in_view_end=int(cols["in_fov"][-1]),
                       outcome="crash" if crash else ("masked" if masked else "changed"),
                       det_n=int(np.count_nonzero(cols["ctl_flags"] & protocol_flags.DETECT)),
                       rec_n=int(np.count_nonzero(cols["ctl_flags"] & protocol_flags.RECOVER)))
        keep = job.get("keep_periods") or not masked
        if keep:
            # xz: about 340 kB a run against 420 kB for gzip, to keep the
            # campaign folder under 2 GB (R6.4).
            with lzma.open(run_dir / "periods.csv.xz", "wt", encoding="utf-8", newline="") as fh:
                fh.write(logger.csv_text)
        row["kept_periods"] = int(bool(keep))
    ctl_us = cols["ctl_us"]
    ctl_us = ctl_us[np.isfinite(ctl_us)]
    row["_timing"] = {"run_id": job["run_id"], "wall_s": round(wall, 4), "cpu_s": round(cpu, 4),
                      "ctl_us_p50": float(np.median(ctl_us)) if ctl_us.size else ""}
    _write_json_atomic(run_dir / "result.json", row)
    return row


def _diff(a: Any, b: Any) -> Any:
    if a is None or b is None or a == "" or b == "":
        return ""
    return float(a) - float(b)


# --------------------------------------------------------------------------- #
# The campaign (main process)
# --------------------------------------------------------------------------- #
def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _rel(path: Path) -> str:
    """A path relative to the repository where possible (no local paths in
    anything a document quotes)."""
    try:
        return str(Path(path).resolve().relative_to(_REPO))
    except ValueError:
        return str(path)


def _write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: _cell(r.get(c, "")) for c in columns})


def _cell(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, bool):
        return str(int(x))
    if isinstance(x, float):
        return "nan" if math.isnan(x) else repr(x)
    return str(x)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def checks_runs(window=WINDOW) -> list[dict[str, Any]]:
    """R5.2's determinism checks: a clean twin run twice, and a null fault
    (the same bit flipped twice in the same decision) per site, detector off
    and, for A's sites, on."""
    k = (window[0] + window[1]) // 2
    jobs = [_twin("track-sine-v1", 0, 0), {**_twin("track-sine-v1", 0, 0), "run_id": "rerun_t_sine_s0_d0"},
            _twin("track-sine-v1", 0, 1)]
    for detect in (0, 1):
        for site in ALL_SITES:
            if site == "cmd_bitflip" and detect:
                continue
            bit = SITES[site].width - 2  # the top exponent bit: the largest change
            jobs.append({**_twin("track-sine-v1", 0, detect), "run_id": f"null_{site}_d{detect}",
                         "kind": "check", "site": site, "elem": 0, "bit": bit,
                         "bit_class": faults.bit_class(bit, SITES[site].width),
                         "fault": f"{site}:k={k},elem=0,bit={bit}",
                         "twin": twin_id("track-sine-v1", 0, detect), "repeat": 2,
                         "keep_periods": True})
    return jobs


def nontiming_equal(a_rows: list[dict[str, str]], b_rows: list[dict[str, str]],
                    ignore: set[str] = frozenset()) -> tuple[bool, str]:
    """Compare two runs' rows in every non-timing column, as written (the
    logger writes floats with repr, so equal text is equal bits)."""
    if len(a_rows) != len(b_rows):
        return False, f"{len(a_rows)} rows against {len(b_rows)}"
    cols = [c for c in PERIOD_COLUMNS if c not in TIMING_COLUMNS and c not in ignore]
    for i, (ra, rb) in enumerate(zip(a_rows, b_rows)):
        for c in cols:
            if ra[c] != rb[c]:
                return False, f"first difference at row {i} (k={ra['k']}), column {c}: {ra[c]} / {rb[c]}"
    return True, "identical"


def evaluate_checks(cdir: Path) -> dict[str, Any]:
    """R5.2 on the check runs: identical twins; null faults identical to the
    twin in every non-timing column, apart from flag bit 0 in one decision."""
    runs = cdir / "checks"
    out: dict[str, Any] = {}
    twin = read_periods(runs / "t_sine_s0_d0" / "periods.csv")
    ok, why = nontiming_equal(twin, read_periods(runs / "rerun_t_sine_s0_d0" / "periods.csv"))
    out["twin_rerun"] = {"pass": ok, "detail": why}
    twin1 = read_periods(runs / "t_sine_s0_d1" / "periods.csv")
    for p in sorted(runs.glob("null_*")):
        rows = read_periods(_periods_path(p))
        ref = twin1 if p.name.endswith("_d1") else twin
        ok, why = nontiming_equal(rows, ref, ignore={"ctl_flags"})
        flagged = [i for i, r in enumerate(rows) if r["ctl_flags"] != ref[i]["ctl_flags"]]
        flags_ok = len(flagged) == 1 and int(rows[flagged[0]]["ctl_flags"]) == 1
        out[p.name] = {"pass": ok and flags_ok, "detail": why,
                       "flag_rows": flagged[:5]}
    out["pass"] = all(v["pass"] for v in out.values() if isinstance(v, dict))
    return out


def _run_jobs(jobs: list[dict], n_jobs: int, on_done, stop_after: int | None = None) -> bool:
    """Run jobs, in-process (n_jobs == 1) or in a spawn pool. Returns False if
    the campaign was interrupted (Ctrl-C)."""
    done = 0
    if n_jobs <= 1:
        try:
            for job in jobs:
                row = execute(job)
                on_done(job, row)
                done += 1
                if row.get("status") == "interrupted":
                    return False  # Ctrl-C reached the simulator (sim R7.5)
                if stop_after is not None and done >= stop_after:
                    raise KeyboardInterrupt  # test hook
        except KeyboardInterrupt:
            return False
        return True
    ex = ProcessPoolExecutor(max_workers=n_jobs, mp_context=mp.get_context("spawn"))
    pending = {ex.submit(execute, job): job for job in jobs}
    interrupted = False
    try:
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for fut in finished:
                job = pending.pop(fut)
                try:
                    row = fut.result()
                except BaseException as exc:  # noqa: BLE001 - a broken worker or Ctrl-C there
                    row = {**{k: job[k] for k in RUNLIST_COLUMNS}, "status": f"error: {exc!r}"}
                on_done(job, row)
                done += 1
                if row.get("status") == "interrupted":
                    interrupted = True
                if stop_after is not None and done >= stop_after:
                    raise KeyboardInterrupt  # test hook
            if interrupted:
                raise KeyboardInterrupt
    except KeyboardInterrupt:
        interrupted = True
        for fut in pending:
            fut.cancel()
        # Forward Ctrl-C to the workers, in case it reached only this process:
        # a run in progress ends at its next period boundary (sim R7.5).
        for child in mp.active_children():
            try:
                os.kill(child.pid, signal.SIGINT)
            except OSError:
                pass
        try:
            for fut in list(pending):
                if not fut.cancelled():
                    try:
                        row = fut.result()
                        on_done(pending[fut], row)
                    except BaseException:  # noqa: BLE001
                        pass
        except KeyboardInterrupt:
            pass
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    return not interrupted


def _settings(args) -> dict[str, Any]:
    return {"campaign": args.campaign, "trials": args.trials, "seeds": list(args.seeds),
            "rates": list(args.rates), "sites": list(args.sites),
            "bits": None if args.bits is None else list(args.bits),
            "detects": list(args.detect),
            "window": list(args.window), "band_deg": args.band, "hold": args.hold,
            "duration": args.duration, "sets": [], "campaign_seed": CAMPAIGN_SEED,
            "checks": not args.no_checks}


def build_runlist(settings: dict[str, Any]) -> list[dict[str, Any]]:
    camp = settings["campaign"]
    bits = None if settings["bits"] is None else set(settings["bits"])
    detects = tuple(settings.get("detects", (0, 1)))
    if camp == "single":
        faulted = single_runs(settings["trials"], settings["seeds"], settings["sites"], bits,
                              tuple(settings["window"]), detects)
    elif camp == "rate":
        faulted = rate_runs(settings["rates"], settings["seeds"], settings["sites"],
                            detects=detects)
    else:
        raise ValueError(f"unknown campaign {camp!r}")
    return with_twins(faulted)


def collect(cdir: Path, runlist: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Completed results in run-list order, their timings, and the runs not
    completed."""
    rows, timing, missing = [], [], []
    for r in runlist:
        p = cdir / "runs" / r["run_id"] / "result.json"
        if p.exists():
            res = json.loads(p.read_text())
            timing.append(res.pop("_timing", {"run_id": r["run_id"]}))
            rows.append(res)
        else:
            marker = cdir / "runs" / r["run_id"] / "INCOMPLETE"
            missing.append({**r, "status": marker.read_text().strip() if marker.exists() else "not run"})
    return rows, timing, missing


def cmd_run(args) -> int:
    t_start = time.time()
    if args.resume:
        cdir = Path(args.resume)
        info = json.loads((cdir / "campaign.json").read_text())
        settings = info["settings"]
        runlist = [_typed(r) for r in _read_csv(cdir / "runlist.csv")]
    else:
        settings = _settings(args)
        runlist = build_runlist(settings)
        base = Path(args.out) / f"faults_{_stamp()}_{settings['campaign']}{('_' + args.tag) if args.tag else ''}"
        cdir = base
        n = 1
        while cdir.exists():
            n += 1
            cdir = Path(f"{base}_{n}")
        (cdir / "runs").mkdir(parents=True)
        g = provenance.git_info(str(_REPO))
        info = {"settings": settings, "start_utc": _stamp(), "git_sha": g["sha"],
                "git_dirty": g["dirty"], "python": sys.version.split()[0],
                "numpy": np.__version__, "controller": CONTROLLER, "jobs": args.jobs,
                "runs": len(runlist)}
        _write_json_atomic(cdir / "campaign.json", info)
        # R6.3: the full run list, before the first run.
        _write_csv(cdir / "runlist.csv", runlist, RUNLIST_COLUMNS)
    print(f"campaign: {_rel(cdir)} ({len(runlist)} runs)", flush=True)

    progress = {"done": 0, "t0": time.time()}
    todo_total = [0]

    def on_done(job, row) -> None:
        progress["done"] += 1
        d = progress["done"]
        if d % max(1, args.progress) == 0 or d == todo_total[0]:
            el = time.time() - progress["t0"]
            eta = el / d * (todo_total[0] - d)
            print(f"  {d}/{todo_total[0]} runs, {el / 60:.1f} min, eta {eta / 60:.1f} min "
                  f"(last: {row['run_id']} {row.get('status')} {row.get('outcome', '')})", flush=True)

    jobs_common = {"campaign_dir": str(cdir), "settings": settings}
    ok = True
    if settings.get("checks", True) and not (cdir / "determinism.json").exists():
        cjobs = [{**j, **jobs_common, "subdir": "checks"} for j in checks_runs(tuple(settings["window"]))]
        # The null faults need their twins' periods.csv: twins first.
        twins_c = [j for j in cjobs if j["kind"] == "twin"]
        rest = [j for j in cjobs if j["kind"] != "twin"]
        todo_total[0] = len(cjobs)
        ok = _run_jobs(twins_c, args.jobs, on_done)
        if ok:
            for j in rest:
                j["campaign_dir"] = str(cdir)
            ok = _run_checks(rest, cdir, args.jobs, on_done)
        if not ok:
            print("interrupted during the determinism checks", flush=True)
            return 130
        res = evaluate_checks(cdir)
        _write_json_atomic(cdir / "determinism.json", res)
        print(f"R5.2 determinism checks: {'pass' if res['pass'] else 'FAIL'}", flush=True)
        if not res["pass"]:
            print(json.dumps(res, indent=1), flush=True)
            return 1

    done_ids = {r["run_id"] for r in runlist if (cdir / "runs" / r["run_id"] / "result.json").exists()}
    twins = [r for r in runlist if r["kind"] == "twin" and r["run_id"] not in done_ids]
    faulted = [r for r in runlist if r["kind"] != "twin" and r["run_id"] not in done_ids]
    progress["done"] = 0
    progress["t0"] = time.time()
    todo_total[0] = len(twins) + len(faulted)
    if done_ids:
        print(f"resuming: {len(done_ids)} runs done, {todo_total[0]} to run", flush=True)
    stop_after = args.stop_after
    if twins:
        ok = _run_jobs([{**r, **jobs_common} for r in twins], args.jobs, on_done, stop_after)
    if ok and faulted:
        twin_ok = {r["run_id"] for r in runlist if r["kind"] == "twin"
                   and (cdir / "runs" / r["run_id"] / "result.json").exists()}
        runnable = [r for r in faulted if r["twin"] in twin_ok]
        left = None if stop_after is None else max(1, stop_after - progress["done"])
        ok = _run_jobs([{**r, **jobs_common} for r in runnable], args.jobs, on_done, left)

    rows, timing, missing = collect(cdir, runlist)
    _write_csv(cdir / "campaign.csv", rows, RESULT_COLUMNS)
    _write_csv(cdir / "timing.csv", timing, TIMING_FIELDS)
    _write_csv(cdir / "incomplete.csv", missing, RUNLIST_COLUMNS + ["status"])
    (cdir / "tables.md").write_text(tables_md(rows, settings), encoding="utf-8")
    wall = time.time() - t_start
    cpu = sum(r.ru_utime + r.ru_stime for r in (resource.getrusage(resource.RUSAGE_SELF),
                                                 resource.getrusage(resource.RUSAGE_CHILDREN)))
    status = {"finished_utc": _stamp(), "interrupted": not ok, "completed": len(rows),
              "incomplete": len(missing), "wall_s_this_invocation": round(wall, 1),
              "cpu_s_this_invocation": round(cpu, 1),
              "cpu_s_runs_total": round(sum(float(t.get("cpu_s") or 0) for t in timing), 1)}
    hist = cdir / "invocations.jsonl"
    with hist.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(status) + "\n")
    print(json.dumps(status), flush=True)
    print(f"written: {_rel(cdir / 'campaign.csv')}", flush=True)
    return 130 if not ok else (0 if not missing else 1)


def _run_checks(rest: list[dict], cdir: Path, n_jobs: int, on_done) -> bool:
    # The check runs classify against twins under checks/, so point their
    # twin lookup there.
    for j in rest:
        j["campaign_dir"] = str(cdir)
        j["twin_dir"] = "checks"
    return _run_jobs(rest, n_jobs, on_done)


def _typed(r: dict[str, str]) -> dict[str, Any]:
    """A run-list row read back from CSV, with its numbers as numbers."""
    out: dict[str, Any] = dict(r)
    for key in ("elem", "bit", "trial", "detect", "seed"):
        if out.get(key, "") != "":
            out[key] = int(out[key])
    if out.get("p", "") != "":
        out["p"] = float(out["p"])
    return out


# --------------------------------------------------------------------------- #
# Tables (R9.1, R9.2), in the campaign folder
# --------------------------------------------------------------------------- #
def _share_table(rows: list[dict], key, keys: list, title: str) -> str:
    lines = [f"### {title}", "", "| " + " | ".join(["group", "n"] + list(OUTCOMES[:6])) + " |",
             "|" + "---|" * (8) ]
    for k in keys:
        g = [r for r in rows if key(r) == k]
        if not g:
            continue
        n = len(g)
        cells = [f"{100.0 * sum(1 for r in g if r['outcome'] == o) / n:.1f}" for o in OUTCOMES[:6]]
        lines.append("| " + " | ".join([str(k), str(n)] + cells) + " |")
    return "\n".join(lines) + "\n"


def tables_md(rows: list[dict], settings: dict) -> str:
    """Outcome shares (per cent) by site, by site and bit class (single), and
    mission metrics per site and rate (rate)."""
    out = [f"# Campaign tables ({settings['campaign']})", ""]
    if settings["campaign"] == "single":
        single = [r for r in rows if r["kind"] == "single"]
        for det in (0, 1):
            g = [r for r in single if int(r["detect"]) == det]
            if not g:
                continue
            out.append(_share_table(g, lambda r: r["site"], list(ALL_SITES),
                                    f"Outcome shares (%) by site, detect={det}"))
            out.append(_share_table(g, lambda r: (r["site"], r["bit_class"]),
                                    [(s, c) for s in ALL_SITES for c in ("sign", "exponent", "mantissa")],
                                    f"Outcome shares (%) by site and bit class, detect={det}"))
    else:
        lines = ["### Rate runs against their twins", "",
                 "| site | p | detect | n | Δrms mean (deg) | Δmax mean (deg) | extra losses | "
                 "unrecovered | success | applied | dropped | cmd_invalid | cmd_clamped | detections | crashes |",
                 "|" + "---|" * 15]
        rate = [r for r in rows if r["kind"] == "rate"]
        for det in (0, 1):
            for site in ALL_SITES:
                for p in settings["rates"]:
                    g = [r for r in rate if r["site"] == site and float(r["p"]) == p
                         and int(r["detect"]) == det]
                    if not g:
                        continue

                    def mean(key):
                        v = [float(r[key]) for r in g if r.get(key, "") not in ("", None)]
                        return sum(v) / len(v) if v else float("nan")

                    def tot(key):
                        return sum(int(r.get(key) or 0) for r in g)

                    lines.append(
                        f"| {site} | {p:g} | {det} | {len(g)} | {mean('d_rms_deg'):.3f} | "
                        f"{mean('d_max_deg'):.3f} | {tot('extra_losses')} | {tot('unrecovered')} | "
                        f"{sum(int(r['success']) for r in g)}/{len(g)} | {tot('n_applied')} | "
                        f"{tot('n_dropped')} | {tot('cmd_invalid')} | {tot('cmd_clamped')} | "
                        f"{tot('det_n')} | {sum(1 for r in g if r['outcome'] == 'crash')} |")
        out.append("\n".join(lines) + "\n")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# compare, ctl-us
# --------------------------------------------------------------------------- #
def _run_dirs(folder: Path, with_detect: bool = True) -> dict[tuple, Path]:
    """Run directories under a folder, keyed by (scenario, seed, fault and,
    unless ``with_detect`` is False, the detector setting)."""
    out: dict[tuple, Path] = {}
    for meta_p in sorted(folder.rglob("meta.json")):
        meta = json.loads(meta_p.read_text())
        fault = (meta.get("controller") or {}).get("fault")
        params = (meta.get("controller") or {}).get("params") or {}
        key = (meta.get("scenario"), meta.get("seed"), json.dumps(fault, sort_keys=True),
               int(params.get("detect", 0) or 0) if with_detect else "any")
        if key in out:
            raise SystemExit(f"two runs with the same scenario, seed, fault and detect: "
                             f"{_rel(out[key])}, {_rel(meta_p.parent)}")
        out[key] = meta_p.parent
    return out


def cmd_compare(args) -> int:
    a = _run_dirs(Path(args.a), not args.any_detect)
    b = _run_dirs(Path(args.b), not args.any_detect)
    keys = sorted(set(a) | set(b), key=str)
    n_same = n_diff = n_missing = 0
    for key in keys:
        if key not in a or key not in b:
            n_missing += 1
            print(f"missing on one side: {key}")
            continue
        pa, pb = _periods_path(a[key]), _periods_path(b[key])
        if pa is None or pb is None:
            n_missing += 1
            print(f"no periods.csv: {key}")
            continue
        ok, why = nontiming_equal(read_periods(pa), read_periods(pb))
        if ok:
            n_same += 1
        else:
            n_diff += 1
            print(f"DIFFERENT {key}: {why}")
        if args.verbose:
            print(f"{'same' if ok else 'diff'}  {key[0]} seed {key[1]} detect {key[3]} fault {key[2]}")
    print(f"{n_same} identical, {n_diff} different, {n_missing} unmatched "
          f"(every non-timing column of periods.csv; timing columns: {', '.join(sorted(TIMING_COLUMNS))})")
    return 0 if n_diff == 0 and n_missing == 0 else 1


def cmd_ctl_us(args) -> int:
    for folder in args.folders:
        vals = []
        for meta_p in sorted(Path(folder).rglob("meta.json")):
            p = _periods_path(meta_p.parent)
            if p is None:
                continue
            for r in read_periods(p):
                if r["ctl_us"] not in ("", "nan"):
                    vals.append(float(r["ctl_us"]))
        v = np.asarray(vals)
        print(f"{_rel(Path(folder))}: {v.size} periods, ctl_us p50 {np.median(v):.2f}, "
              f"mean {v.mean():.2f}, p99 {np.percentile(v, 99):.1f}")
    return 0


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="run a campaign (R6.1 single, R6.2 rate)")
    p.add_argument("--campaign", choices=("single", "rate"))
    p.add_argument("--resume", metavar="DIR", help="resume a campaign folder")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out", default=str(_REPO / "runs"))
    p.add_argument("--tag")
    p.add_argument("--trials", type=int, default=TRIALS)
    p.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    p.add_argument("--rates", type=float, nargs="+", default=list(RATES))
    p.add_argument("--sites", nargs="+", default=list(ALL_SITES), choices=list(ALL_SITES))
    p.add_argument("--bits", type=int, nargs="+", help="only these bit positions (smoke runs)")
    p.add_argument("--detect", type=int, nargs="+", default=[0, 1], choices=[0, 1],
                   help="detector settings to run (default both)")
    p.add_argument("--window", type=int, nargs=2, default=list(WINDOW), metavar=("K_LO", "K_HI"))
    p.add_argument("--band", type=float, default=DEV_BAND_DEG, help="dev_band_deg")
    p.add_argument("--hold", type=int, default=DEV_HOLD, help="dev_hold, periods")
    p.add_argument("--duration", type=float, help="episode length in s (tests only)")
    p.add_argument("--no-checks", action="store_true", help="skip the R5.2 checks (tests only)")
    p.add_argument("--progress", type=int, default=100, help="print every N runs")
    p.add_argument("--stop-after", type=int, help=argparse.SUPPRESS)  # test hook: Ctrl-C after N runs
    p = sub.add_parser("compare", help="compare periods.csv between two folders (R3.4, R7.2)")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--any-detect", action="store_true",
                   help="match runs regardless of the detector setting (R4.4 against R3.4)")
    p = sub.add_parser("ctl-us", help="pooled ctl_us p50 per folder")
    p.add_argument("folders", nargs="+")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        if not args.resume and not args.campaign:
            ap.error("run needs --campaign or --resume")
        return cmd_run(args)
    if args.cmd == "compare":
        return cmd_compare(args)
    if args.cmd == "ctl-us":
        return cmd_ctl_us(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
