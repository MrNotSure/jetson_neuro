#!/usr/bin/env python3
"""Board runs of the fault study (spec_faults.md T6: R7 and R8).

The controller runs as ``jn-sim ctl … --once`` on the Jetson (or, with
``--local``, on this machine), and the simulator runs here, one run at a time.
For each run the driver starts the controller, waits for its ``listening``
line, runs ``jn-sim run`` against it, and waits for both to exit.

Subcommands:

* ``sample LIST OUT`` (R7): every run of the fixed sample list
  (``jetson_sample.txt`` from ``fault_campaign.py sample``) in lockstep, with
  its exact scenario, seed, detector setting and fault spec. Each run goes to
  ``OUT/<run_id>/<sim run folder>``; a run whose folder already holds a
  ``meta.json`` is skipped, so an interrupted sample can be resumed.
  ``OUT/driver.csv`` has one row per run (exit codes, status, wall time) and
  ``OUT/logs/`` the controller's and the simulator's output. Then compare with
  ``fault_campaign.py compare OUT <Mac reference folder>``.
* ``timing OUT`` (R8): 60 s realtime ``track-sine-v1`` runs with the
  controller pinned (``taskset -c 2`` on the board), alternating ``detect=0``
  and ``detect=1``, a fresh controller process per run, as A's T5
  (``docs/ctl_a.md`` §8). A read-only snapshot of the board's CPU frequencies
  and temperatures is taken before each run, not during it.

The controller server has no authentication (sim R9.6): on the board it binds
the USB-link address only.

Examples::

    .venv/bin/python scripts/jetson_sample.py sample LIST runs/jetson_sample_local --local --only s_kf_x_b63_t0_d1
    .venv/bin/python scripts/jetson_sample.py sample LIST runs/jetson_sample_20261217
    .venv/bin/python scripts/jetson_sample.py timing runs/jetson_detect_20261217 --rounds 3
"""

from __future__ import annotations

import argparse
import csv
import os
import shlex
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
BOARD_ALIAS = "jetson-usb"
BOARD_LISTEN = "192.168.55.1:5555"  # the board's USB-link address, never 0.0.0.0
LOCAL_LISTEN = "127.0.0.1:5555"
BOARD_DIR = "~/jetson_neuro"
BOARD_PY = "~/venvs/jn/bin/python"
READY_TIMEOUT_S = 30.0
EXIT_TIMEOUT_S = 60.0
# Read-only board state between runs (no logger during a run, setup.md §7).
SNAPSHOT = ("date -u +%FT%T.%NZ; "
            "cat /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq "
            "/sys/devices/system/cpu/cpufreq/policy4/scaling_cur_freq; "
            "for z in /sys/class/thermal/thermal_zone*; do "
            "echo \"$(cat $z/type) $(cat $z/temp)\"; done; "
            "pgrep -x 'apt|apt-get|apt-helper|dpkg' || echo no-apt; "
            "pgrep -af '[j]n_sim ctl' || echo no-ctl")


def utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean(text: str) -> str:
    """Logs go into traces/: no absolute home paths (traces/README.md, Redactions)."""
    return text.replace(str(_REPO), ".").replace(str(Path.home()), "~")


def read_list(path: Path) -> list[dict]:
    """The sample list: ``run_id campaign scenario seed detect fault outcome``."""
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        run_id, camp, scenario, seed, detect, fault, outcome = line.split()
        rows.append({"run_id": run_id, "campaign": camp, "scenario": scenario, "seed": int(seed),
                     "detect": int(detect), "fault": None if fault == "-" else fault,
                     "outcome": outcome})
    return rows


class Controller:
    """One ``jn-sim ctl --once`` process, on the board over ssh or local."""

    def __init__(self, args, ctl_args: list[str], log_path: Path, pin: bool = False):
        self.local = args.local
        self.alias = args.board
        self.log_path = log_path
        if self.local:
            cmd = [sys.executable, "-u", "-m", "jn_sim", "ctl", *ctl_args]
            env = {**os.environ, "PYTHONPATH": str(_REPO / "src")}
        else:
            inner = " ".join(shlex.quote(a) for a in ctl_args)
            pin_s = "taskset -c 2 " if pin else ""
            # `exec` so the ssh session's process is the controller itself.
            remote = (f"cd {args.board_dir} || exit 1; PYTHONPATH=src exec {pin_s}"
                      f"{BOARD_PY} -u -m jn_sim ctl {inner}")
            cmd = ["ssh", "-T", "-o", "BatchMode=yes", self.alias, remote]
            env = None
        self.cmd = cmd
        self.lines: list[str] = []
        self.ready = threading.Event()
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, env=env, cwd=_REPO)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.append(line)
            if "listening on" in line:
                self.ready.set()
        self.ready.set()  # EOF: let the waiter see the exit

    def wait_ready(self) -> bool:
        self.ready.wait(READY_TIMEOUT_S)
        return any("listening on" in x for x in self.lines)

    def finish(self) -> int | None:
        """Wait for the controller to exit; stop it if it doesn't."""
        try:
            rc = self.proc.wait(EXIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            if not self.local:
                # The remote process may outlive its ssh session: stop it there.
                subprocess.run(["ssh", "-o", "BatchMode=yes", self.alias,
                                "pkill -TERM -f '[j]n_sim ctl' || true"], check=False)
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            rc = None
        self._reader.join(5)
        self.log_path.write_text(_clean(f"# {utc()} {' '.join(self.cmd)}\n" + "".join(self.lines)),
                                 encoding="utf-8")
        return rc


def run_sim(sim_args: list[str], log_path: Path) -> tuple[int, str, float]:
    t0 = time.monotonic()
    cmd = [str(_REPO / ".venv" / "bin" / "jn-sim"), "run", *sim_args]
    p = subprocess.run(cmd, cwd=_REPO, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    wall = time.monotonic() - t0
    out = p.stdout + (("\n--- stderr ---\n" + p.stderr) if p.stderr else "")
    log_path.write_text(_clean(f"# {utc()} {' '.join(cmd)}\n{out}"), encoding="utf-8")
    status = next((x[len("status: "):] for x in p.stdout.splitlines() if x.startswith("status: ")), "")
    return p.returncode, status, wall


def run_one(args, label: str, ctl_args: list[str], sim_args: list[str], logs: Path,
            pin: bool = False) -> dict:
    ctl = Controller(args, ctl_args, logs / f"{label}.ctl.txt", pin=pin)
    t_start = utc()
    if not ctl.wait_ready():
        rc_ctl = ctl.finish()
        return {"label": label, "start_utc": t_start, "ctl_rc": rc_ctl, "sim_rc": "",
                "status": "controller did not start", "wall_s": "", "ctl_note": "".join(ctl.lines)[-300:]}
    rc_sim, status, wall = run_sim(sim_args, logs / f"{label}.sim.txt")
    rc_ctl = ctl.finish()
    note = "controller raised" if any("controller raised" in x for x in ctl.lines) else ""
    return {"label": label, "start_utc": t_start, "ctl_rc": rc_ctl, "sim_rc": rc_sim,
            "status": status, "wall_s": f"{wall:.1f}", "ctl_note": note}


def _append_row(path: Path, row: dict) -> None:
    new = not path.exists()
    with path.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def listen_addr(args) -> str:
    return LOCAL_LISTEN if args.local else BOARD_LISTEN


def sim_endpoint(args) -> str:
    """Where the simulator connects: the controller's address, or the local end
    of an ssh tunnel to it (``--tunnel PORT``). macOS refuses local-network
    connections from an app without the Local Network permission (EHOSTUNREACH)
    while ssh, a system binary, is allowed; a tunnel over the same USB link
    avoids that without changing the controller's side."""
    return f"tcp://127.0.0.1:{args.tunnel}" if args.tunnel else f"tcp://{listen_addr(args)}"


def cmd_sample(args) -> int:
    rows = read_list(Path(args.list))
    if args.only:
        rows = [r for r in rows if r["run_id"] in set(args.only)]
    out = Path(args.out)
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    listen = listen_addr(args)
    n_done = 0
    for i, r in enumerate(rows, 1):
        rdir = out / r["run_id"]
        if any(rdir.rglob("meta.json")):
            print(f"[{i}/{len(rows)}] {r['run_id']}: already done, skipped", flush=True)
            continue
        ctl_args = ["--controller", "classical"]
        if r["detect"]:
            ctl_args += ["--param", "detect=1"]
        if r["fault"]:
            ctl_args += ["--fault", r["fault"]]
        ctl_args += ["--once", "--listen", listen]
        sim_args = ["--scenario", r["scenario"], "--seed", str(r["seed"]), "--mode", "lockstep",
                    "--controller", sim_endpoint(args), "--out", str(rdir)]
        res = run_one(args, r["run_id"], ctl_args, sim_args, logs)
        res = {"run_id": r["run_id"], "scenario": r["scenario"], "seed": r["seed"],
               "detect": r["detect"], "fault": r["fault"] or "-", "outcome_mac": r["outcome"],
               **{k: v for k, v in res.items() if k != "label"}}
        _append_row(out / "driver.csv", res)
        n_done += 1
        print(f"[{i}/{len(rows)}] {r['run_id']}: sim rc {res['sim_rc']} ({res['status']}), "
              f"ctl rc {res['ctl_rc']} {res['ctl_note']}, {res['wall_s']} s", flush=True)
    print(f"{n_done} runs done; driver log {out / 'driver.csv'}")
    return 0


def snapshot(args, path: Path, label: str) -> None:
    if args.local:
        return
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", args.board, SNAPSHOT],
                       capture_output=True, text=True, check=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"## {label} (before the run)\n{p.stdout}{p.stderr}\n")


def cmd_timing(args) -> int:
    out = Path(args.out)
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    listen = listen_addr(args)
    order = [d for _ in range(args.rounds) for d in (0, 1)]  # interleaved: 0, 1, 0, 1, ...
    for i, det in enumerate(order):
        label = f"T{i + 1}_d{det}"
        if (out / "sim" / label).exists():
            print(f"{label}: already done, skipped", flush=True)
            continue
        snapshot(args, out / "board_state.txt", label)
        ctl_args = ["--controller", "classical", "--param", f"detect={det}", "--once",
                    "--listen", listen]
        sim_args = ["--scenario", "track-sine-v1", "--controller", sim_endpoint(args),
                    "--mode", "realtime", "--duration", str(args.duration),
                    "--out", str(out / "sim" / label)]
        res = run_one(args, label, ctl_args, sim_args, logs, pin=not args.local)
        _append_row(out / "driver.csv", {"label": label, "detect": det,
                                         **{k: v for k, v in res.items() if k != "label"}})
        print(f"{label}: sim rc {res['sim_rc']} ({res['status']}), ctl rc {res['ctl_rc']}, "
              f"{res['wall_s']} s", flush=True)
        time.sleep(args.gap)
    snapshot(args, out / "board_state.txt", "end")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--local", action="store_true",
                    help=f"run the controller on this machine ({LOCAL_LISTEN}), to test the driver")
    ap.add_argument("--board", default=BOARD_ALIAS, help="ssh alias of the board (USB link)")
    ap.add_argument("--board-dir", default=BOARD_DIR,
                    help=f"the checkout on the board, run with PYTHONPATH=src (default {BOARD_DIR})")
    ap.add_argument("--tunnel", type=int, metavar="PORT",
                    help="the simulator connects to 127.0.0.1:PORT, the local end of "
                    "`ssh -N -L 127.0.0.1:PORT:192.168.55.1:5555 jetson-usb` (started separately)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sample", help="R7: the fixed sample list, in lockstep")
    p.add_argument("list", help="jetson_sample.txt")
    p.add_argument("out")
    p.add_argument("--only", nargs="+", help="only these run_ids")
    p = sub.add_parser("timing", help="R8: realtime runs, detect=0 and 1 interleaved")
    p.add_argument("out")
    p.add_argument("--rounds", type=int, default=3)
    p.add_argument("--duration", type=float, default=60.0)
    p.add_argument("--gap", type=float, default=5.0, help="seconds between runs")
    args = ap.parse_args(argv)
    return cmd_sample(args) if args.cmd == "sample" else cmd_timing(args)


if __name__ == "__main__":
    sys.exit(main())
