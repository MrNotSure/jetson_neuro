"""spec_faults.md: the fault harness (T1), A's fault sites (T2), A's detector (T3)."""

from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from jn_sim import faults, protocol, testctl
from jn_sim.faults import FaultSpec, FaultSpecError, Injector, Site
from jn_sim.host import Host
from jn_sim.link import InProcLink
from jn_sim.protocol import FLAG_DETECT, FLAG_FAULT, FLAG_RECOVER, Hello, Obs
from jn_sim.runlog import TIMING_COLUMNS
from jn_sim.sim import Simulator

from test_sim import MemLogger, _cfg

REPO = Path(__file__).resolve().parents[1]
W, H = 320, 240
FX = 277.12812921


def _hello(episode=0, pan0=0.0, tilt0=0.0, ctl_seed=1) -> Hello:
    return Hello(episode, W, H, 10_000, FX, FX, 159.5, 119.5, pan0, tilt0, ctl_seed)


def _empty_obs(k: int, episode: int = 0) -> Obs:
    return Obs(episode, k, k * 10_000, (k + 1) * 10_000, np.zeros(0, dtype=protocol.EVENT_DTYPE))


def _nontiming(row: dict) -> dict:
    return {k: v for k, v in row.items() if k not in TIMING_COLUMNS}


def _same_rows(a: list[dict], b: list[dict]) -> bool:
    """Every non-timing column equal; NaN equals NaN (R3.4, R5.2)."""
    if len(a) != len(b):
        return False
    for ra, rb in zip(a, b):
        na, nb = _nontiming(ra), _nontiming(rb)
        for key in na:
            x, y = na[key], nb[key]
            if isinstance(x, float) and isinstance(y, float) and math.isnan(x) and math.isnan(y):
                continue
            if x != y:
                return False
    return True


def _run(controller, trajectory="sine", duration=1.0, seed=0, episodes=1):
    cfg = _cfg(trajectory)
    log = MemLogger()
    link = InProcLink(controller)
    link.controller_meta = {}  # skip provenance's git calls; the rows don't use it
    res = Simulator(cfg, seed).run("lockstep", link, episodes=episodes,
                                   duration_s=duration, host=Host(), logger=log)
    return res, log


# =========================================================================== #
# T1: flips (R1.1, R1.2)
# =========================================================================== #
@pytest.mark.parametrize("dtype,utype,width", [(np.float64, np.uint64, 64),
                                                (np.float32, np.uint32, 32)])
def test_every_bit_flips_exactly_that_bit_and_twice_restores(dtype, utype, width) -> None:
    rng = np.random.default_rng(0)
    values = np.array([1.2, -0.37, 0.0, 3.5e-3, 123.25, -7.0e-5], dtype=dtype)
    arr = np.stack([values, rng.standard_normal(values.size).astype(dtype)])  # 2-D site
    for elem in range(arr.size):
        for bit in range(width):
            before = arr.copy()
            faults.flip_bit(arr, elem, bit)
            diff = before.reshape(-1).view(utype) ^ arr.reshape(-1).view(utype)
            assert int(diff[elem]) == 1 << bit
            assert np.count_nonzero(diff) == 1
            faults.flip_bit(arr, elem, bit)
            assert np.array_equal(arr.view(utype), before.view(utype))


def test_flip_rejects_non_contiguous_and_other_dtypes() -> None:
    with pytest.raises(ValueError):
        faults.flip_bit(np.zeros((4, 4))[:, 1], 0, 3)
    with pytest.raises(TypeError):
        faults.flip_bit(np.zeros(3, dtype=np.int64), 0, 3)


def test_bit_classes() -> None:
    assert faults.bit_class(63, 64) == "sign" and faults.bit_class(31, 32) == "sign"
    assert {faults.bit_class(b, 64) for b in range(52, 63)} == {"exponent"}
    assert {faults.bit_class(b, 32) for b in range(23, 31)} == {"exponent"}
    assert {faults.bit_class(b, 64) for b in range(52)} == {"mantissa"}
    assert {faults.bit_class(b, 32) for b in range(23)} == {"mantissa"}
    with pytest.raises(ValueError):
        faults.bit_class(32, 32)


# =========================================================================== #
# T1: specs (R2.1)
# =========================================================================== #
def test_parse_valid_specs() -> None:
    s = faults.parse_spec("kf_x:k=1234,elem=2,bit=62")
    assert (s.site, s.mode, s.k, s.elem, s.bit, s.p) == ("kf_x", "single", 1234, 2, 62, None)
    assert faults.parse_spec(s.text) == s
    r = faults.parse_spec("pid_i:p=0.001")
    assert (r.site, r.mode, r.p) == ("pid_i", "rate", 0.001)
    assert faults.parse_spec(r.text) == r
    assert faults.parse_spec(" kf_P : bit=3 , k=0, elem=5 ") == FaultSpec("kf_P", k=0, elem=5, bit=3)
    assert faults.parse_spec("cmd_bitflip:p=0").p == 0.0
    assert faults.parse_spec("cmd_bitflip:p=1").p == 1.0
    assert s.to_dict() == {"spec": "kf_x:k=1234,elem=2,bit=62", "site": "kf_x",
                           "mode": "single", "k": 1234, "elem": 2, "bit": 62}
    assert r.to_dict() == {"spec": "pid_i:p=0.001", "site": "pid_i", "mode": "rate", "p": 0.001}


@pytest.mark.parametrize("text", [
    "", "kf_x", "kf_x:", ":p=0.1", "9x:p=0.1", "kf x:p=0.1",
    "kf_x:k=1,elem=2", "kf_x:k=1,elem=2,bit=3,p=0.1", "kf_x:p=0.1,k=1",
    "kf_x:k=1,elem=2,bit=3,bit=4", "kf_x:k=1,elem=2,bit=3,foo=1", "kf_x:q=0.1",
    "kf_x:k=-1,elem=0,bit=0", "kf_x:k=1.0,elem=0,bit=0", "kf_x:k=x,elem=0,bit=0",
    "kf_x:k=1,elem=0,bit", "kf_x:k=1,,elem=0,bit=0",
    "kf_x:p=1.5", "kf_x:p=-0.1", "kf_x:p=nan", "kf_x:p=inf", "kf_x:p=abc",
])
def test_parse_rejects_invalid_specs(text) -> None:
    with pytest.raises(FaultSpecError):
        faults.parse_spec(text)


@pytest.mark.parametrize("name,text,match", [
    ("hold", "kf_x:p=0.1", "unknown site"),
    ("centroid", "meas:k=1,elem=0,bit=0", "unknown site"),
    ("hold", "cmd_bitflip:k=1,elem=2,bit=0", "elem 2 out of range"),
    ("hold", "cmd_bitflip:k=1,elem=0,bit=32", "bit 32 out of range"),
    ("classical", "nope:p=0.1", "unknown site"),
])
def test_spec_checked_against_the_controllers_sites(name, text, match) -> None:
    with pytest.raises(FaultSpecError, match=match):
        testctl.make_controller(name, None, fault=faults.parse_spec(text))


# =========================================================================== #
# T1: rate mode (R2.2, R2.3)
# =========================================================================== #
_SITE3 = Site("meas", 3, 64, faults.PER_DECISION)


def _schedule(inj: Injector, ks, produce) -> dict[int, tuple[int, int]]:
    """Run decisions ks; produce(k) says whether the site is produced."""
    arr = np.zeros(3)
    for k in ks:
        inj.begin(k)
        if produce(k):
            inj.hit(arr)
        inj.end()
    return {k: (e, b) for k, e, b, _, _ in inj.log}


def test_rate_draws_depend_only_on_seed_site_and_k() -> None:
    spec = FaultSpec("meas", p=0.3)
    a = Injector(spec, _SITE3)
    a.reset(12345)
    full = _schedule(a, range(200), lambda k: True)
    assert 40 < len(full) < 80  # about 0.3 * 200
    # Only even decisions produce the value: the odd draws are dropped, the
    # even ones are the same.
    b = Injector(spec, _SITE3)
    b.reset(12345)
    half = _schedule(b, range(200), lambda k: k % 2 == 0)
    assert half == {k: v for k, v in full.items() if k % 2 == 0}
    assert b.n_dropped == sum(1 for k in full if k % 2 == 1)
    assert b.n_applied == len(half)
    # Skipping straight to late decisions gives the same draws there.
    c = Injector(spec, _SITE3)
    c.reset(12345)
    late = sorted(full)[-3:]
    assert _schedule(c, late, lambda k: True) == {k: full[k] for k in late}
    # Resetting replays the episode; another ctl_seed or site changes it.
    a.reset(12345)
    assert _schedule(a, range(200), lambda k: True) == full
    a.reset(12346)
    assert _schedule(a, range(200), lambda k: True) != full
    other = Injector(FaultSpec("kf_x", p=0.3), Site("kf_x", 3, 64, faults.STATE))
    other.reset(12345)
    assert _schedule(other, range(200), lambda k: True) != full


def test_rate_seeding_is_stable_across_processes() -> None:
    # Python's hash() of a string is salted per process; the site's key must
    # not be (R2.2).
    code = (
        "from jn_sim import faults\n"
        "inj = faults.Injector(faults.FaultSpec('kf_P', p=0.5), faults.Site('kf_P', 6, 64, 'state'))\n"
        "inj.reset(987654321)\n"
        "print([inj.draws(k) for k in range(20)])\n"
    )
    env = {**os.environ, "PYTHONPATH": "src", "PYTHONHASHSEED": "12345"}
    out = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), env=env,
                         capture_output=True, text=True, check=True).stdout
    inj = Injector(FaultSpec("kf_P", p=0.5), Site("kf_P", 6, 64, faults.STATE))
    inj.reset(987654321)
    assert out.strip() == str([inj.draws(k) for k in range(20)])


def test_rate_flip_frequency_matches_p() -> None:
    p, n = 0.01, 100_000
    inj = Injector(FaultSpec("kf_x", p=p), Site("kf_x", 4, 64, faults.STATE))
    inj.reset(2026)
    arr = np.zeros((2, 2))
    flags = 0
    for k in range(n):
        inj.begin(k)
        inj.hit(arr)
        flags += inj.end() & FLAG_FAULT
    se = math.sqrt(n * p * (1 - p))
    assert abs(inj.n_applied - n * p) < 4 * se
    assert flags == inj.n_applied and inj.n_dropped == 0


def test_single_mode_state_and_per_decision_sites() -> None:
    arr = np.ones(3)
    state = Injector(FaultSpec("s", k=5, elem=1, bit=63), Site("s", 3, 64, faults.STATE))
    flags = []
    for k in range(10):
        state.begin(k)
        state.hit(arr)
        flags.append(state.end())
    assert flags == [FLAG_FAULT if k == 5 else 0 for k in range(10)]
    assert arr.tolist() == [1.0, -1.0, 1.0]
    # Per-decision: not produced in decisions 5 and 6, so it lands in 7 (R1.3).
    arr = np.ones(3)
    per = Injector(FaultSpec("meas", k=5, elem=2, bit=62), _SITE3)
    flags = []
    for k in range(10):
        per.begin(k)
        if k not in (5, 6):
            per.hit(arr)
        flags.append(per.end())
    assert flags == [FLAG_FAULT if k == 7 else 0 for k in range(10)]
    assert per.n_applied == 1 and per.n_dropped == 0 and per.log[0][0] == 7
    assert arr[2] == faults.flipped(1.0, 62)


def test_null_fault_flips_twice_and_still_flags() -> None:
    arr = np.array([0.25, -3.0])
    inj = Injector(FaultSpec("s", k=2, elem=1, bit=55), Site("s", 2, 64, faults.STATE), repeat=2)
    out = []
    for k in range(4):
        inj.begin(k)
        inj.hit(arr)
        out.append(inj.end())
    assert out == [0, 0, FLAG_FAULT, 0] and arr.tolist() == [0.25, -3.0]


# =========================================================================== #
# T1: cmd_bitflip (R2.5, sim R11.3, R14.1)
# =========================================================================== #
def _wire(msg):
    return protocol.decode_message(protocol.encode_message(msg))


def _exchange_all(ctl, n: int, hello=None):
    """HELLO, then n empty OBS; each CMD through the wire, as InProcLink does."""
    ctl.reset(_wire(hello or _hello()))
    out = []
    for k in range(n):
        res = ctl.step(_empty_obs(k))
        flags = res[2] if len(res) == 3 else 0
        out.append(_wire(protocol.Cmd(0, k, res[0], res[1], flags)))
    return out


def test_cmd_bitflip_on_hold_flips_exactly_the_chosen_bit_once() -> None:
    hello = _hello(pan0=0.1, tilt0=-0.2)
    clean = _exchange_all(testctl.make_controller("hold"), 20, hello)
    for elem in (0, 1):
        for bit in (0, 11, 22, 23, 30, 31):
            spec = faults.parse_spec(f"cmd_bitflip:k=7,elem={elem},bit={bit}")
            ctl = testctl.make_controller("hold", None, fault=spec)
            got = _exchange_all(ctl, 20, hello)
            for k, (c0, c1) in enumerate(zip(clean, got)):
                b0 = [faults.bits(c0.pan, 32), faults.bits(c0.tilt, 32)]
                b1 = [faults.bits(c1.pan, 32), faults.bits(c1.tilt, 32)]
                if k == 7:
                    assert b0[elem] ^ b1[elem] == 1 << bit
                    assert b0[1 - elem] == b1[1 - elem]
                    assert c1.flags == FLAG_FAULT
                else:
                    assert b0 == b1 and c1.flags == 0
            # The wrapped controller's state keeps the unflipped command.
            assert ctl.inner.step(_empty_obs(20)) == (c0.pan, c0.tilt)


class _Const:
    """Returns the same float64 command every decision."""

    params: dict = {}

    def __init__(self, pan: float, tilt: float | None = None) -> None:
        self.cmd = (pan, pan if tilt is None else tilt)

    def reset(self, hello) -> str:
        return "const"

    def step(self, obs):
        return self.cmd


@pytest.mark.parametrize("value", [1.2, -0.37, 0.0, 1.5707963, 3.0e-39, 1.0e38, -2.5])
def test_cmd_bitflip_wire_is_bit_exact_except_signalling_nans(value) -> None:
    # Every flip arrives bit for bit, except one that makes a signalling NaN:
    # converting it to a Python float quiets it (bit 22 set), so the wire
    # carries the quiet NaN. 1.2 with bit 30 flipped is 0x7f99999a and arrives
    # as 0x7fd9999a. A property of the wire (docs/faults_a.md).
    sent = faults.bits(float(np.float32(value)), 32)
    n_snan = 0
    for elem in (0, 1):
        for bit in range(32):
            spec = faults.parse_spec(f"cmd_bitflip:k=0,elem={elem},bit={bit}")
            cmd = _exchange_all(faults.CmdBitflip(_Const(value), spec), 1)[0]
            want = sent ^ (1 << bit)
            got = faults.bits((cmd.pan, cmd.tilt)[elem], 32)
            assert faults.bits((cmd.pan, cmd.tilt)[1 - elem], 32) == sent
            exp_ones = (want >> 23) & 0xFF == 0xFF
            snan = exp_ones and (want & 0x7FFFFF) != 0 and not want & (1 << 22)
            if snan:
                n_snan += 1
                assert got == want | (1 << 22), (hex(want), hex(got))
            else:
                assert got == want, (hex(want), hex(got))
    if value == 1.2:
        assert n_snan == 2  # bit 30 on either axis
        assert faults.bits(1.2, 32) ^ (1 << 30) == 0x7F99999A


def test_fault_wrapper_loop_p0_p1_and_reruns() -> None:
    # sim R14.1: with p = 0 the rows equal the unwrapped controller's apart
    # from timing; reruns flip the same bits; with p = 1 the run completes,
    # bit 0 is set in every row, and cmd_invalid / cmd_clamped count the rows
    # whose flipped value was non-finite / out of range.
    _, base = _run(testctl.make_controller("centroid"), duration=0.5)
    _, p0 = _run(testctl.make_controller("centroid", fault=faults.parse_spec("cmd_bitflip:p=0")),
                 duration=0.5)
    assert _same_rows(base.rows, p0.rows)
    spec = faults.parse_spec("cmd_bitflip:p=1")
    # A constant (1.2, 0.3) rad command: flips give NaNs (pan bit 30) and
    # out-of-range values on both axes.
    res, p1 = _run(faults.CmdBitflip(_Const(1.2, 0.3), spec), duration=2.0)
    _, again = _run(faults.CmdBitflip(_Const(1.2, 0.3), spec), duration=2.0)
    assert res.status == "completed" and _same_rows(p1.rows, again.rows)
    assert all(r["ctl_flags"] == FLAG_FAULT for r in p1.rows)
    lim = (math.radians(90.0), math.radians(45.0))
    bad = [not (math.isfinite(r["cmd_pan"]) and math.isfinite(r["cmd_tilt"])) for r in p1.rows]
    out = [any(math.isfinite(v) and abs(v) > lim[i] for i, v in
               enumerate((r["cmd_pan"], r["cmd_tilt"]))) for r in p1.rows]
    assert [r["cmd_invalid"] for r in p1.rows] == [int(b) for b in bad] and sum(bad) > 0
    assert [r["cmd_clamped"] for r in p1.rows] == [int(o) for o in out] and sum(out) > 0


# =========================================================================== #
# T1: jn-sim ctl --fault (R2.4, R2.6)
# =========================================================================== #
@pytest.mark.parametrize("spec", ["nope:p=0.1", "kf_x:p=0.1", "cmd_bitflip:p=2",
                                  "cmd_bitflip:k=1,elem=0", "cmd_bitflip:k=1,elem=0,bit=40"])
def test_ctl_bad_fault_spec_exits_2(spec, capsys) -> None:
    from jn_sim.__main__ import main

    assert main(["ctl", "--controller", "hold", "--fault", spec, "--listen", "127.0.0.1:0"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("jn-sim ctl: ") and "fault spec" in err


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_ctl_fault_goes_into_meta_json_and_flags(tmp_path) -> None:
    # jn-sim ctl --fault over TCP: the spec reaches the controller metadata
    # and meta.json (R2.4), and the flagged row has the flipped command.
    from jn_sim import ctl, sim_cli

    port = _free_port()
    spec = "cmd_bitflip:k=5,elem=0,bit=31"
    args = SimpleNamespace(controller="hold", param=[], fault=spec, once=True,
                           listen=f"127.0.0.1:{port}", idle_timeout=10.0)
    th = threading.Thread(target=ctl.main, args=(args,), daemon=True)
    th.start()
    run = SimpleNamespace(
        scenario=None, config=None, set=["run.episode_length_s=0.1"],
        controller=f"tcp://127.0.0.1:{port}", mode="lockstep", trajectory=None,
        duration=None, episodes=None, seed=None, view=False, save_events=False,
        out=str(tmp_path),
    )
    assert sim_cli.main(run) == 0
    th.join(timeout=10)
    (run_dir,) = tmp_path.iterdir()
    meta = json.loads((run_dir / "meta.json").read_text())
    assert meta["controller"]["fault"] == faults.parse_spec(spec).to_dict()
    lines = (run_dir / "periods.csv").read_text().splitlines()
    head = lines[0].split(",")
    rows = [dict(zip(head, ln.split(","))) for ln in lines[1:]]
    assert [r["ctl_flags"] for r in rows] == ["1" if i == 5 else "0" for i in range(10)]
    assert rows[5]["cmd_pan"] == "-0.0" and rows[4]["cmd_pan"] == "0.0"


# =========================================================================== #
# T2: A's fault sites (R3)
# =========================================================================== #
from jn_sim import classical as cl  # noqa: E402

from test_classical import _record_obs  # noqa: E402

_STATE_SITES = ("kf_x", "kf_P", "pid_i")


class _Probe:
    """Runs controller A over a fixed OBS sequence (open loop) and snapshots
    each site at its injection point's first use:

    * state sites at ``model.advance``, the first thing after the start-of-
      decision injection point (R1.3);
    * ``meas`` at ``_measure``, where the filter and the pose lookup read it;
    * ``cmd`` at ``model.command``, where A feeds it to its servo model."""

    def __init__(self, ctl) -> None:
        self.ctl = ctl
        self.snaps: list[dict] = []
        self.outs: list = []

    def run(self, obs_list, hello=None):
        c = self.ctl
        c.reset(_wire(hello or _hello()))
        model = c.model
        adv, cmd, meas = model.advance, model.command, c._measure

        def advance():
            self.cur["state"] = {n: getattr(c, n).copy() for n in _STATE_SITES}
            adv()

        def command(pan, tilt):
            self.cur["cmd"] = np.array([pan, tilt])
            cmd(pan, tilt)

        def measure():
            self.cur["meas"] = c.meas.copy()
            return meas()

        model.advance, model.command, c._measure = advance, command, measure
        for o in obs_list:
            self.cur: dict = {}
            self.outs.append(c.step(o))
            self.snaps.append(self.cur)
        return self


@pytest.fixture(scope="module")
def sine_obs():
    return _record_obs("sine", duration=1.5, seed=0)


@pytest.fixture(scope="module")
def clean_probe(sine_obs):
    return _Probe(cl.ClassicalController()).run(sine_obs)


def _snap(probe, k, site):
    s = probe.snaps[k]
    return s["state"][site] if site in _STATE_SITES else s.get(site)


@pytest.mark.parametrize("site,elem,bit", [
    ("meas", 0, 40), ("meas", 1, 51), ("meas", 2, 30),
    ("kf_x", 0, 45), ("kf_x", 3, 63), ("kf_P", 1, 52), ("kf_P", 5, 20),
    ("pid_i", 0, 50), ("pid_i", 1, 63), ("cmd", 0, 44), ("cmd", 1, 62),
])
def test_single_fault_changes_exactly_that_element_in_that_decision(
        site, elem, bit, sine_obs, clean_probe) -> None:
    k = 100  # in TRACK on sine seed 0, with a measurement
    assert clean_probe.snaps[k].get("meas") is not None and clean_probe.ctl.state != cl.ACQUIRE
    spec = faults.parse_spec(f"{site}:k={k},elem={elem},bit={bit}")
    ctl = testctl.make_controller("classical", fault=spec)
    assert isinstance(ctl, cl.ClassicalController)
    probe = _Probe(ctl).run(sine_obs)
    for j in range(k):  # identical up to the fault, no flags
        assert len(probe.outs[j]) == 3 and probe.outs[j][2] == 0
        assert probe.outs[j][:2] == clean_probe.outs[j]
    assert probe.outs[k][2] == FLAG_FAULT
    a, b = _snap(clean_probe, k, site), _snap(probe, k, site)
    diff = a.reshape(-1).view(np.uint64) ^ b.reshape(-1).view(np.uint64)
    assert [int(x) for x in diff] == [1 << bit if i == elem else 0 for i in range(a.size)]
    for other in ("kf_x", "kf_P", "pid_i"):
        if other != site:
            assert np.array_equal(_snap(clean_probe, k, other), _snap(probe, k, other))
    assert ctl.injector.n_applied == 1 and ctl.injector.log[0][0] == k


def test_meas_flip_reaches_the_filter_and_the_pid(sine_obs, clean_probe) -> None:
    # R1.4 / R3.1: a flip in u is the value the filter update and the PID's
    # image error use, not a diagnostic copy.
    k, bit = 100, 48
    ctl = testctl.make_controller("classical", fault=faults.parse_spec(f"meas:k={k},elem=0,bit={bit}"))
    probe = _Probe(ctl).run(sine_obs[: k + 1])
    clean = _Probe(cl.ClassicalController()).run(sine_obs[: k + 1])
    u_clean, v_clean, _ = clean.snaps[k]["meas"]
    u_bad = faults.flipped(u_clean, bit)
    assert abs(u_bad - u_clean) >= 2.0  # a few px
    # The PID's image error reads the flipped u; tilt is unchanged.
    assert ctl.pid_e[0] == -math.atan((u_bad - ctl.cx) / ctl.fx)
    assert ctl.pid_e[1] == clean.ctl.pid_e[1]
    # The filter update read it too: the pan angle moves by about the flip's
    # angle (tilt moves only through the geometry's small coupling).
    d_pan = ctl.kf_x[0, 0] - clean.ctl.kf_x[0, 0]
    assert d_pan != 0.0 and abs(d_pan) < 2.0 * abs(u_bad - u_clean) / ctl.fx
    # And a flip in t moves the pose lookup and the filter time.
    ctl_t = testctl.make_controller("classical", fault=faults.parse_spec(f"meas:k={k},elem=2,bit=40"))
    _Probe(ctl_t).run(sine_obs[: k + 1])
    assert ctl_t.kf_t == faults.flipped(clean.ctl.kf_t, 40) and ctl_t.kf_t != clean.ctl.kf_t


def test_per_decision_fault_without_measurement_lands_at_the_next(sine_obs, clean_probe) -> None:
    # R1.3: a meas fault due in a decision without a measurement lands in the
    # next decision that has one.
    no_meas = [k for k in range(110, len(sine_obs) - 5) if "meas" not in clean_probe.snaps[k]]
    assert no_meas, "sine seed 0 coasts in some periods"
    k = no_meas[0]
    nxt = next(j for j in range(k, len(sine_obs)) if "meas" in clean_probe.snaps[j])
    assert nxt > k
    ctl = testctl.make_controller("classical", fault=faults.parse_spec(f"meas:k={k},elem=1,bit=45"))
    probe = _Probe(ctl).run(sine_obs)
    flagged = [j for j, o in enumerate(probe.outs) if o[2] & FLAG_FAULT]
    assert flagged == [nxt] and ctl.injector.log[0][0] == nxt
    a, b = clean_probe.snaps[nxt]["meas"], probe.snaps[nxt]["meas"]
    assert faults.bits(a[1]) ^ faults.bits(b[1]) == 1 << 45 and a[0] == b[0] and a[2] == b[2]


def test_cmd_flip_in_acquire_persists_until_a_new_command() -> None:
    # R3.2: in ACQUIRE A holds its stored command, so a flip there persists.
    ctl = testctl.make_controller("classical", fault=faults.parse_spec("cmd:k=3,elem=0,bit=62"))
    outs = _exchange_all(ctl, 8)  # empty OBS: A stays in ACQUIRE
    assert ctl.state == cl.ACQUIRE
    assert [c.flags for c in outs] == [0, 0, 0, 1, 0, 0, 0, 0]
    huge = faults.flipped(0.0, 62)
    assert ctl.cmd[0] == huge and ctl.cmd[1] == 0.0  # A's memory: the float64 value
    assert [c.pan for c in outs[3:]] == [huge] * 5  # 2.0, inside float32's range


def test_cmd_flip_beyond_float32_reaches_the_wire_as_inf() -> None:
    # A float64 command beyond the float32 range can't be packed by struct
    # (OverflowError); it goes out as IEEE conversion makes it, +-inf (sim R8.9).
    ctl = testctl.make_controller("classical", fault=faults.parse_spec("cmd:k=0,elem=1,bit=62"))
    ctl.reset(_wire(_hello(tilt0=0.5)))
    pan, tilt, flags = ctl.step(_empty_obs(0))
    assert flags == FLAG_FAULT and ctl.cmd[1] == faults.flipped(0.5, 62) > 3.4e38
    assert tilt == math.inf and pan == 0.0
    cmd = _wire(protocol.Cmd(0, 0, pan, tilt, flags))
    assert cmd.tilt == math.inf


def test_fault_none_returns_two_tuples_and_rate_mode_resets_per_episode(sine_obs) -> None:
    c = cl.ClassicalController()
    c.reset(_wire(_hello()))
    assert len(c.step(sine_obs[0])) == 2  # the measured code path, untouched
    spec = faults.parse_spec("pid_i:p=0.05")
    ctl = testctl.make_controller("classical", fault=spec)
    a = [o[2] for o in _Probe(ctl).run(sine_obs[:150], _hello(ctl_seed=11)).outs]
    b = [o[2] for o in _Probe(ctl).run(sine_obs[:150], _hello(ctl_seed=11)).outs]
    c2 = [o[2] for o in _Probe(ctl).run(sine_obs[:150], _hello(ctl_seed=12)).outs]
    assert a == b and a != c2 and sum(a) > 0


_REF_DRIVER = r"""
import json, sys
import jn_sim
assert jn_sim.__file__.startswith(sys.argv[1]), jn_sim.__file__
from jn_sim import testctl
from jn_sim.config import Config
from jn_sim.host import Host
from jn_sim.link import InProcLink
from jn_sim.runlog import TIMING_COLUMNS
from jn_sim.sim import Simulator

class Log:
    def __init__(self): self.rows = []
    def start(self, *a): pass
    def set_ctl_seed(self, *a): pass
    def set_achieved_hz(self, *a): pass
    def log_period(self, row, events): self.rows.append({k: v for k, v in row.items() if k not in TIMING_COLUMNS})
    def finalize(self, *a): pass

out = {}
for traj, dur in (("sine", 3.0), ("step", 4.0)):
    cfg = Config(); cfg.target.trajectory = traj
    log = Log()
    link = InProcLink(testctl.make_controller("classical")); link.controller_meta = {}
    Simulator(cfg, 0).run("lockstep", link, episodes=1, duration_s=dur, host=Host(), logger=log)
    out[traj] = log.rows
print(json.dumps(out))
"""


def test_r34_short_identical_to_the_measured_code(tmp_path) -> None:
    # R3.4, short version: 3 s of sine and 4 s of step (the jump at 3 s),
    # against the code at 0e32a33 (src/ tree 8a190b7, the measured code),
    # extracted with git archive. The full check (four v1 scenarios, seeds
    # 0-9) is recorded in docs/faults_a.md.
    ref = tmp_path / "ref"
    ref.mkdir()
    try:
        archive = subprocess.run(["git", "archive", "0e32a33", "src"], cwd=str(REPO),
                                 capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git or commit 0e32a33 not available")
    subprocess.run(["tar", "-x", "-C", str(ref)], input=archive, check=True)
    env = {**os.environ, "PYTHONPATH": str(ref / "src")}
    proc = subprocess.run([sys.executable, "-c", _REF_DRIVER, str(ref / "src")], cwd=str(tmp_path),
                          env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    old = json.loads(proc.stdout)
    for traj, dur in (("sine", 3.0), ("step", 4.0)):
        _, new = _run(testctl.make_controller("classical"), traj, duration=dur)
        assert len(old[traj]) == len(new.rows) == int(round(dur * 100))
        assert _same_rows(old[traj], [_nontiming(r) for r in new.rows]), traj


# =========================================================================== #
# T3: A's detector and recovery (R4)
# =========================================================================== #
from test_classical import _establish_track, _obs  # noqa: E402

_DR = FLAG_DETECT | FLAG_RECOVER


def _tracking(fault=None, **params) -> tuple[cl.ClassicalController, int]:
    c = cl.ClassicalController({"detect": 1, **params}, fault=fault)
    c.reset(_wire(_hello()))
    k = _establish_track(c)
    return c, k


def _assert_recovered(c: cl.ClassicalController, good) -> None:
    assert c.state == cl.ACQUIRE and c.coast_n == 0
    assert c.cmd.tolist() == good and c.cmd_good.tolist() == good
    assert not c.kf_x.any() and not c.kf_P.any() and not c.pid_i.any()
    assert not c.pid_u.any() and not c.pid_e.any() and c.pid_k == -1


def _bad_cmd(c):
    c.cmd[0] = c.lim[0] * 1.01


_STATE_VIOLATIONS = {
    "kf_x NaN": lambda c: c.kf_x.__setitem__((0, 0), math.nan),
    "kf_x pan angle beyond reach": lambda c: c.kf_x.__setitem__((0, 0), math.radians(120.01)),
    "kf_x tilt angle beyond reach": lambda c: c.kf_x.__setitem__((1, 0), -math.radians(69.01)),
    "kf_x rate": lambda c: c.kf_x.__setitem__((1, 1), 3.01),
    "kf_x inf rate": lambda c: c.kf_x.__setitem__((0, 1), -math.inf),
    "kf_P p00 <= 0": lambda c: c.kf_P.__setitem__((0, 0), 0.0),
    "kf_P p11 < 0": lambda c: c.kf_P.__setitem__((1, 2), -1e-3),
    "kf_P p00 > det_p_max": lambda c: c.kf_P.__setitem__((1, 0), 1.01),
    "kf_P p11 > det_pv_max": lambda c: c.kf_P.__setitem__((0, 2), 1.01),
    "kf_P not positive semi-definite": lambda c: c.kf_P.__setitem__(
        (0, 1), 1.001 * math.sqrt(c.kf_P[0, 0] * c.kf_P[0, 2])),
    "kf_P p01 NaN": lambda c: c.kf_P.__setitem__((1, 1), math.nan),
    "pid_i beyond i_max": lambda c: c.pid_i.__setitem__(
        0, (1.0 + 1e-6) * math.radians(2.0) / c.params["ki"]),
    "pid_i NaN": lambda c: c.pid_i.__setitem__(1, math.nan),
    "cmd beyond the clamp": _bad_cmd,
    "cmd NaN": lambda c: c.cmd.__setitem__(1, math.nan),
}


@pytest.mark.parametrize("name", list(_STATE_VIOLATIONS))
def test_state_check_fires_and_recovers(name) -> None:
    # R4.1: each check fires on a constructed violation, sets bits 1 and 2,
    # and recovery leaves A in ACQUIRE with the last good command.
    c, k = _tracking()
    good = c.cmd_good.tolist()
    assert good == c.cmd.tolist() and good != [0.0, 0.0]
    _STATE_VIOLATIONS[name](c)
    out = c.step(_obs(k))  # no events: nothing to re-acquire this period
    assert out[2] == _DR and c.n_recover == 1
    assert [out[0], out[1]] == good  # ACQUIRE holds the last good command
    _assert_recovered(c, good)


def test_state_checks_pass_at_the_edges_and_in_acquire() -> None:
    c, k = _tracking()
    c.kf_x[0, 0] = math.radians(119.99)
    c.kf_x[1, 1] = -2.99
    c.pid_i[0] = math.radians(2.0) / c.params["ki"]
    c.kf_P[0, 1] = math.sqrt(c.kf_P[0, 0] * c.kf_P[0, 2])  # singular, within the margin
    assert c._state_ok()
    # In ACQUIRE the filter isn't live: zeros (the episode's start) pass.
    fresh = cl.ClassicalController({"detect": 1})
    fresh.reset(_wire(_hello()))
    flags = [fresh.step(_obs(j))[2] for j in range(5)]
    assert flags == [0] * 5 and fresh.state == cl.ACQUIRE


@pytest.mark.parametrize("elem,bit", [(0, 63), (0, 53), (1, 53), (2, 62), (2, 63)])
def test_meas_check_discards_the_measurement(elem, bit) -> None:
    # R4.2: u beyond the sensor (negative, or x4), v beyond it, t outside the
    # OBS interval; the decision then has no measurement and coasts. (u and v
    # are about 120 px, so their bit 62 is set and its flip makes them tiny,
    # which is inside the sensor.)
    c, k = _tracking()
    spec = faults.parse_spec(f"meas:k={k},elem={elem},bit={bit}")
    c.injector = c._fi_meas = faults.Injector(spec, cl.FAULT_SITES["meas"])
    kf_x, n_inits = c.kf_x.copy(), c.n_inits
    rng = np.random.default_rng(5)
    from test_classical import _moving_disc, _noise

    c0, c1 = (110.0 + 2 * k, 100.0 + k), (112.0 + 2 * k, 101.0 + k)
    out = c.step(_obs(k, _moving_disc(c0, c1, k * 10_000, (k + 1) * 10_000),
                      _noise(rng, 77, k * 10_000, (k + 1) * 10_000)))
    assert c.injector.n_applied == 1
    assert out[2] == FLAG_FAULT | _DR
    assert c.state == cl.COAST and c.coast_n == 1 and c.n_inits == n_inits
    assert np.array_equal(c.kf_x, kf_x)  # no update from the discarded value


def test_meas_check_bounds() -> None:
    c, k = _tracking()
    obs = _obs(k)
    ok = [(-0.5, -0.5, k * 0.01), (319.5, 239.5, (k + 1) * 0.01 - 1e-9)]
    bad = [(-0.51, 100.0, k * 0.01), (100.0, 239.51, k * 0.01), (100.0, 100.0, (k + 1) * 0.01),
           (100.0, 100.0, k * 0.01 - 1e-9), (math.nan, 100.0, k * 0.01)]
    for u, v, t in ok:
        c.meas[:] = (u, v, t)
        assert c._meas_ok(obs), (u, v, t)
    for u, v, t in bad:
        c.meas[:] = (u, v, t)
        assert not c._meas_ok(obs), (u, v, t)


@pytest.mark.parametrize("elem,bit,passes", [(0, 62, False), (1, 63, True), (0, 30, True)])
def test_output_check_replaces_a_bad_command(elem, bit, passes) -> None:
    # R4.3: a command that isn't finite or lies outside the clamp bounds is
    # replaced by cmd_good; a flip that leaves it finite and in range passes.
    c, k = _tracking()
    good = c.cmd_good.tolist()
    spec = faults.parse_spec(f"cmd:k={k},elem={elem},bit={bit}")
    c.injector = faults.Injector(spec, cl.FAULT_SITES["cmd"])
    out = c.step(_obs(k))  # COAST: a new command from the prediction
    assert c.state == cl.COAST
    flipped_cmd = c.injector.log[0][4]
    if passes:
        assert out[2] == FLAG_FAULT
        assert out[elem] == flipped_cmd and c.cmd[elem] == flipped_cmd
        assert c.cmd_good.tolist() == c.cmd.tolist()  # it passed: the new good command
    else:
        assert out[2] == FLAG_FAULT | _DR
        assert [out[0], out[1]] == good and c.cmd.tolist() == good
        assert c.cmd_good.tolist() == good  # not updated by a failed decision
        assert c.n_recover == 0  # the output check replaces, it doesn't reset


class _CorruptAt:
    """Sets A's state at the start of decision k, as a state fault would."""

    def __init__(self, inner, k: int, action) -> None:
        self.inner, self.k, self.action = inner, k, action
        self.params = inner.params

    def reset(self, hello):
        return self.inner.reset(hello)

    def step(self, obs):
        if obs.k == self.k:
            self.action(self.inner)
        return self.inner.step(obs)


def test_nan_in_kf_x_with_the_detector_on_recovers_and_keeps_the_target() -> None:
    nan = lambda c: c.kf_x.__setitem__((0, 0), math.nan)  # noqa: E731
    ctl = _CorruptAt(cl.ClassicalController({"detect": 1}), 150, nan)
    res, log = _run(ctl, "sine", duration=3.0)
    flags = [r["ctl_flags"] for r in log.rows]
    assert res.status == "completed"
    assert flags[150] == _DR and sum(1 for f in flags if f) == 1
    assert ctl.inner.n_recover == 1 and ctl.inner.n_inits >= 2  # re-acquired
    warm = [r for r in log.rows if r["t_us"] >= 1_000_000]
    assert all(r["in_fov"] == 1 for r in warm)
    assert sum(r["cmd_invalid"] for r in log.rows) == 0


def test_r44_short_no_false_alarm_and_rows_unchanged() -> None:
    # R4.4 / R4.5, short version: detect=1 without a fault raises no flag and
    # leaves every row as detect=0 gives it. Step seed 3 holds the jump A
    # coasts through at 21 s (docs/ctl_a.md §5.1), where det_v_max = 2 rad/s
    # fired; the full 40-run check is recorded in docs/faults_a.md.
    for traj, dur in (("sine", 3.0), ("random", 3.0), ("static", 1.0)):
        _, on = _run(cl.ClassicalController({"detect": 1}), traj, duration=dur)
        _, off = _run(cl.ClassicalController(), traj, duration=dur)
        assert all(r["ctl_flags"] == 0 for r in on.rows)
        assert _same_rows(on.rows, off.rows), traj
    from jn_sim.config import resolve_config

    spy_rates = []

    class _Rates:
        """A with the detector on, recording the filter's largest |rate|."""

        def __init__(self):
            self.inner = cl.ClassicalController({"detect": 1})
            self.params = self.inner.params

        def reset(self, hello):
            return self.inner.reset(hello)

        def step(self, obs):
            out = self.inner.step(obs)
            spy_rates.append(float(np.abs(self.inner.kf_x[:, 1]).max()))
            return out

    cfg = resolve_config(scenario="track-step-v1", seed=3, duration=21.5).config
    log = MemLogger()
    link = InProcLink(_Rates())
    link.controller_meta = {}
    res = Simulator(cfg, 3).run("lockstep", link, episodes=1, duration_s=21.5, host=Host(),
                                logger=log)
    assert res.status == "completed" and len(log.rows) == 2150
    assert all(r["ctl_flags"] == 0 for r in log.rows)
    # The filter's rate there exceeds the spec's 2 rad/s, inside det_v_max = 3.
    assert 2.0 < max(spy_rates) < 3.0  # docs/faults_a.md: 2.26 rad/s at k = 2104


def test_detect_parameter_validation() -> None:
    assert cl.ClassicalController({"detect": 1}).detect is True
    assert cl.ClassicalController().detect is False
    with pytest.raises(ValueError, match="detect"):
        cl.ClassicalController({"detect": 2})
    with pytest.raises(ValueError, match="det_v_max"):
        cl.ClassicalController({"det_v_max": 0.0})


# =========================================================================== #
# T4: the campaign script (R5, R6.3, R6.4)
# =========================================================================== #
import importlib.util  # noqa: E402
import io  # noqa: E402
import signal  # noqa: E402
import time  # noqa: E402


@pytest.fixture(scope="module")
def fc():
    spec = importlib.util.spec_from_file_location("fault_campaign", REPO / "scripts" / "fault_campaign.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pair(n=400, k0=100):
    zeros = np.zeros(n)
    twin = {"pan": zeros.copy(), "tilt": zeros.copy(), "in_fov": np.ones(n, dtype=np.int64),
            "ctl_flags": np.zeros(n, dtype=np.int64), "cmd_invalid": np.zeros(n, dtype=np.int64),
            "cmd_clamped": np.zeros(n, dtype=np.int64), "ctl_us": zeros.copy()}
    f = {k: v.copy() for k, v in twin.items()}
    f["ctl_flags"][k0] = FLAG_FAULT
    return f, twin


def _dev(f, lo, hi, deg):
    f["pan"][lo:hi] = math.radians(deg)


def test_outcome_classification_one_pair_per_class(fc) -> None:
    # R5.4 on constructed periods pairs (b = 0.1 deg, h = 50).
    cases = {}
    f, t = _pair()
    _dev(f, 100, 150, 0.05)
    cases["masked"] = (f, t, 0)
    f, t = _pair()
    _dev(f, 100, 151, 0.5)
    cases["recovered"] = (f, t, 51)
    f, t = _pair()
    _dev(f, 100, 201, 0.5)
    f["in_fov"][120:150] = 0
    cases["lost_reacquired"] = (f, t, 101)
    f, t = _pair()
    _dev(f, 100, 400, 0.5)
    f["in_fov"][120:] = 0
    cases["lost_not_recovered"] = (f, t, "")
    f, t = _pair()
    _dev(f, 100, 400, 0.3)
    cases["degraded"] = (f, t, "")
    f, t = _pair()
    _dev(f, 100, 380, 0.3)  # back in the band for 20 < h periods
    cases["degraded "] = (f, t, "")
    for name, (f, t, pers) in cases.items():
        out = fc.classify(f, t, band_deg=0.1, hold=50)
        assert out["outcome"] == name.strip(), name
        assert out["k0"] == 100 and out["persistence"] == pers, name
    f, t = _pair()
    f["ctl_flags"][:] = 0
    assert fc.classify(f, t)["outcome"] == "not_injected"
    f, t = _pair()
    assert fc.classify(f, t, crashed=True)["outcome"] == "crash"
    # The twin out of view too: not an extra loss.
    f, t = _pair()
    _dev(f, 100, 400, 0.5)
    f["in_fov"][120:] = 0
    t["in_fov"][120:] = 0
    assert fc.classify(f, t)["outcome"] == "degraded"


def test_dev_records_reclassify_exactly_at_any_band(fc) -> None:
    rng = np.random.default_rng(3)
    for _ in range(50):
        f, t = _pair(n=300, k0=50)
        f["pan"][50:] = np.radians(np.abs(rng.normal(0, 0.3, 250)) * (rng.random() < 0.7))
        if rng.random() < 0.3:
            f["in_fov"][200:230] = 0
        out = fc.classify(f, t, band_deg=0.1, hold=20)
        recs = json.loads(out["dev_records"])
        for band in (0.1, 0.3, 0.5, 1.0, 2.0):
            direct = fc.classify(f, t, band_deg=band, hold=20)
            got = fc.outcome_at(recs, out["k0"], out["n_periods"], out["extra_losses"],
                                out["in_view_end"], band, 20)
            assert got == (direct["outcome"], direct["persistence"]), band


def test_detection_latency_and_false_alarms(fc) -> None:
    flags = np.zeros(50, dtype=np.int64)
    flags[10] = FLAG_FAULT
    flags[12] |= FLAG_DETECT | FLAG_RECOVER
    flags[30] |= FLAG_DETECT  # after the recovery: no fault pending
    flags[5] |= FLAG_DETECT  # before the fault
    out = fc.detection(flags, 10)
    assert (out["det_fired"], out["det_first_k"], out["det_latency"]) == (1, 12, 2)
    assert out["det_n"] == 3 and out["rec_n"] == 1 and out["det_false"] == 2


def test_run_list_layout(fc) -> None:
    runs = fc.single_runs()
    single = [r for r in runs if r["kind"] == "single"]
    assert len(single) == 5 * 64 * 10 * 2 + 32 * 10  # R6.1: 6720
    assert len({r["run_id"] for r in runs}) == len(runs)
    for site in ("kf_P", "pid_i", "cmd_bitflip"):
        g = [r for r in single if r["site"] == site and r["detect"] == 0]
        n_elem = fc.SITES[site].n_elem
        for bit in (0, 31):
            b = [r for r in g if r["bit"] == bit]
            assert sorted(r["scenario"] for r in b) == ["track-random-v1"] * 5 + ["track-sine-v1"] * 5
        for sc in fc.SINGLE_SCENARIOS:  # each scenario sees every seed, each element
            assert {r["seed"] for r in g if r["scenario"] == sc} == set(range(10))
        counts = [sum(1 for r in g if r["elem"] == e) for e in range(n_elem)]
        assert max(counts) - min(counts) <= 10
        # the element isn't tied to the scenario or the seed's parity
        assert len({(r["elem"], r["scenario"]) for r in g}) == 2 * n_elem
        assert len({(r["elem"], r["seed"] % 2) for r in g}) == 2 * n_elem
    # detector off and on share k0; cmd_bitflip only off; k0 in the window
    on = {(r["site"], r["bit"], r["trial"]): r["fault"] for r in single if r["detect"] == 1}
    for r in single:
        if r["detect"] == 0 and r["site"] != "cmd_bitflip":
            assert on[(r["site"], r["bit"], r["trial"])] == r["fault"]
        k = faults.parse_spec(r["fault"]).k
        assert 200 <= k < 2000
    assert not any(r["site"] == "cmd_bitflip" and r["detect"] for r in single)
    rate = [r for r in fc.rate_runs() if r["kind"] == "rate"]
    assert len(rate) == 6 * 3 * 3 * 10 + 5 * 3 * 3 * 10  # R6.2: 990
    full = fc.with_twins(single)
    twins = [r for r in full if r["kind"] == "twin"]
    assert len(twins) == 40 and full[:40] == twins


def test_campaign_logger_writes_the_same_bytes(fc, tmp_path) -> None:
    from jn_sim.config import resolve_config
    from jn_sim.runlog import RunLogger

    texts = []
    for i, cls in enumerate((RunLogger, None)):
        res = resolve_config(scenario="track-sine-v1", seed=1, duration=0.4)
        cfg = res.config
        kw = dict(seed=1, scenario=res.scenario, overrides=res.overrides,
                  scenario_exact=res.scenario_exact, endpoint_type="inproc",
                  warmup_s=cfg.run.warmup_s, success_in_fov=cfg.run.success_in_fov)
        if cls is RunLogger:
            logger = RunLogger(tmp_path / "plain", cfg, **kw)
        else:
            logger = fc._CampaignLogger(tmp_path / "camp" / "r1", cfg, **kw)
        link = InProcLink(cl.ClassicalController())
        link.controller_meta = {}
        Simulator(cfg, 1).run("lockstep", link, episodes=1, duration_s=0.4, host=Host(),
                              logger=logger)
        if cls is RunLogger:
            (run_dir,) = (tmp_path / "plain").iterdir()
            texts.append((run_dir / "periods.csv").read_bytes())
            plain_summary = json.loads((run_dir / "summary.json").read_text())
        else:
            assert not (tmp_path / "camp" / "r1" / "periods.csv").exists()
            texts.append(logger.csv_text.encode("utf-8"))
            camp_summary = json.loads((tmp_path / "camp" / "r1" / "summary.json").read_text())
    # Same layout and line endings, same values apart from the timing columns.
    lines = [t.decode("utf-8").split("\r\n") for t in texts]
    assert len(lines[0]) == len(lines[1]) == 42 and lines[0][0] == lines[1][0]
    assert lines[0][-1] == lines[1][-1] == ""  # both end in \r\n
    import csv as _csv

    rows = [list(_csv.DictReader(io.StringIO(t.decode("utf-8")))) for t in texts]
    assert fc.nontiming_equal(rows[0], rows[1]) == (True, "identical")
    assert plain_summary["overall"]["error"] == camp_summary["overall"]["error"]
    assert plain_summary["overall"]["mission"] == camp_summary["overall"]["mission"]


_TINY = ["--sites", "pid_i", "cmd_bitflip", "--bits", "31", "62", "--trials", "2",
         "--duration", "0.6", "--window", "20", "40", "--hold", "10", "--detect", "0", "1"]


def _campaign(args, out, **kw):
    cmd = [sys.executable, str(REPO / "scripts" / "fault_campaign.py"), "run", *args,
           "--out", str(out), "--progress", "1"]
    return subprocess.Popen(cmd, cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, env={**os.environ, "MPLBACKEND": "Agg"}, **kw)


def test_campaign_checks_ctrl_c_and_resume_give_the_same_campaign_csv(fc, tmp_path) -> None:
    # R5.2 (twin rerun, null faults), R6.3 (run list first), Ctrl-C (runs in
    # progress marked, kept out of the tables) and resume (skips finished
    # runs, same campaign.csv).
    straight = _campaign(["--campaign", "single", *_TINY, "--jobs", "1", "--tag", "a"], tmp_path / "a")
    out_a = straight.communicate(timeout=300)[0]
    assert straight.returncode == 0, out_a
    (da,) = (tmp_path / "a").iterdir()
    det = json.loads((da / "determinism.json").read_text())
    assert det["pass"] and det["twin_rerun"]["pass"]
    assert len([k for k in det if k.startswith("null_")]) == 11
    runlist = fc._read_csv(da / "runlist.csv")
    assert len(runlist) == len(fc._read_csv(da / "campaign.csv")) > 10

    # Interrupted with Ctrl-C (SIGINT to the process group, as a terminal
    # sends it), in a pool of two workers.
    proc = _campaign(["--campaign", "single", *_TINY, "--jobs", "2", "--tag", "b", "--no-checks"],
                     tmp_path / "b", start_new_session=True)
    deadline = time.time() + 120
    db = None
    while time.time() < deadline:
        dirs = list((tmp_path / "b").glob("faults_*")) if (tmp_path / "b").exists() else []
        if dirs:
            db = dirs[0]
            if len(list(db.glob("runs/*/result.json"))) >= 3:
                break
        time.sleep(0.05)
    os.killpg(proc.pid, signal.SIGINT)
    out_b = proc.communicate(timeout=120)[0]
    assert proc.returncode == 130, out_b
    missing = fc._read_csv(db / "incomplete.csv")
    done = fc._read_csv(db / "campaign.csv")
    assert missing and done and len(missing) + len(done) == len(runlist)
    assert {r["run_id"] for r in done}.isdisjoint({r["run_id"] for r in missing})
    assert all(r["status"] == "completed" for r in done)

    resumed = _campaign(["--resume", str(db), "--jobs", "1"], tmp_path / "unused")
    out_c = resumed.communicate(timeout=300)[0]
    assert resumed.returncode == 0, out_c
    assert "resuming:" in out_c
    assert (db / "campaign.csv").read_bytes() == (da / "campaign.csv").read_bytes()
    assert not fc._read_csv(db / "incomplete.csv")
