"""Fault injection (spec_faults.md R1, R2). Shared with the Jetson controller.

A fault flips exactly one bit of one element of one named *site*, an array of
values a controller holds, in the value's own representation: float64 sites
through a ``uint64`` view, float32 sites through a ``uint32`` view (R1.1). Bits
are IEEE 754 bit indices, 0 = the least significant mantissa bit (R1.2).

* :func:`parse_spec` reads ``SITE:KEY=VALUE[,KEY=VALUE...]`` (R2.1): a single
  fault ``kf_x:k=1234,elem=2,bit=62`` or a fault rate ``pid_i:p=0.001``.
  :func:`check_spec` checks it against the sites a controller declares.
* :class:`Injector` applies one spec to one site. A controller calls
  :meth:`Injector.begin` at the start of each decision, :meth:`Injector.hit`
  at the site's injection point (R1.3) and :meth:`Injector.end` at the end,
  which returns the CMD flag bit 0 for a decision with a flip (R2.3).
* :class:`CmdBitflip` wraps any controller and flips a bit of the float32
  command it returns, as sent on the wire (R2.5, sim R11.3).

Rate mode draws from a generator seeded from HELLO's ``ctl_seed`` (sim R8.12)
and a stable hash of the site name (``zlib.crc32``; Python's ``hash()`` of a
string is salted per process). It makes the same three draws every decision
(flip or not, element, bit), so whether and where decision k flips depends
only on the seed, the episode, the site and k (R2.2).

Standard library and numpy only (R2.7).
"""

from __future__ import annotations

import math
import re
import zlib
from dataclasses import dataclass
from typing import Any

import numpy as np

from .protocol import FLAG_FAULT

STATE = "state"  # carried between decisions; flipped at the start of a decision (R1.3)
PER_DECISION = "per-decision"  # produced and used within a decision (R1.3)
WIRE = "wire"  # the command as sent (R2.5)

_WIDTHS = {64: (np.float64, np.uint64), 32: (np.float32, np.uint32)}
# Bit classes (R1.2): width -> (sign bit, first exponent bit, last exponent bit)
_CLASSES = {64: (63, 52, 62), 32: (31, 23, 30)}


@dataclass(frozen=True)
class Site:
    """A named array of a controller's values (R1.1)."""

    name: str
    n_elem: int  # elements, by flat index
    width: int  # 64 (float64) or 32 (float32)
    kind: str  # STATE, PER_DECISION or WIRE


CMD_BITFLIP = Site("cmd_bitflip", 2, 32, WIRE)  # 0 = pan, 1 = tilt (R2.5)


def bit_class(bit: int, width: int) -> str:
    """``"sign"``, ``"exponent"`` or ``"mantissa"`` (R1.2)."""
    sign, e_lo, e_hi = _CLASSES[width]
    if bit == sign:
        return "sign"
    if e_lo <= bit <= e_hi:
        return "exponent"
    if 0 <= bit < e_lo:
        return "mantissa"
    raise ValueError(f"bit {bit} out of range for a {width}-bit value")


# --------------------------------------------------------------------------- #
# Flips (R1.1)
# --------------------------------------------------------------------------- #
def flip_bit(arr: np.ndarray, elem: int, bit: int) -> None:
    """Flip ``bit`` of element ``elem`` (flat index) of ``arr`` in place.

    ``arr`` must be a C-contiguous float64 or float32 array, so the flat view
    is the array's own memory and the flip is the value the owner uses.
    """
    if not arr.flags.c_contiguous:
        raise ValueError("fault site arrays must be C-contiguous")
    if arr.dtype == np.float64:
        u = arr.reshape(-1).view(np.uint64)
        u[elem] ^= np.uint64(1 << bit)
    elif arr.dtype == np.float32:
        u = arr.reshape(-1).view(np.uint32)
        u[elem] ^= np.uint32(1 << bit)
    else:
        raise TypeError(f"fault sites are float64 or float32, not {arr.dtype}")


def flipped(value: float, bit: int, width: int = 64) -> float:
    """``value`` with ``bit`` flipped in its float64 or float32 representation."""
    ftype, _ = _WIDTHS[width]
    a = np.array([value], dtype=ftype)
    flip_bit(a, 0, bit)
    return float(a[0])


def bits(value: float, width: int = 64) -> int:
    """The IEEE 754 bit pattern of ``value`` as an unsigned integer."""
    ftype, utype = _WIDTHS[width]
    return int(np.array([value], dtype=ftype).view(utype)[0])


# --------------------------------------------------------------------------- #
# Specs (R2.1)
# --------------------------------------------------------------------------- #
class FaultSpecError(ValueError):
    """A fault spec that can't be parsed or doesn't fit the controller (R2.1)."""


_SITE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SINGLE_KEYS = ("k", "elem", "bit")
_RATE_KEYS = ("p",)


@dataclass(frozen=True)
class FaultSpec:
    """A parsed fault spec: single (k, elem, bit) or rate (p) (R2.1)."""

    site: str
    k: int | None = None
    elem: int | None = None
    bit: int | None = None
    p: float | None = None

    @property
    def mode(self) -> str:
        return "rate" if self.p is not None else "single"

    @property
    def text(self) -> str:
        """The canonical spec string; :func:`parse_spec` reads it back."""
        if self.mode == "rate":
            return f"{self.site}:p={self.p!r}"
        return f"{self.site}:k={self.k},elem={self.elem},bit={self.bit}"

    def to_dict(self) -> dict[str, Any]:
        """For the controller metadata's ``fault`` field (R2.4, sim R8.10)."""
        d: dict[str, Any] = {"spec": self.text, "site": self.site, "mode": self.mode}
        if self.mode == "rate":
            d["p"] = self.p
        else:
            d.update(k=self.k, elem=self.elem, bit=self.bit)
        return d


def _int_value(text: str, key: str, raw: str) -> int:
    if not re.fullmatch(r"[0-9]+", raw):
        raise FaultSpecError(f"fault spec {text!r}: {key} must be a non-negative integer, got {raw!r}")
    return int(raw)


def parse_spec(text: str) -> FaultSpec:
    """Parse ``SITE:KEY=VALUE[,KEY=VALUE...]`` (R2.1).

    Single fault: exactly ``k``, ``elem`` and ``bit``, non-negative integers.
    Fault rate: exactly ``p``, a number in [0, 1]. Whether the site exists and
    the element and bit are in range is checked by :func:`check_spec`, against
    the controller's sites.
    """
    if not isinstance(text, str) or ":" not in text:
        raise FaultSpecError(f"fault spec {text!r} must be SITE:KEY=VALUE[,KEY=VALUE...]")
    site, _, rest = text.partition(":")
    site = site.strip()
    if not _SITE_RE.match(site):
        raise FaultSpecError(f"fault spec {text!r}: bad site name {site!r}")
    raw: dict[str, str] = {}
    for item in rest.split(","):
        key, sep, val = item.partition("=")
        key, val = key.strip(), val.strip()
        if not sep or not key or not val:
            raise FaultSpecError(f"fault spec {text!r}: {item.strip()!r} must be KEY=VALUE")
        if key in raw:
            raise FaultSpecError(f"fault spec {text!r}: key {key!r} given twice")
        raw[key] = val
    keys = set(raw)
    unknown = keys - set(_SINGLE_KEYS) - set(_RATE_KEYS)
    if unknown:
        raise FaultSpecError(
            f"fault spec {text!r}: unknown key(s) {', '.join(sorted(unknown))}; a single fault "
            "takes k, elem and bit, a fault rate takes p"
        )
    if keys == set(_RATE_KEYS):
        try:
            p = float(raw["p"])
        except ValueError:
            raise FaultSpecError(f"fault spec {text!r}: p must be a number, got {raw['p']!r}") from None
        if not (math.isfinite(p) and 0.0 <= p <= 1.0):
            raise FaultSpecError(f"fault spec {text!r}: p must be in [0, 1], got {raw['p']!r}")
        return FaultSpec(site, p=p)
    if keys == set(_SINGLE_KEYS):
        k, elem, bit = (_int_value(text, key, raw[key]) for key in _SINGLE_KEYS)
        return FaultSpec(site, k=k, elem=elem, bit=bit)
    raise FaultSpecError(
        f"fault spec {text!r}: a single fault takes exactly k, elem and bit; a fault rate "
        f"takes exactly p (got {', '.join(sorted(keys))})"
    )


def sites_for(own: dict[str, Site]) -> dict[str, Site]:
    """A controller's own sites plus the wire site every controller has."""
    return {**own, CMD_BITFLIP.name: CMD_BITFLIP}


def check_spec(spec: FaultSpec, own: dict[str, Site], controller: str) -> Site:
    """Check ``spec`` against a controller's sites (R2.1, R2.6); return the site.

    ``own`` holds the controller's own sites; ``cmd_bitflip`` is always allowed.
    """
    sites = sites_for(own)
    site = sites.get(spec.site)
    if site is None:
        raise FaultSpecError(
            f"fault spec {spec.text!r}: unknown site {spec.site!r} for controller "
            f"{controller!r} (sites: {', '.join(sites)})"
        )
    if spec.mode == "single":
        if spec.elem >= site.n_elem:
            raise FaultSpecError(
                f"fault spec {spec.text!r}: elem {spec.elem} out of range for site "
                f"{site.name!r} (0..{site.n_elem - 1})"
            )
        if spec.bit >= site.width:
            raise FaultSpecError(
                f"fault spec {spec.text!r}: bit {spec.bit} out of range for site "
                f"{site.name!r} (0..{site.width - 1})"
            )
    return site


# --------------------------------------------------------------------------- #
# The injector (R1.3, R2.2, R2.3)
# --------------------------------------------------------------------------- #
_LOG_CAP = 64  # flips kept in Injector.log per episode


class Injector:
    """Applies one fault spec to one site.

    Per decision k the controller calls :meth:`begin` (start of the decision),
    :meth:`hit` with the site's array at its injection point, then :meth:`end`
    (returns the CMD flags to OR in). A state site's injection point is right
    after :meth:`begin` (R1.3).

    * Single mode: the flip is due from decision ``k`` on and lands at the
      first injection point at or after it, once per episode. For a state site
      that is the start of decision k; a per-decision site that isn't produced
      in decision k gets it at the next decision that produces it (R1.3).
    * Rate mode: each decision draws (flip or not, element, bit). A draw that
      lands on a per-decision site not produced in that decision is dropped
      and counted in ``n_dropped`` (R2.3).

    ``repeat`` flips the same bit that many times per application. It exists
    for the null fault of R5.2 (``repeat=2`` leaves every value unchanged but
    still sets flag bit 0); it isn't part of the spec string.
    """

    def __init__(self, spec: FaultSpec, site: Site, repeat: int = 1) -> None:
        if spec.site != site.name:
            raise ValueError(f"spec for site {spec.site!r} given site {site.name!r}")
        self.spec = spec
        self.site = site
        self.name = site.name
        self.at_start = site.kind == STATE
        self.repeat = int(repeat)
        self._key = zlib.crc32(site.name.encode("ascii"))  # stable across processes
        self.reset(0)

    def reset(self, ctl_seed: int) -> None:
        """Start an episode with HELLO's ``ctl_seed`` (sim R8.12)."""
        self.ctl_seed = int(ctl_seed)
        self.n_applied = 0  # decisions with a flip
        self.n_dropped = 0  # rate draws on a per-decision site not produced
        self.log: list[tuple[int, int, int, float, float]] = []  # (k, elem, bit, before, after)
        self._k = -1
        self._due = False
        self._elem = self._bit = 0
        self._flag = 0
        self._done = False  # single mode: applied this episode
        if self.spec.mode == "rate":
            ss = np.random.SeedSequence(self.ctl_seed, spawn_key=(self._key,))
            self._rng = np.random.Generator(np.random.PCG64(ss))
            self._next = 0  # the decision whose draws come next from the generator

    def draws(self, k: int) -> tuple[float, int, int]:
        """Rate mode: decision k's draws (u, elem, bit); flip if u < p.

        Advances the generator through decisions skipped since the last call,
        so decision k always gets the k-th triple of the stream.
        """
        rng = self._rng
        n_elem, width = self.site.n_elem, self.site.width
        u, e, b = 1.0, 0, 0
        while self._next <= k:
            u = rng.random()
            e = int(rng.integers(n_elem))
            b = int(rng.integers(width))
            self._next += 1
        return u, e, b

    def begin(self, k: int) -> None:
        """Start of decision k."""
        self._k = k
        self._flag = 0
        spec = self.spec
        if spec.mode == "rate":
            u, self._elem, self._bit = self.draws(k)
            self._due = u < spec.p
        else:
            self._due = not self._done and k >= spec.k
            self._elem, self._bit = spec.elem, spec.bit

    def hit(self, arr: np.ndarray) -> None:
        """The site's injection point in this decision: flip if due."""
        if not self._due:
            return
        self._due = False
        elem, bit = self._elem, self._bit
        flat = arr.reshape(-1)
        before = float(flat[elem])
        for _ in range(self.repeat):
            flip_bit(arr, elem, bit)
        if len(self.log) < _LOG_CAP:
            self.log.append((self._k, elem, bit, before, float(flat[elem])))
        self.n_applied += 1
        self._done = True
        self._flag = FLAG_FAULT

    def end(self) -> int:
        """End of the decision: CMD flags to OR in (R2.3)."""
        if self._due and self.spec.mode == "rate":
            self.n_dropped += 1  # the site wasn't produced in this decision
        self._due = False
        return self._flag


# --------------------------------------------------------------------------- #
# The command-output wrapper (R2.5, sim R11.3)
# --------------------------------------------------------------------------- #
class CmdBitflip:
    """Wraps a controller and flips one bit of the float32 pan or tilt it
    returns, as sent on the wire (R2.5). Elements 0 = pan, 1 = tilt; bits 0-31.

    The inner controller's state keeps the unflipped command. The flipped
    value is returned as the Python float of the float32, which the wire packs
    back bit for bit, with one exception: a signalling NaN is quieted on the
    way (bit 22 set), a property of CPython's float32 packing on this
    platform (``docs/faults_a.md``).
    """

    def __init__(self, inner: Any, spec: FaultSpec) -> None:
        if spec.site != CMD_BITFLIP.name:
            raise ValueError(f"CmdBitflip takes a cmd_bitflip spec, not {spec.site!r}")
        self.inner = inner
        self.params = getattr(inner, "params", {})
        self.injector = Injector(spec, CMD_BITFLIP)
        self._buf = np.zeros(2, dtype=np.float32)

    def reset(self, hello) -> str:
        name = self.inner.reset(hello)
        self.injector.reset(hello.ctl_seed)
        return name

    def step(self, obs):
        result = self.inner.step(obs)
        if len(result) == 2:
            pan, tilt = result
            flags = 0
        else:
            pan, tilt, flags = result
        inj = self.injector
        inj.begin(int(obs.k))
        buf = self._buf
        with np.errstate(over="ignore"):  # float64 -> float32 as the wire converts
            buf[0] = pan
            buf[1] = tilt
        inj.hit(buf)
        return float(buf[0]), float(buf[1]), int(flags) | inj.end()
