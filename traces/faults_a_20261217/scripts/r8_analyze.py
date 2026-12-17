"""R8 analysis: the detector's time per decision on the Jetson (spec_faults.md R8).

  .venv/bin/python traces/faults_a_<date>/scripts/r8_analyze.py DIR [--mw 440]

DIR is the folder written by `scripts/jetson_sample.py timing` (sim/<label>/<run>/).
Per run and pooled per detector setting: ctl_us p50 / p99 / max over received
CMDs (misses excluded, as T5), misses, rms_deg, max_deg, in-FOV, losses. Then
the difference in p50 (pooled, and per interleaved pair) and the estimate
E_det ~ dp50 x P, with P = A's compute power above `hold` (440 mW,
docs/ctl_a.md §9). Writes DIR/r8_result.txt and DIR/r8_result.json.
"""
import argparse
import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np


def q(x, p):
    return float(np.percentile(x, p)) if len(x) else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--mw", type=float, default=440.0, help="compute power above hold, mW")
    a = ap.parse_args()
    root = Path(a.dir)
    runs, pooled, L = {}, {0: [], 1: []}, []
    for lab_dir in sorted((root / "sim").iterdir(), key=lambda p: int(p.name[1:].split("_")[0])):
        d = next(lab_dir.iterdir())
        sm = json.loads((d / "summary.json").read_text())
        meta = json.loads((d / "meta.json").read_text())
        p = d / "periods.csv"
        fh = p.open() if p.exists() else gzip.open(d / "periods.csv.gz", "rt")  # gzip -9 in traces/
        rows = list(csv.DictReader(fh))
        miss = np.array([int(r["miss"]) for r in rows])
        c = np.array([float(r["ctl_us"]) for r, m in zip(rows, miss) if m == 0])
        det = int(meta["controller"]["params"]["detect"])
        flags = sm["overall"].get("ctl_flags")
        o = sm["overall"]
        rec = {"label": lab_dir.name, "detect": det, "run_dir": d.name, "start_utc": meta["start_utc"],
               "periods": len(rows), "n_ctl": int(c.size),
               "p50": q(c, 50), "p99": q(c, 99), "max": float(c.max()),
               "over_1ms": int((c > 1000).sum()), "over_3ms": int((c > 3000).sum()),
               "misses": int(miss.sum()), "rms_deg": o["error"]["rms_deg"], "max_deg": o["error"]["max_deg"],
               "in_fov": o["mission"]["in_fov_fraction"], "losses": o["mission"]["target_losses"],
               "events_mean": o["events_per_period"]["mean"], "flags": flags,
               "achieved_hz": sm.get("achieved_hz"),
               "git_sha": meta["controller"]["git_sha"][:7], "git_dirty": meta["controller"]["git_dirty"],
               "ctl_python": meta["controller"]["python"], "ctl_numpy": meta["controller"]["numpy"],
               "ctl_arch": meta["controller"]["arch"]}
        runs[lab_dir.name] = rec
        pooled[det].append(c)
        L.append(f"{rec['label']} (detect={det}, {rec['start_utc']}): ctl_us p50/p99/max "
                 f"{rec['p50']:.1f} / {rec['p99']:.1f} / {rec['max']:.0f} us; >1 ms {rec['over_1ms']}, "
                 f">3 ms {rec['over_3ms']}; misses {rec['misses']}; rms/max {rec['rms_deg']:.3f}/"
                 f"{rec['max_deg']:.3f} deg, in-FOV {rec['in_fov']}, losses {rec['losses']}; "
                 f"events {rec['events_mean']:.0f}/period; flags {flags}; code {rec['git_sha']} "
                 f"dirty {rec['git_dirty']}; controller {rec['ctl_arch']} py {rec['ctl_python']} "
                 f"numpy {rec['ctl_numpy']}")
    out = {"runs": runs, "pooled": {}}
    for det in (0, 1):
        v = np.concatenate(pooled[det]) if pooled[det] else np.array([])
        out["pooled"][det] = {"n": int(v.size), "p50": q(v, 50), "p99": q(v, 99), "p999": q(v, 99.9),
                              "max": float(v.max()) if v.size else float("nan"),
                              "over_1ms": int((v > 1000).sum()), "over_3ms": int((v > 3000).sum())}
        p = out["pooled"][det]
        L.append(f"pooled detect={det}: n {p['n']}, ctl_us p50/p99/p99.9/max {p['p50']:.1f} / {p['p99']:.1f} / "
                 f"{p['p999']:.1f} / {p['max']:.0f} us; >1 ms {p['over_1ms']}, >3 ms {p['over_3ms']}")
    dp50 = out["pooled"][1]["p50"] - out["pooled"][0]["p50"]
    labs = list(runs)
    pairs = [runs[labs[i + 1]]["p50"] - runs[labs[i]]["p50"] for i in range(0, len(labs) - 1, 2)
             if runs[labs[i]]["detect"] == 0 and runs[labs[i + 1]]["detect"] == 1]
    e_uj = dp50 * a.mw / 1000.0  # us x mW = nJ; / 1000 = uJ
    out["delta"] = {"dp50_pooled_us": dp50, "dp50_pairs_us": pairs,
                    "dp50_rel": dp50 / out["pooled"][0]["p50"],
                    "e_det_estimate_uJ": e_uj, "power_mW": a.mw,
                    "e_det_pairs_uJ": [x * a.mw / 1000.0 for x in pairs]}
    L.append(f"dp50 (pooled, detect 1 - 0): {dp50:+.1f} us ({100 * out['delta']['dp50_rel']:+.1f} %); "
             f"per interleaved pair: {[round(x, 1) for x in pairs]} us")
    L.append(f"E_det ESTIMATE (not measured) = dp50 x {a.mw:.0f} mW = {e_uj:+.1f} uJ per decision; per pair "
             f"{[round(x, 1) for x in out['delta']['e_det_pairs_uJ']]} uJ. Assumes A's compute power above "
             f"`hold` (docs/ctl_a.md §9) applies to the detector's instructions.")
    txt = "\n".join(L)
    print(txt)
    (root / "r8_result.txt").write_text(txt + "\n")
    (root / "r8_result.json").write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
