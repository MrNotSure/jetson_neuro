# Spec — fault injection: harness, and controller A under faults

*Written 20 Nov 2026. Step 3 of `exploration.md` §7, moved ahead of the clock
points. Requirements here are numbered R1…, tasks T1…; requirements of the
simulator spec are cited as "sim R11.3", those of controller A's spec as
"A R1.5".*

## 1. Purpose and scope

The project's goal includes: "Under software-injected compute faults, each
[controller] is also characterised for how its tracking degrades and what
detecting the faults costs in energy" (`exploration.md` §1). This spec builds
the fault-injection harness once, for every controller family, and applies it
to controller A.

**In scope:**

- a generic harness: single bit flips in named controller values, seeded and
  reproducible, reported through the CMD flags (sim R8.11) and the controller
  metadata (sim R8.10). It includes the command-output wrapper of sim R11.3
  (sim T22);
- A's fault sites (A R1.5) wired to it;
- one cheap detector with recovery for A, off by default;
- two fault campaigns on the Mac, in lockstep, each faulted run paired with its
  clean twin;
- a sample of the same runs repeated with the controller on the Jetson, to
  show the results are the Jetson's;
- the detector's time per decision on the Jetson;
- the writeup.

**Out of scope:**

- the detector's energy E_det, which needs the board-level meter and about 55
  rounds (optional T8);
- clock points (moved after controller B, `exploration.md` §7);
- faults in B–D: their specs add their sites to this harness;
- hardware faults (voltage, radiation, timing). These are software bit flips
  in the controller's memory, nothing else.

**Core and optional.** T1–T7 are core. T8–T10 are optional, each with its
condition.

**Why lockstep on the Mac.** A fault here is the controller's own code flipping
a bit, so the outcome depends on the code and its inputs, not on the CPU. In
lockstep, a faulted run and a clean run with the same seed are identical up
to the first fault, because the simulator's random streams never depend on
the commands (sim R2.5). So the difference afterwards is caused by the fault.
The Mac and the Jetson run the same Python 3.12 and numpy 2.5.4 on arm64, so
identical results are expected; R7 checks it on a sample instead of assuming
it.

## 2. Decisions

| Topic | Decision | Reason |
|---|---|---|
| Fault model | single bit flips in a value the controller holds in memory. A state value stays wrong until the controller overwrites it | the plan in `exploration.md` §5; the simplest model that separates per-decision values from carried state |
| Representation | the value's real representation: float64 inside A, float32 on the wire (sim R8.2) | flips what actually runs. Results are reported by bit class (sign, exponent, mantissa), so they compare across widths when B–D use float32 or FP16 |
| Where the runs go | campaigns in-process on the Mac; a sample on the Jetson (R7) | thousands of runs in about 2 h on the Mac, against an estimated 15 s per run over the USB link; the sample shows they're identical |
| Two campaigns | single faults (one flip per episode, every bit position) and fault rates (Bernoulli per decision) | single faults show which state and which bits are dangerous; rates give the mission metrics |
| A's default behaviour | unchanged: with no fault and the detector off, A is bit-identical to the code that was measured (`src/` tree `8a190b7`) | A's tracking, timing and energy results stay valid |
| A's re-acquisition gap (A §6, R4.5) | kept, so the study measures A as measured. The fix is an optional variant (T9) | changing A first would invalidate its energy result, and the gap's effect on recovery is itself a finding |
| Detector | invariant checks on A's state, measurement and command; recovery re-initialises the filter and PID and holds the last good command | cheap and explainable, after MAVFI [L35]. A Gaussian anomaly score stays a later option |
| Detector's own memory | not a fault site | stated limit; otherwise the study never ends |
| Clock points | after B, together with B's first board sessions | they need board time and clock locking; faults don't |

## 3. Requirements

### R1 Fault model

- **R1.1** A fault flips exactly one bit of one element of one site. Sites are
  named arrays of the controller's values. A flip is applied in place in the
  value's own representation: float64 sites through a `uint64` view, float32
  sites through a `uint32` view.
- **R1.2** Bit numbering is the IEEE 754 bit index, 0 = least significant
  mantissa bit. Bit classes:

  | Width | Sign | Exponent | Mantissa |
  |---|---|---|---|
  | float64 | 63 | 52–62 | 0–51 |
  | float32 | 31 | 23–30 | 0–22 |

- **R1.3** Two kinds of site:
  - **state**: a value carried between decisions. The flip lands at the start
    of decision k, before anything in that decision reads it, as if the memory
    had been hit between decisions;
  - **per-decision**: a value produced and used within one decision. The flip
    lands between production and first use. If decision k doesn't produce the
    value (for example, no measurement), a single fault (R2.3) lands in the
    next decision that does.
- **R1.4** The flipped value must be the copy the controller actually uses. A
  diagnostic copy that nothing reads isn't a site.

### R2 Harness — `src/jn_sim/faults.py`

- **R2.1** A fault spec is a string `SITE:KEY=VALUE[,KEY=VALUE…]`:
  - single fault: `kf_x:k=1234,elem=2,bit=62`, so one flip at decision 1234,
    element 2 (flat index), bit 62;
  - fault rate: `pid_i:p=0.001`, so each decision flips with probability p, at
    a uniformly drawn element and bit.

  Unknown sites, keys, out-of-range elements or bits, and p outside [0, 1] are
  rejected at startup with a clear error.
- **R2.2** Randomness. Rate mode draws from a generator seeded from HELLO's
  `ctl_seed` (sim R8.12) and the site name, and makes the same three draws
  (flip or not, element, bit) every decision. So whether and where decision k
  flips depends only on the seed, the episode, the site and k (sim R11.3).
  Single mode uses no randomness.
- **R2.3** Each decision in which a flip was applied sets CMD flag bit 0
  (sim R8.11). In rate mode, a draw that falls on a per-decision site that
  isn't produced in that decision is dropped and counted.
- **R2.4** The fault spec goes into the controller metadata's `fault` field
  (sim R8.10) as a dict, and so into `meta.json`.
- **R2.5** `cmd_bitflip`: a wrapper around any controller that flips one bit of
  the float32 pan or tilt it returns, as sent on the wire (sim R11.3, T22).
  Its elements are 0 = pan and 1 = tilt, bits 0–31. It doesn't change the
  controller's state, which still holds the unflipped command.
- **R2.6** Interfaces:
  - `testctl.make_controller(name, params, fault=None)`, with `fault` a parsed
    spec. A controller declares its sites; `hold` and `centroid` have none, so
    they accept only `cmd_bitflip`;
  - `jn-sim ctl --fault SPEC` (sim T22), recorded in the metadata;
  - the campaign script passes the spec in-process, as `eval_controllers.py`
    passes parameters.
- **R2.7** Standard library and numpy only. `jn_sim.faults` joins the
  import-boundary allowlist (sim T15), and the boundary test also passes with
  `--fault`.
- **R2.8** With `fault=None`, the harness adds nothing to a decision beyond one
  `is None` check per site.

### R3 Controller A's sites

| Site | Kind | Elements | What A uses it for |
|---|---|---|---|
| `meas` | per-decision | u, v (px), t (s) of this decision's cluster | the filter update, the PID's image error, the pose lookup at t |
| `kf_x` | state | per axis: angle (rad), rate (rad/s) | prediction, gate seed, feedforward |
| `kf_P` | state | per axis: p00, p01, p11 | the next filter update |
| `pid_i` | state | per axis: ∫e dt | the PID's integral term |
| `cmd` | per-decision and state | pan, tilt (rad) | the setpoint A stores as its last command, feeds its servo model, and returns; in ACQUIRE it's the held setpoint |
| `cmd_bitflip` | wire (R2.5) | pan, tilt (float32) | the setpoint as sent; A's state keeps the unflipped value |

- **R3.1** `meas`: today A writes `self.meas` as a copy and uses the cluster
  object. The injection point moves so that the filter, the PID and the pose
  lookup read the injected values (R1.4). The event count n is consumed inside
  the tracker before the injection point, so it isn't an element.
- **R3.2** `cmd`: the flip lands after A computes the command of decision k,
  before A stores it, feeds the model and returns it. In ACQUIRE, A holds its
  stored command, so a flip there persists until A computes a new command.
- **R3.3** Not sites, so stated as limits: the servo model's state, the
  tracker's grid, the PID's last output and error, the filter time `kf_t`, the
  state machine.
- **R3.4** **No behaviour change by default.** With `fault=None` and the
  detector off, `periods.csv` of every lockstep run of the four v1 scenarios,
  seeds 0–9, is identical in every non-timing column to the same runs with the
  code at `0e32a33` (`src/` tree `8a190b7`, the code that was measured).

### R4 Detector and recovery (A, parameter `detect`, default 0)

- **R4.1** At the start of each decision, after any state fault (R1.3), check:
  - every element of `kf_x`, `kf_P`, `pid_i` and `cmd` is finite;
  - `|kf_x angle|` within the camera's reach: pan ≤ `pan_lim_deg` + 30°,
    tilt ≤ `tilt_lim_deg` + 24° (the half-FOVs); `|kf_x rate|` ≤ `det_v_max`;
  - `kf_P`: p00 > 0, p11 > 0, p00·p11 − p01² ≥ −10⁻⁹·p00·p11 (rounding
    margin), p00 ≤ `det_p_max`, p11 ≤ `det_pv_max`;
  - `|ki · pid_i|` ≤ `i_max_deg` (plus a 10⁻⁹ relative margin);
  - `|cmd|` within the clamp bounds (A R6.3).

  Any failed check fires the detector: flag bit 1 (sim R8.11). Recovery: the
  filter and PID are re-initialised as at the start of an episode, the state
  goes to ACQUIRE, and `cmd` is set back to the last command that passed the
  check (`cmd_good`, stored after each passing decision). Flag bit 2.
- **R4.2** Measurement check, after the `meas` fault point: u in
  [−0.5, W − 0.5], v in [−0.5, H − 0.5], t within the OBS interval
  [t_start, t_end). A failed check discards the measurement for this decision,
  which becomes COAST (A R5.3). Flags bits 1 and 2.
- **R4.3** Output check, after the `cmd` fault point (R3.2) and before A
  stores the command, feeds its model and returns it: a command that isn't
  finite or lies outside the clamp bounds is replaced by `cmd_good`. Flags
  bits 1 and 2. A flip that leaves the command finite and in range passes.
- **R4.4** No false alarms: with `detect=1` and no fault, the four v1
  scenarios, seeds 0–9, raise no flag bit 1.
- **R4.5** `detect=0` is the default, and R3.4 holds with it.

### R5 Paired runs and outcomes

- **R5.1** Every faulted run has a clean twin: the same scenario, seed and
  controller parameters, with no fault. One twin per (scenario, seed,
  parameters) is shared by all its faulted runs.
- **R5.2** Determinism checks, before any campaign:
  - a clean twin run twice gives identical non-timing columns;
  - a **null fault**, the same bit flipped twice in the same decision, gives
    rows identical to the twin.
- **R5.3** Deviation: d_k is the angle between the faulted and the clean
  camera boresight at the end of period k, from their `pan` and `tilt`
  columns.
- **R5.4** Outcome of a single fault injected at decision k₀ (the first
  decision with flag bit 0), with band b = `dev_band_deg` and hold
  h = `dev_hold`:

  | Class | Definition |
  |---|---|
  | **masked** | d_k ≤ b for every k ≥ k₀, and no extra target loss against the twin |
  | **recovered** | d exceeds b, then stays ≤ b for at least h periods before the episode ends; no extra loss |
  | **lost, reacquired** | an extra loss (in-FOV 1 → 0 where the twin is in view), then the target is back in view and d recovers as above |
  | **lost, not recovered** | an extra loss, with the target still out of view or d > b at the episode's end |
  | **degraded** | no extra loss, but d > b at the episode's end, for example a stuck offset |

  Also per run: **persistence**, the periods from k₀ until d stays ≤ b, which
  is defined for recovered and reacquired runs; the maximum d; and whether a
  non-finite command reached the simulator (`cmd_invalid`) or a command was
  clamped (`cmd_clamped`), compared with the twin. With the detector on:
  whether it fired, after how many periods, and whether it fired with no fault
  pending.
- **R5.5** Rate runs, against their twin: Δ`rms_deg`, Δ`max_deg`, extra losses,
  reacquire time mean and max, unrecovered losses, episode success, faults
  applied and dropped, `cmd_invalid`, `cmd_clamped`, detections and recoveries.

### R6 Campaigns (Mac, lockstep, in-process)

- **R6.1** **Single faults.** For each of A's five sites and every bit
  position, `trials` runs:
  - the element cycles through the site's elements;
  - k₀ is drawn uniformly over the injection window, from a campaign seed;
  - the scenario alternates `track-sine-v1` and `track-random-v1`, and the
    seed cycles 0–9.

  Plus `cmd_bitflip` with all 32 bits. All of it twice, detector off and on
  (`cmd_bitflip` only off: the wire is outside what A's detector can see).
- **R6.2** **Fault rates.** Each of the six sites at p ∈ `rates`, on sine,
  random and step, seeds 0–9; A's five sites again with the detector on.
- **R6.3** The run list is written before the first run, with every run's
  full spec, so every run is reproducible on its own.
- **R6.4** Storage: clean twins keep `periods.csv`; faulted runs keep it only
  if their outcome isn't masked. Every run keeps `summary.json` and its row in
  `campaign.csv`. The campaign folder stays under 2 GB.
- **R6.5** Budget, estimated: about 7,700 runs at about 4.6 s of CPU each, so
  roughly 2 h with 6 parallel jobs on the Mac. Measured and reported.

### R7 Jetson confirmation sample

- **R7.1** About 50 runs from the campaigns, repeated in lockstep with the
  controller on the Jetson (`jn-sim ctl --controller classical [--param
  detect=1] --fault SPEC --once`) and the simulator on the Mac over the USB
  link. Stratified: every site, every bit class, both detector settings, a few
  rate runs, and their clean twins. The list is fixed before the board session.
- **R7.2** Pass: every sampled run's `periods.csv` is identical in every
  non-timing column to the Mac run with the same spec.
- **R7.3** If any run differs: report the first differing period and column
  and stop. The planner then decides whether to run the full campaign on the
  board.
- **R7.4** The board needs only the USB link and the code (by git bundle,
  `docs/setup.md` §2): no meter, no Pico, no quiet-board protocol.
- **R7.5** *Added 17 Dec 2026, after R7.3 fired.* R7.2 failed: 27 of 57 runs
  differ, through last-bit differences between the board's glibc and the
  Mac's libm in `sin`, `cos`, `atan` and `atan2` (`docs/faults_a.md` §12.2).
  The user decided to accept a weaker R7 instead of running the campaigns on
  the board. Each sampled run is classified against its own machine's twin,
  with the campaign's code, and passes if:
  - **W1:** it completes, or crashes, as on the Mac, with the same number of
    periods;
  - **W2:** for a single fault, it has the same k₀, the same detection (fired,
    latency, false alarms) and the same outcome class, at b = 0.1° and at
    b = 1.75°;
  - **W3:** for a rate run or twin, it has the same success, unrecovered
    losses, crash and invalid or clamped commands, and |Δ`rms_deg`| ≤ 0.01°.

  Result: W1, W3 and W2 at 1.75° hold for every run. W2 at 0.1° fails for 4
  of 35 single faults, all near-masked flips at the decorrelation floor
  (`docs/faults_a.md` §12.3).

### R8 Detector cost on the Jetson

- **R8.1** Three 60 s realtime `track-sine-v1` runs with `detect=0` and three
  with `detect=1`, pinned with `taskset -c 2`, as in A's T5. Report `ctl_us`
  p50, p99 and max, and the difference in p50.
- **R8.2** An estimate of E_det from the time difference and the measured
  power of A's compute (about 440 mW above `hold`, `docs/ctl_a.md` §9),
  labelled as an estimate. Measuring it is T8.

### R9 Reporting — `docs/faults_a.md`, `traces/faults_a_<date>/`

- **R9.1** Single faults:
  - outcome shares per site and bit class, and per bit position;
  - persistence distributions per site;
  - the share of faults that reach the simulator as non-finite or clamped
    commands;
  - the same with the detector on, plus its coverage (detected / not masked)
    and false alarms.
- **R9.2** Rates: mission metrics per site and rate, detector off and on.
- **R9.3** The hypotheses of `exploration.md` §5, each answered from the data:
  - a corrupted Kalman state decays at the filter's gain;
  - a corrupted covariance can be worse;
  - a corrupted integrator acts like a step disturbance. A's anti-windup clip
    may also bound it at the next measured period: check it;
  - after MAVFI [L35], is state and control more vulnerable than perception
    (here `meas` against `kf_x`, `pid_i`, `cmd`)?
- **R9.4** The Jetson sample's result (R7) and the detector's time (R8).
- **R9.5** Published in `traces/`: the run list, `campaign.csv`, the twins'
  summaries, the sample's run folders, the analysis scripts and plots.
  Tracking results under faults are emulated and energy numbers measured;
  they are reported side by side, never combined into one number
  (`exploration.md` §5).

### Defaults

| Parameter | Default | Source |
|---|---|---|
| injection window for k₀ | [2 s, 20 s) of the 30 s episode | decision: at least 10 s left to recover |
| `dev_band_deg` (b) | 0.1° | about half of A's RMS error on sine (0.2°) |
| `dev_hold` (h) | 50 periods (0.5 s) | decision |
| `trials` per site and bit | 10 (5 sine, 5 random) | budget (R6.5) |
| `rates` | 10⁻⁴, 10⁻³, 10⁻² per decision | about 0.3, 3 and 30 faults per 30 s episode |
| `det_v_max` | 3 rad/s | was 2 rad/s, about 5× the scenarios' peak target rate (0.41 rad/s). Changed in T3 (20 Nov) for R4.4: at 2 rad/s the rate check fired on `track-step-v1` seed 3 at k = 2103, where the filter's pan rate reached 2.06 rad/s (2.26 rad/s a period later with the detector off). That is the 5.6° jump A coasts through for 2 periods (`docs/ctl_a.md` §5.1); the update that follows absorbs it as a rate. 3 rad/s is 1.33× the largest rate over the 40 R4.4 runs and half the servo's 6 rad/s limit (`docs/faults_a.md`) |
| `det_p_max`, `det_pv_max` | 1 rad², 1 (rad/s)² | well above A's initial values (A R5.4) |
| campaign seed | 20261120 | — |

## 4. Acceptance

This spec is done when:

1. T1–T5 meet their **Done when** on the Mac: the test suite passes, R3.4 and
   R4.4 hold, and the campaigns have run.
2. T6 passes R7.2 on the Jetson and records R8. *17 Dec 2026: R7.2 failed;
   R7.3 was reported and decided (R7.5). R8 is recorded.*
3. T7 has put the results in `docs/faults_a.md` and the README, with the data
   under `traces/`.

The optional tasks (T8–T10) are not part of acceptance. Time box: about 4
evenings for T1–T5 and T7, plus one short board session for T6.

## 5. Tasks

| # | Task | Needs | Core or optional |
|---|---|---|---|
| T1 | Fault harness, `cmd_bitflip` wrapper, `jn-sim ctl --fault` | — | core (builds sim T22) |
| T2 | A's fault sites | T1 | core |
| T3 | A's detector and recovery | T2 | core |
| T4 | Campaign script and outcome analysis | T2 | core |
| T5 | Campaigns on the Mac, `docs/faults_a.md` | T3, T4 | core |
| T6 | Jetson sample and detector time | T5 | core (one short board session) |
| T7 | Writeup | T6 | core |
| T8 | E_det with the board-level meter | T6 | optional: when a board session with the meter happens anyway (for example B's) |
| T9 | Re-acquisition fix as a recovery variant | T5 | optional: if T5 shows faults stuck in A's re-acquisition gap |
| T10 | More sites (servo model, `kf_t`, PID output) | T5 | optional: if a reviewer asks for broader coverage |

Code goes in `src/jn_sim/faults.py` and `src/jn_sim/classical.py`, the
campaign in `scripts/fault_campaign.py`, tests in `tests/test_faults.py`.

### T1 Fault harness — `faults.py`, `testctl.py`, `ctl.py`, `__main__.py`

- R1, R2.
- **Tests:**
  - every bit of a float64 and a float32 element flips exactly that bit, and
    flipping it twice restores the value bit for bit;
  - spec parsing: valid single and rate specs; every invalid case of R2.1 is
    rejected;
  - rate mode: the same seed, episode, site and k give the same draws,
    whatever happened before; the flip frequency over 10⁵ decisions matches p
    within 4 standard errors;
  - `cmd_bitflip` on `hold`: the sent value differs in exactly the chosen bit,
    and flag bit 0 is set in that decision only;
  - the metadata carries the spec; `jn-sim ctl --fault` with an unknown site
    exits with status 2;
  - the import-boundary test passes with `--fault cmd_bitflip:p=0.5`.
- **Done when:** these tests pass.

### T2 A's fault sites — `classical.py`

- R3: the five sites, the injection points of R1.3, R3.1 and R3.2.
- **Tests:**
  - a single fault in each site at a chosen decision changes exactly that
    element in that decision and sets flag bit 0 there;
  - `meas`: a flip in u changes the filter update and the PID's error (R1.4);
  - a per-decision single fault in a decision without a measurement lands in
    the next one with a measurement;
  - R3.4: bit-identical non-timing columns against `0e32a33` for the four v1
    scenarios, seeds 0–9 (the old code from `git archive` into a scratch
    folder).
- **Done when:** these tests pass, and A's lockstep `ctl_us` p50 with
  `fault=None` is within 2 % of the old code's on the Mac (a measurement, not
  a test).

### T3 A's detector and recovery — `classical.py`

- R4.
- **Tests:**
  - each check of R4.1–R4.3 fires on a constructed violation and sets the
    flags; recovery leaves A in ACQUIRE with the last good command;
  - R4.4: no false alarm on the four v1 scenarios, seeds 0–9;
  - R4.5: `detect=0` keeps R3.4;
  - a NaN in `kf_x` with the detector on: A recovers and the target stays in
    view on sine.
- **Done when:** these tests pass.

### T4 Campaign script and outcome analysis — `scripts/fault_campaign.py`

- R5, R6.3, R6.4: builds the run list (single and rate) from the defaults,
  runs twins and faulted runs in-process with parallel jobs (as
  `eval_controllers.py`), computes d_k and the outcome per run, and writes
  `campaign.csv` plus summary tables under `runs/faults_<UTC>/`. It stops on
  Ctrl-C, and a run that doesn't complete is marked and kept out of the
  tables.
- **Tests:**
  - R5.2's determinism and null-fault checks;
  - outcome classification on constructed `periods.csv` pairs, one per class;
  - a resumed campaign skips the runs already done and gives the same
    `campaign.csv`.
- **Done when:** these tests pass, and a 50-run smoke campaign gives every
  class at least once or explains why not.

### T5 Campaigns on the Mac — `docs/faults_a.md`

- Run R6.1 and R6.2 on a quiet Mac (on AC, `caffeinate`). Write
  `docs/faults_a.md` with R9.1–R9.3, and pick the R7 sample.
- **Done when:** both campaigns have completed and `docs/faults_a.md` answers
  R9.1–R9.3.

### T6 Jetson sample and detector time

- The planner updates the board checkout by bundle, runs R7 and R8 from the
  Mac, and records them in `docs/faults_a.md` and `traces/`.
- **Done when:** R7.2 passes, or R7.3 has been reported and decided; and R8 is
  recorded.

### T7 Writeup — `README.md`, `exploration.md`

- README: a fault-study section in the paper's style (a headline table of
  outcome shares by site, one figure, the detector's coverage and time), and
  the roadmap row turned green.
- `exploration.md` §7: step 3 done for A, and what B–D need from the harness.
- **Done when:** both are updated and pushed.

### T8 *Optional:* E_det with the meter

- **When:** a board session with the meter happens anyway, for example B's.
- Paired rounds of A with `detect=0` and `detect=1`, as in T6b of A
  (`docs/ctl_a.md` §9), with a target in µJ: ±5 µJ needs about 55 rounds.

### T9 *Optional:* re-acquisition fix as a recovery variant

- **When:** T5 shows faults that stay stuck in A's re-acquisition gap
  (A §6, R4.5).
- A parameter, off by default, that runs acquisition whenever the gate gives
  no measurement. Compare persistence with it on and off, on the single-fault
  campaign's affected runs.

### T10 *Optional:* more sites

- The servo model's state, `kf_t`, the PID's last output and error.

## 6. Risks and unknowns

- **Mac and Jetson may not agree bit for bit.** *Happened (R7.5); the source
  was the C maths library, not numpy's sums.* numpy can take different SIMD
  paths on the two CPUs and differ in the last bit of a sum. In closed-loop
  lockstep, one last-bit difference can change a gate decision and grow. R7
  catches it; the fallback is running the campaigns on the board overnight
  (estimated at 15 s per run over the USB link).
- **The band can hide slow divergence.** A tiny perturbation changes event
  timings and may leave a small permanent difference. The null fault (R5.2)
  shows the noise floor is zero; the share of runs just above the band is
  reported.
- **Heavy tails.** Most flips are masked; the interesting outcomes come from a
  few exponent and sign bits. Results are reported per bit position, not only
  as averages.
- **The stage-1 scene is easy.** One bright disc on a uniform background makes
  re-acquisition easy, which flatters recovery. Stated as a limit.
- **Faulted A no longer matches its energy measurement.** Faults change what
  A computes, so energy under faults isn't measured here; only the
  detector's time is (R8).
- **Python details shape the results.** For example, `min`/`max` with a NaN
  return one of their arguments, so A's anti-windup clip can turn a NaN
  integrator into a bounded value. These are properties of this
  implementation and are reported as such.
