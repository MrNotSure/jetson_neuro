"""R7 with the weaker pass criterion (Emanuel's decision of 17 Dec 2026).

  .venv/bin/python traces/faults_a_<date>/scripts/r7_weak.py BOARD_DIR MAC_DIR OUT_PREFIX

The strict R7.2 (every non-timing column identical) failed: the board's glibc
and the Mac's libm round sin, cos, atan and atan2 differently in the last bit
(mathcheck.py), so a run can diverge once such a difference reaches a float32
command. This script classifies every sampled run on each machine against
*that machine's* clean twin, with the campaign's own code
(`scripts/fault_campaign.py`: classify, outcome_at, detection), and checks:

* W1: every run completes or crashes as on the Mac, at the same period;
* W2: single faults: the same k0, the same outcome class at b = 0.1 deg and at
  b = 1.75 deg, and with the detector on the same detection (fired, latency,
  false alarms);
* W3: rate runs and twins: the same success, unrecovered losses, crash, and
  whether a non-finite or clamped command reached the simulator; |d rms_deg|
  <= 0.01 deg (2.5x the sd of d rms over the decorrelation floor's runs,
  docs/faults_a.md §4);
* and reports, per run, the first period whose non-timing columns differ
  (none, before k0, or at/after k0).

Writes OUT_PREFIX.txt and OUT_PREFIX.csv.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO / "src"))
import fault_campaign as fc  # noqa: E402

BANDS = (0.1, 1.75)
RMS_TOL = 0.01


def load(run_dir: Path):
    rows = fc.read_periods(fc._periods_path(run_dir))
    cols = fc._columns({c: [float(r[c]) for r in rows] for c in
                        ("pan", "tilt", "in_fov", "ctl_flags", "cmd_invalid", "cmd_clamped", "ctl_us")})
    summ = json.loads((run_dir / "summary.json").read_text())
    meta = json.loads((run_dir / "meta.json").read_text())
    return rows, cols, summ, meta


def first_diff(a_rows, b_rows):
    n = min(len(a_rows), len(b_rows))
    keys = [c for c in a_rows[0] if c not in fc.TIMING_COLUMNS]
    for i in range(n):
        for c in keys:
            if a_rows[i][c] != b_rows[i][c]:
                return int(a_rows[i]["k"]), c
    return (None, None) if len(a_rows) == len(b_rows) else (n, "length")


def evaluate(rows, cols, summ, twin_cols, twin_summ, kind):
    crashed = summ["status"] != "completed"
    o = summ["overall"]
    rec = {"status": summ["status"], "n": len(rows), "rms_deg": o["error"]["rms_deg"],
           "success": int(bool(o["mission"]["success"])), "losses": o["mission"]["target_losses"],
           "unrecovered": o["mission"]["unrecovered_losses"],
           "invalid_gt_twin": int(o["cmd_invalid"] > twin_summ["overall"]["cmd_invalid"]),
           "clamped_gt_twin": int(o["cmd_clamped"] > twin_summ["overall"]["cmd_clamped"])}
    if kind == "single":
        c = fc.classify(cols, twin_cols, band_deg=BANDS[0], hold=fc.DEV_HOLD, crashed=crashed)
        rec["k0"] = c["k0"]
        for b in BANDS:
            if c["outcome"] in ("crash", "not_injected"):
                rec[f"outcome_{b:g}"] = c["outcome"]
            else:
                rec[f"outcome_{b:g}"] = fc.outcome_at(json.loads(c["dev_records"]), c["k0"], c["n_periods"],
                                                     c["extra_losses"], c["in_view_end"], b, fc.DEV_HOLD)[0]
        det = fc.detection(cols["ctl_flags"], c["k0"] if c["k0"] != "" else None)
        rec.update(det_fired=det["det_fired"], det_latency=det["det_latency"], det_false=det["det_false"])
    return rec


def main() -> int:
    board, mac, prefix = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    bd, md = fc._run_dirs(board), fc._run_dirs(mac)
    # run_id from the Mac reference folder's name; twin ids by scenario, seed, detect
    def run_id(d: Path, root: Path) -> str:
        return d.relative_to(root).parts[0]
    twins_b = {(k[0], k[1], k[3]): v for k, v in bd.items() if k[2] == "null"}
    twins_m = {(k[0], k[1], k[3]): v for k, v in md.items() if k[2] == "null"}
    out, lines, fails = [], [], []
    for key in sorted(md, key=lambda k: run_id(md[k], mac)):
        rid = run_id(md[key], mac)
        kind = "twin" if key[2] == "null" else ("single" if rid.startswith("s_") else "rate")
        br, bc, bs, _ = load(bd[key])
        mr, mc, ms, _ = load(md[key])
        tk = (key[0], key[1], key[3])
        _, btc, bts, _ = load(twins_b[tk])
        _, mtc, mts, _ = load(twins_m[tk])
        eb = evaluate(br, bc, bs, btc, bts, kind if kind != "twin" else "rate")
        em = evaluate(mr, mc, ms, mtc, mts, kind if kind != "twin" else "rate")
        k_diff, col = first_diff(br, mr)
        checks = {"W1": eb["status"] == em["status"] and eb["n"] == em["n"]}
        if kind == "single":
            checks["W2"] = all(eb[f] == em[f] for f in
                               ("k0", "outcome_0.1", "outcome_1.75", "det_fired", "det_latency", "det_false"))
        else:
            checks["W3"] = (all(eb[f] == em[f] for f in
                                ("success", "unrecovered", "invalid_gt_twin", "clamped_gt_twin"))
                            and abs(eb["rms_deg"] - em["rms_deg"]) <= RMS_TOL)
        ok = all(checks.values())
        if not ok:
            fails.append(rid)
        where = "identical" if k_diff is None else (
            f"k={k_diff} {col}" + ("" if kind != "single" else (" (before k0)" if k_diff < (eb.get("k0") or 0) else " (at/after k0)")))
        row = {"run_id": rid, "kind": kind, "pass": int(ok), **{k: int(v) for k, v in checks.items()},
               "first_diff": where, "d_rms_deg": eb["rms_deg"] - em["rms_deg"],
               **{f"board_{k}": v for k, v in eb.items()}, **{f"mac_{k}": v for k, v in em.items()}}
        out.append(row)
        desc = (f"{eb.get('outcome_0.1', '')}/{eb.get('outcome_1.75', '')} vs {em.get('outcome_0.1', '')}/"
                f"{em.get('outcome_1.75', '')}" if kind == "single" else
                f"success {eb['success']}/{em['success']}, unrec {eb['unrecovered']}/{em['unrecovered']}")
        lines.append(f"{'PASS' if ok else 'FAIL'} {rid:34s} {kind:6s} first diff: {where:34s} "
                     f"d rms {eb['rms_deg'] - em['rms_deg']:+.5f} deg; losses {eb['losses']}/{em['losses']}; {desc}")
    n_id = sum(1 for r in out if r["first_diff"] == "identical")
    before = [r["run_id"] for r in out if "before k0" in r["first_diff"]]
    lines.append("")
    lines.append(f"{len(out)} runs: {len(out) - len(fails)} pass, {len(fails)} fail {fails or ''}; "
                 f"{n_id} bit-identical; diverging before k0: {before or 'none'}; "
                 f"max |d rms_deg| {max(abs(r['d_rms_deg']) for r in out):.5f} deg "
                 f"(excluding single faults: {max(abs(r['d_rms_deg']) for r in out if r['kind'] != 'single'):.5f})")
    txt = "\n".join(lines)
    print(txt)
    prefix.with_suffix(".txt").write_text(txt + "\n")
    with prefix.with_suffix(".csv").open("w", newline="") as fh:
        names = list(dict.fromkeys(k for r in out for k in r))
        w = csv.DictWriter(fh, fieldnames=names)
        w.writeheader()
        w.writerows(out)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
