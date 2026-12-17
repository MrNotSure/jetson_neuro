"""R7 diagnosis: do the Mac and the board compute the math A uses bit for bit?

  python mathcheck.py OUT.npz

Evaluates, on fixed seeded inputs, every libm (`math.*`) and numpy function
that `classical.py` and `camera.py` call, and saves the float64 results. Run on
both machines with the same Python and numpy, then compare the files
element-wise (`mathcheck.py --compare A.npz B.npz`). Standard library and numpy
only.
"""
import math
import platform
import sys

import numpy as np


def inputs(n=200_000):
    rng = np.random.default_rng(20261217)
    # Only power-of-two scalings, so the inputs are bit-identical on both
    # machines: `uniform(lo, hi)` computes lo + (hi - lo) * U, which the two
    # numpy builds round differently (fused multiply-add) unless hi - lo is a
    # power of two (seen on 17 Dec 2026; the hashes are printed below).
    small = rng.uniform(-2.0, 2.0, n)  # angles in rad, as A uses them
    wide = rng.uniform(-1.0, 1.0, n) * 1024.0
    huge = np.ldexp(rng.uniform(1.0, 2.0, n // 2), rng.integers(17, 1000, n // 2))
    huge = np.concatenate([huge, -huge])
    y = rng.uniform(-1.0, 1.0, n) * 512.0  # px-like
    x = rng.uniform(-1.0, 1.0, n) * 512.0
    u = rng.uniform(-1.0, 1.0, n)
    return small, wide, huge, x, y, u


def compute():
    small, wide, huge, x, y, u = inputs()
    r = {}
    for name, f in (("sin", math.sin), ("cos", math.cos), ("atan", math.atan), ("tan", math.tan)):
        for lab, a in (("small", small), ("wide", wide), ("huge", huge)):
            r[f"math.{name}.{lab}"] = np.array([f(v) for v in a.tolist()])
    r["math.atan2"] = np.array([math.atan2(a, b) for a, b in zip(y.tolist(), x.tolist())])
    r["math.hypot"] = np.array([math.hypot(a, b) for a, b in zip(y.tolist(), x.tolist())])
    r["math.sqrt"] = np.array([math.sqrt(abs(v)) for v in wide.tolist()])
    r["math.radians"] = np.array([math.radians(v) for v in wide.tolist()])
    for lab, a in (("small", small), ("wide", wide), ("huge", huge)):
        r[f"np.sin.{lab}"] = np.sin(a)
        r[f"np.cos.{lab}"] = np.cos(a)
        r[f"np.tan.{lab}"] = np.tan(a)
    r["np.arctan2"] = np.arctan2(y, x)
    r["np.hypot"] = np.hypot(y, x)
    r["np.arccos"] = np.arccos(u)
    r["np.sum"] = np.array([np.sum(y[i:i + 500]) for i in range(0, y.size, 500)])
    r["np.degrees"] = np.degrees(small)
    return r


def main():
    if sys.argv[1] == "--compare":
        a, b = np.load(sys.argv[2]), np.load(sys.argv[3])
        print(f"A: {a['_platform']}  B: {b['_platform']}")
        for k in sorted(k for k in a.files if not k.startswith("_")):
            x, y = a[k].view(np.uint64), b[k].view(np.uint64)
            d = x != y
            ulp = np.abs(x[d].astype(np.int64) - y[d].astype(np.int64)) if d.any() else np.array([0])
            print(f"{k:22s} n {x.size:7d}  differ {int(d.sum()):7d}  max |ulp| {int(ulp.max())}")
        return 0
    import hashlib
    print("input sha256[:16]:", " ".join(hashlib.sha256(a.tobytes()).hexdigest()[:16] for a in inputs()))
    r = compute()
    r["_platform"] = np.array(f"{platform.system()} {platform.machine()} py {platform.python_version()} "
                              f"numpy {np.__version__}")
    np.savez(sys.argv[1], **r)
    print(f"wrote {sys.argv[1]}: {len(r) - 1} functions, {r['_platform']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
