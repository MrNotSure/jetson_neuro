# Controller A under faults

Software bit flips in controller A's values, run in lockstep on the Mac, each
faulted run against its clean twin. The requirements (R1–R9) and tasks
(T1–T10) are in `docs/spec_faults.md`; "A R…" refers to `docs/spec_ctl_a.md`
and "sim R…" to `docs/spec_sim.md`. This file covers T1–T6: the harness, A's
fault sites, A's detector, the campaign script and both campaigns (§1–§11),
and the board session with the Jetson sample (R7) and the detector's time on
the board (R8) in §12. The data are in `traces/faults_a_20261217/`.

The campaign results are from code `d28ff3f` (`git_dirty` false), Python
3.12.15, numpy 2.5.4, on the Mac (arm64), 23 Nov 2026. The board session ran
code `09dfd04` on 17 Dec 2026, with the same `src/` tree (§12.1). The
tracking results under faults are emulated. No energy is measured here: the
detector's energy in §12.4 is an estimate from its time.

## 1. Summary

- **One fault site is lethal: A's own command, bit 62 (exponent MSB).**
  - Detector off, single faults: 10 of the 10 runs at that bit lost the
    target or crashed (9 losses, 1 controller exception). No other site and no
    other bit of any site lost the target.
  - At rate 10⁻² per decision: 12 extra losses, 2 unrecovered, 5 of 30
    episodes failed, 1 crash.
  - The mechanism is A's servo model, which isn't a fault site (R3.3).
    - A feeds the flipped command (about 10³⁰⁷) to the model, so the model
      overflows or turns NaN.
    - Nothing resets the model, so A never recovers.
- **The detector removes every loss, crash and invalid command in both
  campaigns.** It costs no false alarms on clean runs, and the output check
  (R4.3) is what does the work.
- **The filter state, covariance and integrator absorb their faults.**
  - At a band of 1.75° (§4), 98–100 % of `kf_x`, `kf_P` and `pid_i` flips are
    masked, with no losses.
  - Perception (`meas`) moves the camera most: 20.5 % leave the 1.75° band,
    and d reaches up to 27°. It still never loses the target.
- **The spec's band of 0.1° doesn't separate outcomes.**
  - Once any flip reaches the wire, the faulted run and its twin decorrelate.
  - Two healthy, decorrelated runs differ by a median of 0.21°, and the
    difference reaches 1.5°.
  - So at 0.1° almost every flip that isn't masked is "degraded", and none is
    "recovered".
  - Both bands are reported, and the campaign data allow reclassification at
    any band (§4).
- **On the Jetson the sample isn't bit-identical, but it gives the same
  results at 1.75°** (§12).
  - 30 of the 57 sampled runs are identical in every non-timing column.
    The other 27, including 6 clean twins, differ from some period on, by
    one float32 ulp of a command at first.
  - The cause is the C maths library. glibc on the board and the Mac's libm
    round `sin`, `cos`, `atan` and `atan2` differently in the last bit for
    1–6 % of inputs.
  - Under the weaker criterion decided for this case, all 57 runs agree in
    completion, k₀, detection and mission metrics, and in their outcome
    class at 1.75°. At 0.1°, 4 single-fault runs on one seed flip between
    masked and degraded.
- **The detector costs 23.5 µs per decision on the board** (+5.0 % of A's
  median step), so about **10 µJ per decision as an estimate**, not a
  measurement (§12.4).

## 2. What was built

### 2.1 The harness (`src/jn_sim/faults.py`, T1)

- **Spec** (R2.1): `SITE:k=K,elem=E,bit=B` (single fault) or `SITE:p=P`
  (fault rate).
  - Unknown sites and keys, out-of-range elements and bits, and p outside
    [0, 1] are rejected.
  - `jn-sim ctl --fault SPEC` exits with status 2 and a `jn-sim ctl: --fault:
    fault spec …` message, like a bad `--param`.
- **Flip** (R1.1): in place, through a `uint64` view of float64 sites or a
  `uint32` view of float32 sites. Bit 0 is the mantissa LSB (R1.2).
- **Single mode:**
  - A state site flips at the start of decision k, before anything reads it.
  - A per-decision site flips between production and first use, in the first
    decision at or after k that produces it (R1.3).
- **Rate mode** (R2.2):
  - **Seed:** `SeedSequence(ctl_seed, spawn_key=(crc32(site),))`. `zlib.crc32`
    is stable across processes, which Python's salted `hash()` isn't (a test
    checks it under another `PYTHONHASHSEED`).
  - **Draws:** each decision makes three draws (flip or not, element, bit),
    whatever happened before.
  - **Skipped decisions:** the generator is advanced through them, so decision
    k always gets the k-th triple.
  - **Dropped draws:** a draw on a per-decision site that isn't produced in
    that decision is dropped and counted (`n_dropped`).
  - **Episodes:** the injector resets at every `reset(hello)`.
- **Flags and metadata:** flag bit 0 is set in each decision with a flip
  (R2.3). The spec goes into the controller metadata's `fault` field as a dict,
  and so into `meta.json` (R2.4).
- **`cmd_bitflip`** (R2.5, sim R11.3) wraps any controller and flips a bit of
  the float32 pan or tilt it returns. The wrapped controller keeps the
  unflipped command.
- **`testctl.make_controller(name, params, fault=None)`** wires all of this:
  - A's own sites go to A;
  - `cmd_bitflip` wraps any controller;
  - `hold` and `centroid` accept only `cmd_bitflip`.
- **Import boundary:** `jn_sim.faults` joined the allowlist of the
  import-boundary test, which also passes with `--fault cmd_bitflip:p=0.5`
  (R2.7).

### 2.2 A's sites (`src/jn_sim/classical.py`, T2)

Element order is the flat index of each site's array:

| Site | Kind | Elements | Injection point |
|---|---|---|---|
| `meas` | per-decision | 0 u, 1 v (px), 2 t (s) | after the tracker gives this decision's cluster. The filter update, the PID's image error and the pose lookup at t all read `meas` (R3.1). The event count stays in the tracker |
| `kf_x` | state | 0 pan angle, 1 pan rate, 2 tilt angle, 3 tilt rate | start of the decision |
| `kf_P` | state | 0–2 pan p00, p01, p11; 3–5 tilt p00, p01, p11 | start of the decision |
| `pid_i` | state | 0 pan, 1 tilt (∫e dt, rad s) | start of the decision |
| `cmd` | per-decision, state in ACQUIRE | 0 pan, 1 tilt (rad) | after A computes the command; then the output check, then A stores it in `cmd`, feeds its servo model and returns it. In ACQUIRE the computed command is the held `cmd`, so a flip persists until A computes a new one (R3.2) |
| `cmd_bitflip` | wire | 0 pan, 1 tilt (float32) | the returned command, as sent |

- **The measured code path is untouched.** With `fault=None` and the detector
  off, `_command` runs exactly the measured code and returns a 2-tuple. The
  injection points cost one `is None` check each (R2.8).
- **A float64 command beyond float32's range can't go on the wire as is.**
  `struct` raises `OverflowError` packing a finite value beyond float32's
  range into the float32 CMD. A's fault path therefore converts such a value
  the way an IEEE float64 → float32 conversion does (±inf, or ±FLT_MAX within
  half an ulp). So it reaches the simulator as data (sim R8.9) instead of
  aborting the run. A's memory keeps the float64 value. Only a fault can
  produce such a command, since A clamps its own setpoints.

### 2.3 Detector and recovery (`detect=1`, T3)

The parameters are new in A's `params`: `detect` (0 or 1, default 0),
`det_v_max` = 3 rad/s, `det_p_max` = 1 rad², `det_pv_max` = 1 (rad/s)².

- **State check** (R4.1), at the start of a decision after any state fault:
  - **Filter and PID** (`kf_x`, `kf_P`, `pid_i`): finite, the angle within the
    limit plus the half-FOV, the rate ≤ `det_v_max`, the covariance positive
    and bounded with the 10⁻⁹ rounding margin, and |ki · ∫| ≤ `i_max_deg`
    (+10⁻⁹).
  - **Only with a track** (TRACK or COAST). In ACQUIRE the filter and PID
    aren't read before the next acquisition rewrites them. And at an episode's
    start `kf_P` is zero, so a check there would fail p00 > 0 on every clean
    run (§9, deviation 3).
  - **`cmd`** is checked always: |cmd| within the clamp bounds. ACQUIRE holds
    it.
  - **Recovery** (flags 1 and 2): the filter and PID as at an episode's start,
    ACQUIRE, and `cmd` set back to `cmd_good`. The servo model stays, because
    the camera didn't move. The decision then goes on in ACQUIRE.
- **Measurement check** (R4.2), after the `meas` fault point: u in
  [−0.5, W − 0.5], v in [−0.5, H − 0.5], t in [t_start, t_end). A failed check
  discards the measurement (flags 1 and 2), and the decision coasts (or stays
  in ACQUIRE).
- **Output check** (R4.3), after the `cmd` fault point: a non-finite or
  out-of-clamp command is replaced by `cmd_good` (flags 1 and 2).
- **`cmd_good`** is updated only after a decision whose command passed.

### 2.4 Campaign script (`scripts/fault_campaign.py`, T4)

```sh
.venv/bin/python scripts/fault_campaign.py run --campaign single --jobs 6   # R6.1
.venv/bin/python scripts/fault_campaign.py run --campaign rate --jobs 6     # R6.2
.venv/bin/python scripts/fault_campaign.py run --resume runs/faults_<UTC>_single --jobs 6
.venv/bin/python scripts/fault_campaign.py report --single runs/faults_<UTC>_single --rate runs/faults_<UTC>_rate
.venv/bin/python scripts/fault_campaign.py sample --single … --rate … --jobs 6   # R7 list + Mac reference runs
.venv/bin/python scripts/fault_campaign.py compare DIR_A DIR_B               # every non-timing column
```

- **Run list** (R6.3): `runlist.csv` is written before the first run, with
  every run's spec, scenario, seed and detector setting. Twins run first, one
  per scenario, seed and detector setting (R5.1).
- **Single-fault layout** (R6.1): within a site, run j = bit · 10 + trial.
  - The scenario alternates sine and random (j mod 2).
  - The element and seed follow the pair j div 2: the element cycles, and the
    seed cycles 0–9, shifted by one every 10 pairs. So each scenario sees
    every seed, and the element is tied neither to the scenario nor to the
    seed's parity.
  - k₀ is drawn uniformly from [200, 2000), keyed by the campaign seed 20261120
    and (site, bit, trial). So detector off and on share it.
- **Outcome** (R5.3, R5.4):
  - d_k is the angle between the two boresights, via `camera.camera_axes` and
    atan2(|a × b|, a · b), so it's exact at small angles.
  - An extra loss is an in-FOV 1 → 0 transition at or after k₀ where the twin
    is in view.
  - Each run also stores the suffix maxima of d from k₀ (`dev_records`). They
    fix the outcome and persistence at every band b ≥ the campaign's band
    exactly, without the periods files. A test checks this against direct
    classification.
- **Storage** (R6.4): every run keeps `meta.json`, `summary.json` and
  `result.json`. Twins keep `periods.csv`. A faulted run keeps
  `periods.csv.xz` only if it isn't masked: its rows are held in memory and
  written only when kept, so nothing is written and then removed.
- **Ctrl-C** stops the campaign:
  - runs in progress end at the next period boundary and get an `INCOMPLETE`
    marker;
  - `incomplete.csv` lists them, and they stay out of `campaign.csv`;
  - `--resume` skips the finished runs and renames an interrupted run's folder
    aside;
  - `campaign.csv` has no timing columns, so a resumed campaign gives the same
    file. A test interrupts a 2-worker campaign with SIGINT to its process
    group, resumes it, and compares the bytes.
- **Not in `periods.csv`:** each run also records A's track state per decision
  (`states.txt` for kept runs), `n_inits` and `n_jumps`, for §8.

## 3. Checks before the campaigns

- **R3.4, no behaviour change (40 runs, identical).**
  - Runs: the four v1 scenarios, seeds 0–9, with the default parameters, on
    the code at `0e32a33` (`src/` tree `8a190b7`) and the new code.
  - The old code came from `git archive 0e32a33 src scenarios
    scripts/eval_controllers.py` into a scratch folder and ran with
    `PYTHONPATH` on it. `jn_sim.__file__` pointed into the archive, and both
    sides' `git_sha` read `unknown` there.
  - All 40 runs are identical in every non-timing column of `periods.csv`,
    checked after T2 and again after T3 (R4.5).
  - A short version is in the suite: 3 s of sine and 4 s of step against a
    fresh `git archive` of `0e32a33`.
- **Timing (T2 Done when):** lockstep `ctl_us` p50 is 57.00 µs on the new code
  against 56.83 µs on the measured code, **+0.3 %**.
  - Three interleaved rounds of the four v1 scenarios, seeds 0–1, one job at a
    time; 72,000 periods each. The rounds ranged from −0.3 % to +1.5 %.
  - The Mac's load average was 5.5–6.5 from background software.
- **R4.4, no false alarms — the spec's `det_v_max` of 2 rad/s fired once.**
  - With the default `det_v_max` = 2 rad/s, one check fired: the rate check on
    `track-step-v1` seed 3, k = 2103.
  - This is the 5.6° jump that A coasts through for two periods
    (`docs/ctl_a.md` §5.1). The gated update that follows absorbs the jump as
    a rate: 2.06 rad/s, and 2.26 rad/s a period later with the detector off.
  - The largest rates elsewhere were 0.89 rad/s (sine) and 0.81 rad/s
    (random). No other check came within its bound.
  - **Changed to 3 rad/s** (spec Defaults table): 1.33× the largest rate over
    the 40 runs, half the servo's 6 rad/s limit.
  - With it: no flag bit 1 in any of the 40 runs. With `detect=1` they are
    also identical, every non-timing column, to the measured code.
  - The suite runs step seed 3 to 21.5 s, plus short sine, random and static.
- **R5.2, determinism.** Each campaign first reran a twin (identical) and ran a
  null fault per site, detector off and on (the top exponent bit flipped twice
  in one decision). All 11 null faults gave rows identical to the twin, apart
  from flag bit 0 in that decision (§9, deviation 4). This passed in both
  campaigns.
- **T4 smoke campaign:** 50 runs, A's five sites at bits 0, 22, 52, 62 and 63,
  two trials each, detector off.
  - Outcomes at 0.1°: 11 masked, 37 degraded, 1 lost and not recovered, 1
    crash.
  - Recovered and lost-reacquired didn't occur. The first because of the
    decorrelation floor (§4); the second because no flip that lost the target
    ever got it back (§5).
  - The class logic for all six classes is tested on constructed pairs.

## 4. The band: decorrelation floor

![Decorrelation floor](img/faults_floor.png)

- **Why the twin pairing decorrelates.** Lockstep pairing makes a faulted run
  identical to its twin up to k₀ (R5.2). But any flip that changes a CMD on
  the wire moves the camera by a few nanoradians. That changes which pixels
  cross an event threshold, which changes A's next cluster, and so on. The two
  runs then decorrelate for good, and each tracks the target as well as a
  clean run does.
- **How big the floor is.** The **floor runs** are the 1,052 single faults
  that changed their value by less than 2⁻²⁰ of itself and still weren't
  masked at 0.1°, with no extra loss.
  - d over their last 5 s, pooled: median **0.21°**, p90 0.42°, p99 0.65°,
    p99.9 0.82°, max 1.31°.
  - Per run, the largest d from 3 s after the flip on: median 0.72°, max
    1.55°.
  - They track as well as their twins: `rms_deg` 0.205° against 0.204°
    (Δrms mean +0.0009°, sd 0.004°).
- **At b = 0.1° every floor run is "degraded".** The spec chose b as about half
  of A's RMS error, for runs that come back to their twin; these don't.
- **The second band, b = 1.75°.** It is the smallest multiple of 0.25° at
  which every floor run is masked. So leaving it is more than the noise
  between two healthy runs, and a late noise excursion can't set the
  persistence. For scale, the target's radius is 1.5°. All 1,690 flips of
  relative size < 2⁻²⁰ (including the 638 masked ones) are masked at 1.75°.
- **Both bands are reported below.** The outcome against every band from 0.02°
  to 20° (detector off) shows how the classes move between them:

![Outcome against the band](img/faults_band.png)

Every number at 0.1° follows the spec's definitions (R5.4, h = 50). The
1.75° numbers use the same definitions with a different b. `campaign.csv`'s
`dev_records` reclassify any b ≥ 0.1° exactly.

## 5. Single faults (R6.1, R9.1)

- **Run counts:**
  - 6,720 faulted runs: A's five sites × 64 bits × 10 trials × detector off
    and on, plus `cmd_bitflip` × 32 bits × 10, detector off.
  - Plus 40 twins and 14 check runs.
  - Every fault landed (flag bit 0 in some decision).
- **Wall time:** 95.8 min with 6 jobs.
- **CPU time:** 8.53 h (user + sys of the invocation), 4.2 s of CPU per run.
- **Folder:** 1.9 GB, with 5,446 of the 6,720 faulted runs keeping their
  `periods.csv.xz`.
- No run failed to complete.

### 5.1 Outcome shares by site

Per cent of runs, detector off:

| Site | b | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| `meas` | 0.1° | 9.1 | 0 | 90.9 | 0 | 0 | 0 |
| | 1.75° | 79.5 | 19.8 | 0.6 | 0 | 0 | 0 |
| `kf_x` | 0.1° | 22.3 | 0 | 77.7 | 0 | 0 | 0 |
| | 1.75° | 98.0 | 2.0 | 0 | 0 | 0 | 0 |
| `kf_P` | 0.1° | 29.4 | 0 | 70.6 | 0 | 0 | 0 |
| | 1.75° | 100.0 | 0 | 0 | 0 | 0 | 0 |
| `pid_i` | 0.1° | 16.2 | 0 | 83.8 | 0 | 0 | 0 |
| | 1.75° | 100.0 | 0 | 0 | 0 | 0 | 0 |
| `cmd` | 0.1° | 22.3 | 0 | 76.1 | 0 | 1.4 | 0.2 |
| | 1.75° | 96.6 | 1.9 | 0 | 0 | 1.4 | 0.2 |
| `cmd_bitflip` | 0.1° | 0.6 | 0 | 99.4 | 0 | 0 | 0 |
| | 1.75° | 91.9 | 8.1 | 0 | 0 | 0 | 0 |

By bit class, detector off, at 1.75° (the 0.1° table is in the campaign's
`report.md`). Sign has 10 runs per site, exponent 110 (80 for `cmd_bitflip`),
mantissa 520 (230):

| Site | sign: masked / rec. | exponent: masked / rec. / degr. / lost / crash | mantissa: masked / rec. |
|---|---|---|---|
| `meas` | 0 / 100 | 1.8 / 94.5 / 3.6 / 0 / 0 | 97.5 / 2.5 |
| `kf_x` | 100 / 0 | 88.2 / 11.8 / 0 / 0 / 0 | 100 / 0 |
| `kf_P` | 100 / 0 | 100 / 0 / 0 / 0 / 0 | 100 / 0 |
| `pid_i` | 100 / 0 | 100 / 0 / 0 / 0 / 0 | 100 / 0 |
| `cmd` | 90 / 10 | 80.9 / 10.0 / 0 / 8.2 / 0.9 | 100 / 0 |
| `cmd_bitflip` | 80 / 20 | 70.0 / 30.0 / 0 / 0 / 0 | 100 / 0 |

With the detector on, at 1.75°:

| Site | masked | recovered | other classes |
|---|---|---|---|
| `meas` | 95.2 | 4.8 | 0 |
| `kf_x` | 98.8 | 1.2 | 0 |
| `kf_P` | 99.8 | 0.2 | 0 |
| `pid_i` | 100 | 0 | 0 |
| `cmd` | 98.9 | 1.1 | 0 |

**No losses and no crashes.** At 0.1° the detector-on shares are identical to
the detector-off ones, except `cmd`: its 1.6 % of losses and crashes become
degraded.

### 5.2 By bit position

At the spec's band, which bits reach the wire at all:

![Outcome by bit position, b = 0.1°](img/faults_bits_b0p1.png)

At the floor band, which flips move the camera:

![Outcome by bit position, b = 1.75°](img/faults_bits_b1p75.png)

- **Masked at 0.1°** are only the lowest mantissa bits, whose change never
  reaches the float32 command:
  - all 10 runs are masked up to bit 9 for `kf_x`, 10 for `cmd`, 14 for
    `kf_P`, about 6 for `pid_i`, and only bit 0 for `meas`;
  - no flip above bit 22 is masked at any site.
  - `meas` u and v are about 160 px, and a pixel error reaches the command
    directly through the PID.
  - On the wire, `cmd_bitflip`'s float32 has only 23 mantissa bits, so almost
    every flip changes the command (masked only at bits 0–3, and rarely).
- **Most dangerous bits**, detector off (median of max d over the 10 runs per
  bit):

  | Site | Bit | Class | Lost or crash | Median max d |
  |---|---|---|---|---|
  | `cmd` | 62 | exponent | 10/10 | 79° |
  | `meas` | 61 | exponent | 0/10 (4 degraded at 1.75°) | 12.7° |
  | `meas` | 52–60, 62 | exponent | 0/10 | 5.5–8.7° |
  | `cmd_bitflip` | 30 | exponent | 0/10 | 8.4° |
  | `meas` | 63 | sign | 0/10 | 6.4° |
  | `meas` | 51 | mantissa | 0/10 | 3.7° |
  | `cmd` | 54 | exponent | 0/10 | 3.5° |
  | `kf_x` | 62 | exponent | 0/10 | 2.4° |

- **Why bit 62 is special.** It is the exponent MSB, set in every value ≥ 2 and
  clear in every value < 2.
  - Values below 2 (angles in rad, the integrator, the covariance) become
    about 10³⁰⁰ when it flips. Values of 2 and above (u and v in px, t in s)
    become tiny.
  - The other exponent bits mostly scale a value by 2^±2ⁿ.
  - No single flip of any A site produced a non-finite value directly. That
    would need an exponent of 0x3FF or 0x7FE with the right bit.

### 5.3 Persistence

At 0.1° no run recovers (§4), so persistence is undefined there. At 1.75°,
counting the periods from k₀ until d stays within the band:

![Persistence](img/faults_persistence.png)

| Site | Detector | n | median | p90 | max (periods of 10 ms) |
|---|---|---|---|---|---|
| `meas` | off | 127 | 29 | 36 | 47 |
| `meas` | on | 31 | 24 | 29 | 31 |
| `kf_x` | off | 13 | 11 | 30 | 44 |
| `kf_x` | on | 8 | 10 | 16 | 26 |
| `kf_P` | on | 1 | 10 | 10 | 10 |
| `cmd` | off | 12 | 17 | 29 | 31 |
| `cmd` | on | 7 | 9 | 24 | 26 |
| `cmd_bitflip` | off | 26 | 31 | 33 | 34 |

- **Every recovery takes under 0.5 s.** There is no long tail.
- **`meas` recovers by re-initialising.** A flipped measurement throws the
  filter tens of degrees off; the gate then finds nothing, and the jump check
  (A R4.5) or acquisition re-initialises the track at the true target. All
  127 recovered `meas` runs re-initialised more often than their twin.

### 5.4 Commands reaching the simulator

Runs whose `cmd_invalid` or `cmd_clamped` count exceeds the twin's (the twins
have none):

| Site | Detector | non-finite | clamped | crash |
|---|---|---|---|---|
| `meas` | off | 0.6 % (4/640) | 0 | 0 |
| `cmd` | off | 1.6 % (10/640) | 0.8 % (5/640) | 0.2 % (1/640) |
| `cmd_bitflip` | off | 0 | 3.8 % (12/320) | 0 |
| `kf_x`, `kf_P`, `pid_i` | off | 0 | 0 | 0 |
| every A site | on | 0 | 0 | 0 |

- **The 10 `cmd` runs are bit 62.**
  - The flipped command (about 10³⁰⁷) goes out as ±inf (§2.2). The simulator
    holds the setpoint for that period (sim R8.9).
  - A's servo model has taken the float64 value, though. It overflows within
    a few periods, and A's later commands follow the broken model to the
    clamp, or away from the target.
  - 9 runs lose the target for good. In the tenth, a pose of inf reaches
    `math.cos`, which raises `ValueError`, and the run ends (a crash, §7).
- **The 4 `meas` runs are t, bit 61.**
  - t becomes about 10¹⁵⁵ s. The filter predicts over that dt, and the update
    turns it NaN.
  - The NaN command then poisons the servo model, and A sends NaN for the rest
    of the episode: 1,065–2,082 periods.
  - The simulator holds the last valid setpoint, and the camera freezes.
  - The sine and random targets stay inside a frozen camera's 30° half-FOV, so
    these count as "degraded" (d up to 27°), not lost.
- **`cmd_bitflip` never sends a non-finite value.** None of these commands' 32
  single-bit flips reaches an exponent of all ones. Its large values are
  clamped by the simulator, and A's own state stays clean, so it recovers.

### 5.5 Detector coverage and false alarms

- **Coverage = detected (detector on) / not masked (the same spec with the
  detector off).** Same site, bit, trial, k₀, scenario and seed, so the pairs
  match.

  | Site | b = 0.1° | b = 1.75° |
  |---|---|---|
  | `meas` | 27.1 % (158/582) | **96.9 %** (127/131) |
  | `kf_x` | 2.0 % (10/497) | 38.5 % (5/13) |
  | `kf_P` | 17.3 % (78/452) | – (none unmasked) |
  | `pid_i` | 4.7 % (25/536) | – (none unmasked) |
  | `cmd` | 3.0 % (15/497) | 68.2 % (15/22) |
  | all five | 11.2 % (286/2564) | **88.6 %** (147/166) |

- **At 0.1° coverage is low by construction.** Most unmasked faults there are
  small flips that only decorrelate the runs, and no invariant check can see
  them.
- **At 1.75° the detector catches what matters.**
  - It catches all 10 of the lethal `cmd` bit-62 flips (output check).
  - It misses 8 of the 13 `kf_x` flips that leave the band. Those flips leave
    the filter angle and rate inside their bounds, and the jump check
    re-acquires anyway.
- **Latency:** median 0 periods, max 1. A detection fires in the decision of
  the flip. The exception is a flipped measurement that passes R4.2 (still
  inside the sensor) but throws the filter off: the state check catches it in
  the next decision.
- **Detections on faults that were harmless:** 139 runs at 1.75° (31 `meas`,
  5 `kf_x`, 78 `kf_P`, 25 `pid_i`). Each costs a recovery and a
  re-acquisition, which leaves tracking unchanged (`kf_P`: Δrms median 0.0009°
  on, 0.0006° off).
- **False alarms:**
  - Clean runs: none in the 40 R4.4 runs, the 20 single-campaign twins or the
    30 rate twins with the detector on.
  - Faulted runs: 1 detection with no fault pending (before k₀, or after the
    first recovery) in 3,200 runs.
  - That one was `s_meas_b54_t7_d1`, random seed 0. u was flipped from 159 to
    10 px at k = 1048 (inside the sensor, so it passed R4.2). The filter
    absorbed the jump as a pan rate of 12.2 rad/s, and the state check
    recovered at 1049.
  - Five periods after re-acquiring, the fresh track's pan rate reached
    3.30 rad/s and the rate check fired again (k = 1054). The camera was
    still catching up from the faulted command.
  - It is a false alarm by R5.4's definition, but a consequence of the fault's
    transient, not of a clean run.

## 6. Fault rates (R6.2, R9.2)

- **Run counts:** 990 faulted runs (six sites × p ∈ {10⁻⁴, 10⁻³, 10⁻²} × sine,
  random, step × seeds 0–9, plus A's five sites with the detector on), 60
  twins and 14 check runs.
- **Time and storage:** 15.0 min wall, 1.35 h CPU, 296 MB.

![Fault rates](img/faults_rates.png)

Means over the 30 runs per row (Δ against each run's twin):

| Site | p | Detector | Δrms (°) | Δmax (°) | extra losses | unrecovered | success | applied / dropped | invalid / clamped periods | crashes |
|---|---|---|---|---|---|---|---|---|---|---|
| `meas` | 10⁻³ | off | 0.074 | 1.80 | 0 | 0 | 30/30 | 83 / 19 | 0 / 0 | 0 |
| `meas` | 10⁻² | off | **1.074** | 7.89 | 0 | 0 | 30/30 | 803 / 100 | 2238 / 0 | 0 |
| `meas` | 10⁻² | on | 0.153 | 2.95 | 0 | 0 | 30/30 | 811 / 92 | 0 / 0 | 0 |
| `kf_x` | 10⁻² | off | 0.040 | 1.11 | 0 | 0 | 30/30 | 843 / 0 | 0 / 0 | 0 |
| `kf_x` | 10⁻² | on | 0.028 | 0.84 | 0 | 0 | 30/30 | 843 / 0 | 0 / 0 | 0 |
| `kf_P` | 10⁻² | off | 0.003 | 0.05 | 0 | 0 | 30/30 | 807 / 0 | 0 / 0 | 0 |
| `pid_i` | 10⁻² | off | 0.010 | 0.32 | 0 | 0 | 30/30 | 921 / 0 | 0 / 0 | 0 |
| `cmd` | 10⁻³ | off | 0.024 | 0.10 | 0 | 0 | 30/30 | 102 / 0 | 0 / 1 | 0 |
| `cmd` | 10⁻² | off | **7.566** | 16.60 | **12** | **2** | **25/30** | 808 / 0 | 145 / 2990 | **1** |
| `cmd` | 10⁻² | on | 0.033 | 1.03 | 0 | 0 | 30/30 | 819 / 0 | 0 / 0 | 0 |
| `cmd_bitflip` | 10⁻² | off | 0.243 | 3.81 | 0 | 0 | 30/30 | 954 / 0 | 0 / 38 | 0 |

- **The table's scope.** The full table, every site at every rate, is in the
  campaign's `report.md`.
- **At 10⁻⁴ and 10⁻³ (0.3 and 3 flips per episode), no site loses the target
  or fails an episode**, with the detector off or on.
  - At 10⁻⁴, the mean Δrms per site is at most 0.013°.
  - At 10⁻³, it is at most 0.074° (`meas`; 0.11° on random).
  - One step run (seed 5) shifts by +0.66–0.68° in `kf_x`, `pid_i` and `cmd`
    alike. Two to four small flips change where the decorrelated camera sits
    at a jump; the shift says nothing about the fault's size.
- **At 10⁻² (30 flips per episode), only `cmd` fails a mission**, through the
  servo model as in §5.
  - `meas` costs 1.07° of RMS on average. That is 0.58° over the 27 runs
    without non-finite commands (max 1.49°), and 3.3–8.7° in the 3 runs where
    a t flip took the NaN path of §5.4.
- **With the detector on, every rate run succeeds.** It has no losses, crashes
  or invalid or clamped commands, and a mean Δrms ≤ 0.153°.
- **`n_dropped`** counts `meas` draws that fell in decisions without a
  measurement: 11 % of the draws at 10⁻² (100 of 903 with the detector off).

## 7. Properties of this implementation that shape the results

- **Signalling NaNs are quieted on the wire.**
  - A float32 value whose flip makes a signalling NaN doesn't survive the trip
    through a Python float and `struct.pack`: it arrives as a quiet NaN, with
    bit 22 set. For example, 1.2 with bit 30 flipped is `0x7f99999a` and
    arrives as `0x7fd9999a`.
  - Every other flip arrives bit for bit. A test checks every bit of seven
    values on both axes.
  - The simulator treats every NaN the same (sim R8.9), so this changes no
    result. No `cmd_bitflip` flip in the campaigns made a NaN.
- **Finite float64 beyond float32:** `struct` raises instead of rounding to
  inf. A's fault path converts it as IEEE does (§2.2).
- **`math.cos(±inf)` raises `ValueError`.** The one crash came from a servo
  model whose pose had overflowed to inf.
  - Over TCP, `jn-sim ctl` drops the connection and the run aborts.
  - Checked locally with `cmd:k=1059,elem=0,bit=62` on sine seed 1: both runs
    stop after the row of k = 1061, with identical rows.
  - A crash is an outcome of its own here, not one of R5.4's classes (§9,
    deviation 5).
- **A NaN filter angle is caught by geometry, not by a check.**
  `azel_to_pixel` tests `not zf > 0`, so a NaN prediction takes the
  behind-camera path (A R4.4), which runs acquisition and re-initialises the
  track in the same decision.
- **`min`/`max` with a NaN return one of their arguments.** So A's anti-windup
  clip `min(cap, max(-cap, i + e·T))` turns a NaN integrator into −cap. No
  single flip of the campaign produced a non-finite integrator (§5.2), so the
  data don't exercise this path; it follows from the code.

## 8. Hypotheses (`exploration.md` §5, R9.3)

**1. A corrupted Kalman state decays at the filter's gain: holds for small
errors. Large ones are replaced by re-acquisition, not decayed.**

- **Prediction.** At steady state, with a measurement every period, A's filter
  has K0 = 0.587 and K1 = 25.2 s⁻¹. The error dynamics (I − KH)F have
  |eigenvalues| 0.642, so an error falls 10× in 5.2 periods.
- **Data.** At 1.75°, 97 % of the angle flips and 99 % of the rate flips are
  masked.
- **Small errors decay.** Of the 13 that left the band, the 5 that recovered
  without re-initialising took 8–12 periods: about the filter's 5.2 periods,
  plus the 2-period command dead time and the servo's 64 ms ramp lag.
- **Large errors are replaced.** The other 8 (9–44 periods) were exponent and
  sign flips that put the prediction far off. The jump check or acquisition
  then replaced the state. Of the 41 `kf_x` runs that re-initialised more
  often than their twin, 36 also had more R4.5 jumps.

**2. A corrupted covariance can be worse: not for A. `kf_P` is the most
benign site.**

- **Data.** All 640 `kf_P` flips are masked at 1.75°. The largest d over all of
  them is 1.24° (against 14.1° for `kf_x`), with no losses.
- **Why.** A bad covariance changes the gain for one update. The next
  predict/update pair rebuilds it from q and R within a few periods: a huge
  p00 gives K ≈ 1 for one update, and a negative p00 gives a gain from the
  wrong side once.
- **The detector's covariance checks fire on harmless faults.** They catch 78
  flips, all of which were masked anyway, and each costs a recovery.

**3. A corrupted integrator acts like a step disturbance, bounded by the
anti-windup clip at the next measured period: holds.**

- **Data.** 25 flips pushed |ki · ∫| beyond `i_max_deg` (2°). Their largest d
  was 1.48° median and 1.74° max, below 2°, with no losses.
- **Code.** The clip `min(cap, max(-cap, i + e·T))` bounds the integrator at
  the next measured period, and the integral term then works the step off.
- **Detector off and on are alike here.** All `pid_i` flips are masked at
  1.75° with or without the detector. With it on, the detector fires in
  exactly the 25 runs whose integrator went beyond the bound.

**4. After MAVFI [L35], is state and control more vulnerable than perception?
Control yes, through the servo model; state no.**

- **Perception moves the camera most.** `meas` (the cluster measurement) has
  the most flips leaving 1.75° (20.5 %) and the largest deviations (27°). But
  A re-acquires in under 0.5 s, and it never loses the target.
- **State absorbs its faults.** The filter state, covariance and integrator
  (`kf_x`, `kf_P`, `pid_i`) leave the band in 0–2 % of flips, with no losses.
- **Control is the only lethal site.** A's own command (`cmd`) causes every
  loss and crash (1.6 % of flips, all bit 62). It does so through state the
  study didn't flip (A's servo model).
- **The wire command is benign.** The same bit in the float32 sent command
  (`cmd_bitflip`) never loses the target: the simulator clamps it, and A's
  state stays clean.

**Not in §5's list: the servo model is where damage persists.** Every
unrecovered outcome in both campaigns (the 9 losses, the crash, the 4 frozen
NaN `meas` runs, the rate-campaign losses) is a servo model fed a non-finite
or huge value. The model isn't a fault site (R3.3) and recovery doesn't reset
it (R4.1). The detector's output check stops it from being poisoned. T10's
"servo model's state" site is the place to look next.

## 9. Deviations from the spec

1. **`det_v_max` 2 → 3 rad/s** (R4.4, §3). The spec's Defaults table has been
   updated.
2. **The band (R5.4, Defaults).**
   - The spec's 0.1° classifies nearly every unmasked flip as degraded,
     because faulted runs decorrelate from their twins (§4).
   - The campaigns ran with the defaults. Both 0.1° and the floor band of
     1.75° are reported, and any band can be reclassified from `dev_records`.
   - Choosing the band for the README is the planner's call.
3. **The detector's filter checks apply only with a track** (R4.1). At an
   episode's start `kf_P` is zero, so p00 > 0 would fail in every clean
   ACQUIRE decision. In ACQUIRE the filter and PID aren't read before the next
   acquisition rewrites them. `cmd` is checked always.
4. **The null fault differs from the twin in flag bit 0** (R5.2). It sets flag
   bit 0 in its decision, as R2.3 requires. The check compares every other
   non-timing column and requires that one flag.
5. **"crash" is an outcome class** (R5.4 has none). A controller exception ends
   the run; over TCP the connection drops. One run.
6. **A converts a float64 command beyond float32's range to ±inf** (§2.2).
   Without that, `Cmd.encode` raises and the run aborts; the protocol is
   unchanged.
7. **Signalling NaNs arrive quieted** (§7). A property of the wire, not a
   change.
8. **Storage:** kept `periods.csv` files are xz-compressed (about 340 kB
   against 420 kB for gzip), to keep the single-fault folder at 1.9 GB, under
   R6.4's 2 GB.
9. **`meas` holds 3 elements (u, v, t)**, where A's old diagnostic copy had 4
   (u, v, n, t). The count n is consumed in the tracker (R3.1).
10. **Two commits for T5.** The report and sample tooling went in before the
    campaigns, so they ran on a clean tree with an exact SHA; this file and
    the plots went in after.

## 10. Re-acquisition gap (A §6, T9)

- **No single fault got stuck in R4.5's gap.**
  - A full-length COAST (`coast_max`, 30 periods) after k₀, where the twin had
    none, occurred only in 6 of the `cmd` bit-62 runs. There the servo model
    was already poisoned, and no acquisition rule could help.
  - Track time-outs beyond the twin's occurred only in those `cmd` runs, plus
    5 detector-on recoveries from COAST.
- **Big filter errors were re-acquired by the jump check or acquisition**,
  within 44 periods (§8).
- **T9's condition (faults stuck in the gap) isn't met by this data.**

## 11. The R7 Jetson sample

`runs/faults_20261123T082438Z_single/jetson_sample.txt`, published as
`traces/faults_a_20261217/campaign_single/jetson_sample.txt`: 57 runs. They cover every site, every bit class and both detector settings
(33), every outcome class that occurred (2 more), 6 rate runs, and their 16
twins.

- **Mac reference runs:** the same specs rerun on the Mac with every
  `periods.csv` kept, in `jetson_sample_mac/` next to the list. All 57
  reproduced their campaign result in every field.
- **Local TCP check:** three of them, run over TCP on localhost with
  `jn-sim ctl --fault … --once` as the board will run them, are identical in
  every non-timing column: `kf_x` with the detector on, the `cmd` crash, and
  `cmd_bitflip` at 10⁻².
- **On the board** (R7.1):

  ```sh
  # Jetson
  jn-sim ctl --controller classical [--param detect=1] [--fault SPEC] --once --listen <board>:5555
  # Mac
  jn-sim run --scenario SCENARIO --seed SEED --mode lockstep --controller tcp://<board>:5555 --out runs/jetson_sample_<date>
  .venv/bin/python scripts/fault_campaign.py compare runs/jetson_sample_<date> runs/faults_20261123T082438Z_single/jetson_sample_mac
  ```

| run_id | scenario | seed | detect | fault | outcome at 0.1° |
|---|---|---|---|---|---|
| s_meas_b63_t0_d0 | sine | 6 | 0 | `meas:k=1374,elem=0,bit=63` | degraded |
| s_meas_b52_t0_d0 | sine | 6 | 0 | `meas:k=767,elem=2,bit=52` | degraded |
| s_meas_b01_t3_d0 | random | 6 | 0 | `meas:k=922,elem=0,bit=1` | degraded |
| s_kf_x_b63_t0_d0 | sine | 6 | 0 | `kf_x:k=1548,elem=3,bit=63` | degraded |
| s_kf_x_b52_t0_d0 | sine | 6 | 0 | `kf_x:k=1599,elem=0,bit=52` | degraded |
| s_kf_x_b06_t2_d0 | sine | 4 | 0 | `kf_x:k=557,elem=3,bit=6` | degraded |
| s_kf_P_b63_t0_d0 | sine | 6 | 0 | `kf_P:k=1592,elem=3,bit=63` | degraded |
| s_kf_P_b52_t0_d0 | sine | 6 | 0 | `kf_P:k=1903,elem=2,bit=52` | degraded |
| s_kf_P_b11_t8_d0 | sine | 4 | 0 | `kf_P:k=322,elem=5,bit=11` | degraded |
| s_pid_i_b63_t0_d0 | sine | 6 | 0 | `pid_i:k=772,elem=1,bit=63` | degraded |
| s_pid_i_b52_t0_d0 | sine | 6 | 0 | `pid_i:k=1913,elem=0,bit=52` | degraded |
| s_pid_i_b04_t6_d0 | sine | 5 | 0 | `pid_i:k=393,elem=1,bit=4` | degraded |
| s_cmd_b63_t0_d0 | sine | 6 | 0 | `cmd:k=1425,elem=1,bit=63` | degraded |
| s_cmd_b62_t0_d0 | sine | 1 | 0 | `cmd:k=1059,elem=0,bit=62` | crash |
| s_cmd_b11_t6_d0 | sine | 3 | 0 | `cmd:k=735,elem=0,bit=11` | degraded |
| s_cmd_bitflip_b31_t0_d0 | sine | 0 | 0 | `cmd_bitflip:k=737,elem=1,bit=31` | degraded |
| s_cmd_bitflip_b23_t0_d0 | sine | 6 | 0 | `cmd_bitflip:k=1564,elem=1,bit=23` | degraded |
| s_cmd_bitflip_b00_t0_d0 | sine | 0 | 0 | `cmd_bitflip:k=1450,elem=0,bit=0` | degraded |
| s_meas_b63_t0_d1 | sine | 6 | 1 | `meas:k=1374,elem=0,bit=63` | degraded |
| s_meas_b52_t0_d1 | sine | 6 | 1 | `meas:k=767,elem=2,bit=52` | degraded |
| s_meas_b01_t3_d1 | random | 6 | 1 | `meas:k=922,elem=0,bit=1` | degraded |
| s_kf_x_b63_t0_d1 | sine | 6 | 1 | `kf_x:k=1548,elem=3,bit=63` | degraded |
| s_kf_x_b52_t0_d1 | sine | 6 | 1 | `kf_x:k=1599,elem=0,bit=52` | degraded |
| s_kf_x_b06_t2_d1 | sine | 4 | 1 | `kf_x:k=557,elem=3,bit=6` | degraded |
| s_kf_P_b63_t0_d1 | sine | 6 | 1 | `kf_P:k=1592,elem=3,bit=63` | degraded |
| s_kf_P_b52_t0_d1 | sine | 6 | 1 | `kf_P:k=1903,elem=2,bit=52` | degraded |
| s_kf_P_b11_t8_d1 | sine | 4 | 1 | `kf_P:k=322,elem=5,bit=11` | degraded |
| s_pid_i_b63_t0_d1 | sine | 6 | 1 | `pid_i:k=772,elem=1,bit=63` | degraded |
| s_pid_i_b52_t0_d1 | sine | 6 | 1 | `pid_i:k=1913,elem=0,bit=52` | degraded |
| s_pid_i_b04_t6_d1 | sine | 5 | 1 | `pid_i:k=393,elem=1,bit=4` | degraded |
| s_cmd_b63_t0_d1 | sine | 6 | 1 | `cmd:k=1425,elem=1,bit=63` | degraded |
| s_cmd_b52_t0_d1 | sine | 6 | 1 | `cmd:k=1289,elem=0,bit=52` | degraded |
| s_cmd_b11_t6_d1 | sine | 3 | 1 | `cmd:k=735,elem=0,bit=11` | degraded |
| s_cmd_b00_t0_d0 | sine | 0 | 0 | `cmd:k=662,elem=0,bit=0` | masked |
| s_cmd_b62_t1_d0 | random | 1 | 0 | `cmd:k=1214,elem=0,bit=62` | lost, not recovered |
| r_kf_x_p1e-02_sine_s0_d0 | sine | 0 | 0 | `kf_x:p=0.01` | rate |
| r_pid_i_p1e-03_random_s1_d0 | random | 1 | 0 | `pid_i:p=0.001` | rate |
| r_cmd_bitflip_p1e-02_step_s2_d0 | step | 2 | 0 | `cmd_bitflip:p=0.01` | rate |
| r_meas_p1e-03_sine_s3_d1 | sine | 3 | 1 | `meas:p=0.001` | rate |
| r_kf_P_p1e-02_step_s4_d1 | step | 4 | 1 | `kf_P:p=0.01` | rate |
| r_cmd_p1e-03_random_s5_d1 | random | 5 | 1 | `cmd:p=0.001` | rate |
| twins (16) | sine 0, 1, 3–6; random 1, 5, 6; step 2, 4 | | 0 and 1 | – | – |

The twins are `t_random_s1_d0`, `t_random_s5_d1`, `t_random_s6_d0`,
`t_random_s6_d1`, `t_sine_s0_d0`, `t_sine_s1_d0`, `t_sine_s3_d0`,
`t_sine_s3_d1`, `t_sine_s4_d0`, `t_sine_s4_d1`, `t_sine_s5_d0`,
`t_sine_s5_d1`, `t_sine_s6_d0`, `t_sine_s6_d1`, `t_step_s2_d0` and
`t_step_s4_d1`. The scenarios are the `-v1` ones.

## 12. On the Jetson (T6: R7, R8)

One board session, 17 Dec 2026, 10:48–11:31 UTC. Data, scripts and
`commands.log` (every command, including each `sudo`):
`traces/faults_a_20261217/`. In this section, `raw/…` and the scripts
`r7_weak.py`, `r8_analyze.py` and `mathcheck.py` are in that folder.
`scripts/jetson_sample.py` and `scripts/fault_campaign.py` are in the
repository's `scripts/`, with copies in the trace folder.

### 12.1 Code, versions and board

| | Mac (simulator; R7 reference) | Jetson (controller) |
|---|---|---|
| Code | `09dfd04`, `git_dirty` false | `09dfd04`, `git_dirty` false (in all 57 + 6 `meta.json`) |
| Python, numpy | 3.12.15, 2.5.4 | 3.12.3, 2.5.4 |
| OS, C library | macOS 27.3, arm64, Apple libm | L4T R39.2.1, kernel 6.8.12-tegra, aarch64, glibc 2.39 |

- **Code since `d28ff3f`.** `src/` is the same tree in both
  (`git rev-parse d28ff3f:src HEAD:src`, both `0fec8ae`).
  - `923409c` changed `scripts/fault_campaign.py`: the second band's rule,
    plot colours, and `compare` skipping folders of interrupted attempts. It
    added this file and the plots.
  - `619a019`, `0d3ee31` and `09dfd04` added the board driver,
    `scripts/jetson_sample.py`.
  - None of these touch a campaign run (`execute`) or `campaign.csv`, so the
    Mac results of §3–§11 stand.
  - The Mac reference runs (§11) were rerun on 23 Nov with `d28ff3f` plus
    uncommitted report changes (`git_dirty` true in their `meta.json`). Every
    one reproduced its campaign row.
- **The board's checkout.** The board's own checkout predates the public
  repository and shares no history with it, so it couldn't be fast-forwarded.
  `feat/faults` went over as a git bundle into a fresh clone. The old
  checkout is untouched.
- **Board state** (`docs/setup.md` §4, §5, §7).
  - Timers stopped and the clock stepped from the Mac: the board was
    3.5 days behind after a power-off. Radio off, `multi-user.target`.
  - **The power mode wasn't applied at first.** nvpmodel had failed at boot
    with "Reboot required … bad input". CPU max was 1728 MHz, the GPU
    governor `performance` at 1020 MHz, and the TPC/FBP masks 0/0: the case
    of setup.md §5.
  - R7 ran in that state, since it needs no quiet board (R7.4).
  - Before R8, a warm reboot (setup.md §5's fix, approved by the user)
    applied 25 W mode: `Result=success`, 1344 MHz on both clusters,
    `nvhost_podgov` at 918 MHz, masks 240/2. Timers and clock were redone,
    and tj was 48–49 °C.
- **Link.** The Mac refused TCP connections from the venv's Python to the
  board with `EHOSTUNREACH`, while `ssh` and `nc` reached it. That is macOS's
  Local Network permission (SETUP_NOTES §4.2, mapped in `docs/setup.md` §8).
  No permission prompt appeared when the venv's Python tried to connect.
  - Both parts therefore ran through an ssh tunnel over the same USB link:
    the simulator on `127.0.0.1:5556`, the controller still bound to
    `192.168.55.1:5555` only.
  - In lockstep the path doesn't matter. In realtime it adds about 1 ms of
    link time (§12.4); `ctl_us` is timed on the board.

### 12.2 R7, the sample: not bit-identical

`scripts/jetson_sample.py sample` ran the 57 runs of §11 one at a time, each
with its own `jn-sim ctl … --fault SPEC --once` on the board.
`fault_campaign.py compare` against the Mac reference runs:
**30 identical, 27 different, 0 unmatched. R7.2 fails.**

- **The first differing run** in list order is `s_meas_b63_t0_d0` (sine,
  seed 6), at period 1989, column `cmd_pan`: −4.056416582898237·10⁻⁵ on the
  board against −4.056416219100356·10⁻⁵ on the Mac, one float32 ulp.
- **The earliest difference** is in the clean twins `t_random_s6_d0` and
  `_d1`, at period 461, column `cmd_tilt`: 2.308990509902742·10⁻⁸ against
  2.3089915757168455·10⁻⁸.
- **Clean A is affected too.** Three twin pairs differ: random seed 6 from
  k = 461, sine seed 3 from k = 2992, sine seed 5 from k = 1991.
  - So the difference isn't a property of the faults. It is A's own
    arithmetic on two platforms.
  - Two faulted runs (`s_meas_b01_t3_d*`, random seed 6) differ before their
    k₀ for that reason.
- **Every difference starts in a command.** The first differing column is
  always `cmd_pan` or `cmd_tilt`, and after that the two runs decorrelate as
  in §4.
- **The crash run** `s_cmd_b62_t0_d0` crashes on the board as on the Mac.
  - The controller raises `ValueError` in `math.cos`, and `jn-sim ctl`
    drops the connection.
  - The simulator stops with "connection lost" after the row of k = 1061, as
    in the local check of §7.
  - That last row differs, though: tilt −0.0895 against −0.1502 rad. By then
    the servo model holds values near 10³⁰⁷, where the two libraries'
    trigonometry differs by more than an ulp.
- **Cause: the C maths library** (`mathcheck.py`,
  `raw/mathcheck_compare.txt`).
  - On identical inputs, `math.sin`, `math.cos`, `math.atan` and
    `math.atan2`, and numpy's float64 versions, differ by 1 ulp on 1–6 % of
    inputs (`tan`: up to 3 ulp on 38 %). `np.hypot` and `np.arccos` differ
    by 1 ulp too.
  - `sqrt`, `math.hypot`, `radians`, `degrees` and `np.sum` are identical.
  - A calls these functions in its pose model and pixel projection. A
    last-bit difference there usually rounds away in the float32 command,
    which is why 30 runs stay identical. Now and then it doesn't, and the
    loop carries it on.
  - The spec's §6 risk named numpy's SIMD paths, but the source here is the
    platform's libm. The spec's premise "same Python and numpy, so
    identical" doesn't hold across macOS and Linux.
- **An aside.** numpy's `Generator.uniform(lo, hi)` also gave different
  values on the two machines, unless hi − lo is a power of two. The cause
  isn't checked: fused multiply-add in one of the builds is a guess. A
  doesn't use it, but it spoiled the first libm check, which was rerun on
  exact inputs.

### 12.3 R7 under the weaker criterion

R7.3 stopped the session after the sample, and the user decided to accept a
weaker R7 instead of running the campaigns on the board (spec R7.5). Each run
is classified on its own machine against that machine's twin, with the
campaign's own code (`r7_weak.py`, `raw/r7_weak.txt`). The criterion
was written down after the summary comparison (`raw/r7_summary_diff.txt`) and
before the outcome classes were computed.

| Check | Runs | Result |
|---|---|---|
| W1: completes or crashes as on the Mac, same number of periods | 57 | **57 pass** |
| W2: single faults: same k₀, same detection (fired, latency, false alarms) | 35 | **35 pass** |
| W2: same outcome class at b = 1.75° | 35 | **35 pass** |
| W2: same outcome class at b = 0.1° | 35 | **31 pass, 4 fail** |
| W3: rate runs and twins: same success, unrecovered losses, crash, invalid and clamped commands; \|Δrms\| ≤ 0.01° | 22 | **22 pass**, largest \|Δrms\| 0.0012° |

- **The 4 failures are one effect.** They are `s_kf_P_b11_t8_d*` and
  `s_kf_x_b06_t2_d*`, sine seed 4: low mantissa flips of relative size
  about 10⁻¹³.
  - On the Mac, their internal difference reached a command at k = 2708 and
    the run decorrelated from its twin. That gives "degraded" at 0.1°, with
    a largest d of 0.49°, inside the floor of §4.
  - On the board it never reached the wire, so the run stays identical to
    its twin and is "masked".
  - At 0.1° such flips sit on the masked/degraded boundary, and the
    platform's rounding decides which side they land on. That is the
    decorrelation floor of §4.
- **Mission metrics agree.** \|Δrms\| ≤ 0.002° in every run but one. The
  exception is `s_cmd_b62_t1_d0`, where A's servo model is already poisoned:
  "lost, not recovered" on both machines, but 2 losses and 9.02° RMS on the
  board against 9 losses and 10.21° on the Mac. The tail of a poisoned run
  isn't reproducible across libraries.
- **What this supports.** The Mac campaigns stand for the Jetson at the
  floor band of 1.75°, for the sample: outcome classes, detection and
  mission metrics.
- **What it doesn't.** Bit-for-bit identity, and classes at 0.1° on the
  masked/degraded boundary. The 0.1° shares of §5.1 carry a platform
  dependence of that size. This sample shows it in 4 of 35 single-fault
  runs; the campaign-wide size isn't measured.

### 12.4 R8, the detector's time on the board

Six 60 s realtime `track-sine-v1` runs, detector off and on interleaved
(0, 1, 0, 1, 0, 1), 11:16–11:23 UTC, after the reboot. The setup follows
`docs/ctl_a.md` §8: `jn-sim ctl --controller classical --param detect=D --once`
pinned with `taskset -c 2`, a fresh process per run, no logger during the
runs (a read-only snapshot before each), the simulator on the Mac.

| Run | detect | `ctl_us` p50 / p99 / max | misses | `rms_deg` / `max_deg` | in-FOV | detector flags |
|---|---|---|---|---|---|---|
| T1 | 0 | 470.9 / 545.7 / 1498 µs | 4 | 0.179 / 0.522 | 1.0 | – |
| T2 | 1 | 490.8 / 567.5 / 914 µs | 6 | 0.176 / 0.517 | 1.0 | 0 |
| T3 | 0 | 463.5 / 534.7 / 2257 µs | 3 | 0.182 / 0.588 | 1.0 | – |
| T4 | 1 | 490.2 / 565.8 / 924 µs | 5 | 0.180 / 0.610 | 1.0 | 0 |
| T5 | 0 | 466.5 / 547.6 / 773 µs | 4 | 0.181 / 0.568 | 1.0 | – |
| T6 | 1 | 490.0 / 564.6 / 926 µs | 2 | 0.181 / 0.506 | 1.0 | 0 |
| **pooled, off** | 0 | **466.8 / 542.3 / 2257 µs** (n 17,989) | 11 | | | |
| **pooled, on** | 1 | **490.4 / 566.4 / 926 µs** (n 17,987) | 13 | | | |

- **Δp50 = +23.5 µs (+5.0 %).** Per interleaved pair: +19.9, +26.7 and
  +23.5 µs. No overlap: every detector-on run is slower than every off run.
- **Comparison with T5.** A's own `ctl_us` with the detector off matches A's
  T5 timing (465–476 µs p50, `docs/ctl_a.md` §8). No step reached 3 ms, and
  no detection fired on the clean runs (R4.4 on the board).
- **E_det ≈ Δp50 × 440 mW = +10.3 µJ per decision, an estimate, not a
  measurement.** Per pair: 8.7–11.7 µJ.
  - It assumes that A's compute power above `hold` (440 mW, `docs/ctl_a.md`
    §9) applies to the detector's instructions too.
  - That figure is itself derived: A's 207 µJ over its extra 0.47 ms.
  - Measuring E_det is T8. At a round-to-round sd of 19 µJ, ±5 µJ needs
    about 55 rounds.
- **Misses: 24 in 36,000 periods (0.07 %),** against 0–1 per run in T5.
  - In every miss the CMD came late on the simulator's side: send lateness
    up to 6–22 ms in each run, the Mac's stalls.
  - The tunnel added about 1 ms of link time: link p50 1.35–1.67 ms, p99
    2.2–2.4 ms, against a T5 p99 of 1.4–1.7 ms.
  - Misses don't enter `ctl_us`, which excludes missed periods as in T5.
- **Tracking under the detector:** unchanged, `rms_deg` 0.176–0.182°.

## 13. Limits

- **Emulated faults.** Single bit flips in five named arrays of a Python
  controller, nothing else. The servo model, `kf_t`, the PID's output and
  error, the tracker and the state machine aren't sites (R3.3). The servo
  model has turned out to matter (§8).
- **The stage-1 scene is easy.** One bright disc on a uniform background
  flatters re-acquisition, which is how most large faults recover.
- **Two scenarios for single faults** (sine, random), three for rates. Ten
  trials per site and bit: rare outcomes per bit are counted out of 10.
- **The Mac's load.** Its load average was 16–35 during the campaigns
  (background software). Lockstep results don't depend on load; wall and CPU
  times do.
- **Checked on the Jetson on a sample only, and not bit for bit** (§12).
  - 57 runs were rerun with the controller on the board; 30 are identical.
  - The rest diverge through last-bit differences between glibc and the
    Mac's libm, and agree under the weaker criterion of spec R7.5 at 1.75°.
  - At 0.1°, the classes of near-masked flips depend on the platform (4 of
    35 single-fault runs in the sample).
  - The full campaigns weren't run on the board.
- **The detector's energy is an estimate** from its time on the board and
  A's compute power (§12.4), not a measurement (T8).
