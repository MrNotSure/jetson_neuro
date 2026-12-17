# Report: faults_20261123T082438Z_single and faults_20261123T100027Z_rate

Code d28ff3f (dirty: False), Python 3.12.15, numpy 2.5.4. Single-fault runs: 6720.

R5.2 determinism checks: pass (12 checks).

Runs where the fault never landed (no flag bit 0): 0 []

## Outcome shares, band b = 0.1 deg, hold h = 50

**By site, detector off, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas | 640 | 9.1 | 0.0 | 90.9 | 0.0 | 0.0 | 0.0 |
| kf_x | 640 | 22.3 | 0.0 | 77.7 | 0.0 | 0.0 | 0.0 |
| kf_P | 640 | 29.4 | 0.0 | 70.6 | 0.0 | 0.0 | 0.0 |
| pid_i | 640 | 16.2 | 0.0 | 83.8 | 0.0 | 0.0 | 0.0 |
| cmd | 640 | 22.3 | 0.0 | 76.1 | 0.0 | 1.4 | 0.2 |
| cmd_bitflip | 320 | 0.6 | 0.0 | 99.4 | 0.0 | 0.0 | 0.0 |

**By site and bit class, detector off, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| meas exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| meas mantissa | 520 | 11.2 | 0.0 | 88.8 | 0.0 | 0.0 | 0.0 |
| kf_x sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_x exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_x mantissa | 520 | 27.5 | 0.0 | 72.5 | 0.0 | 0.0 | 0.0 |
| kf_P sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_P exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_P mantissa | 520 | 36.2 | 0.0 | 63.8 | 0.0 | 0.0 | 0.0 |
| pid_i sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| pid_i exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| pid_i mantissa | 520 | 20.0 | 0.0 | 80.0 | 0.0 | 0.0 | 0.0 |
| cmd sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| cmd exponent | 110 | 0.0 | 0.0 | 90.9 | 0.0 | 8.2 | 0.9 |
| cmd mantissa | 520 | 27.5 | 0.0 | 72.5 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip exponent | 80 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip mantissa | 230 | 0.9 | 0.0 | 99.1 | 0.0 | 0.0 | 0.0 |

**By site, detector on, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas | 640 | 9.1 | 0.0 | 90.9 | 0.0 | 0.0 | 0.0 |
| kf_x | 640 | 22.3 | 0.0 | 77.7 | 0.0 | 0.0 | 0.0 |
| kf_P | 640 | 29.4 | 0.0 | 70.6 | 0.0 | 0.0 | 0.0 |
| pid_i | 640 | 16.2 | 0.0 | 83.8 | 0.0 | 0.0 | 0.0 |
| cmd | 640 | 22.3 | 0.0 | 77.7 | 0.0 | 0.0 | 0.0 |

**By site and bit class, detector on, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| meas exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| meas mantissa | 520 | 11.2 | 0.0 | 88.8 | 0.0 | 0.0 | 0.0 |
| kf_x sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_x exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_x mantissa | 520 | 27.5 | 0.0 | 72.5 | 0.0 | 0.0 | 0.0 |
| kf_P sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_P exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| kf_P mantissa | 520 | 36.2 | 0.0 | 63.8 | 0.0 | 0.0 | 0.0 |
| pid_i sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| pid_i exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| pid_i mantissa | 520 | 20.0 | 0.0 | 80.0 | 0.0 | 0.0 | 0.0 |
| cmd sign | 10 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| cmd exponent | 110 | 0.0 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 |
| cmd mantissa | 520 | 27.5 | 0.0 | 72.5 | 0.0 | 0.0 | 0.0 |

## Outcome shares, band b = 1.75 deg, hold h = 50

**By site, detector off, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas | 640 | 79.5 | 19.8 | 0.6 | 0.0 | 0.0 | 0.0 |
| kf_x | 640 | 98.0 | 2.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P | 640 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i | 640 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd | 640 | 96.6 | 1.9 | 0.0 | 0.0 | 1.4 | 0.2 |
| cmd_bitflip | 320 | 91.9 | 8.1 | 0.0 | 0.0 | 0.0 | 0.0 |

**By site and bit class, detector off, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas sign | 10 | 0.0 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| meas exponent | 110 | 1.8 | 94.5 | 3.6 | 0.0 | 0.0 | 0.0 |
| meas mantissa | 520 | 97.5 | 2.5 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x exponent | 110 | 88.2 | 11.8 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P exponent | 110 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i exponent | 110 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd sign | 10 | 90.0 | 10.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd exponent | 110 | 80.9 | 10.0 | 0.0 | 0.0 | 8.2 | 0.9 |
| cmd mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip sign | 10 | 80.0 | 20.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip exponent | 80 | 70.0 | 30.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd_bitflip mantissa | 230 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

**By site, detector on, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas | 640 | 95.2 | 4.8 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x | 640 | 98.8 | 1.2 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P | 640 | 99.8 | 0.2 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i | 640 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd | 640 | 98.9 | 1.1 | 0.0 | 0.0 | 0.0 | 0.0 |

**By site and bit class, detector on, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| meas sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| meas exponent | 110 | 81.8 | 18.2 | 0.0 | 0.0 | 0.0 | 0.0 |
| meas mantissa | 520 | 97.9 | 2.1 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x exponent | 110 | 92.7 | 7.3 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_x mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P exponent | 110 | 99.1 | 0.9 | 0.0 | 0.0 | 0.0 | 0.0 |
| kf_P mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i sign | 10 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i exponent | 110 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| pid_i mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd sign | 10 | 90.0 | 10.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd exponent | 110 | 94.5 | 5.5 | 0.0 | 0.0 | 0.0 | 0.0 |
| cmd mantissa | 520 | 100.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |

## Most dangerous bit positions (detector off)

| site | bit | class | lost or crash | degraded at 1.75 deg | max d median (deg) |
|---|---|---|---|---|---|
| cmd | 62 | exponent | 10/10 | 0/10 | 79.04 |
| meas | 61 | exponent | 0/10 | 4/10 | 12.72 |
| meas | 59 | exponent | 0/10 | 0/10 | 8.72 |
| cmd_bitflip | 30 | exponent | 0/10 | 0/10 | 8.44 |
| meas | 56 | exponent | 0/10 | 0/10 | 8.39 |
| meas | 58 | exponent | 0/10 | 0/10 | 8.31 |
| meas | 55 | exponent | 0/10 | 0/10 | 8.25 |
| meas | 57 | exponent | 0/10 | 0/10 | 8.22 |
| meas | 60 | exponent | 0/10 | 0/10 | 7.91 |
| meas | 62 | exponent | 0/10 | 0/10 | 7.34 |
| meas | 54 | exponent | 0/10 | 0/10 | 7.11 |
| meas | 63 | sign | 0/10 | 0/10 | 6.38 |
| meas | 53 | exponent | 0/10 | 0/10 | 6.19 |
| meas | 52 | exponent | 0/10 | 0/10 | 5.47 |
| meas | 51 | mantissa | 0/10 | 0/10 | 3.72 |
| cmd | 54 | exponent | 0/10 | 0/10 | 3.50 |
| kf_x | 62 | exponent | 0/10 | 0/10 | 2.43 |
| cmd_bitflip | 25 | exponent | 0/10 | 0/10 | 2.14 |
| pid_i | 55 | exponent | 0/10 | 0/10 | 1.52 |
| pid_i | 62 | exponent | 0/10 | 0/10 | 1.47 |

## Non-finite and clamped commands reaching the simulator

Runs whose `cmd_invalid` / `cmd_clamped` count exceeds the twin's (the twins have none).

| site | detector | n | non-finite | clamped | crash |
|---|---|---|---|---|---|
| meas | off | 640 | 0.6 % (4/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| meas | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| kf_x | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| kf_x | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| kf_P | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| kf_P | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| pid_i | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| pid_i | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| cmd | off | 640 | 1.6 % (10/640) | 0.8 % (5/640) | 0.2 % (1/640) |
| cmd | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| cmd_bitflip | off | 320 | 0.0 % (0/320) | 3.8 % (12/320) | 0.0 % (0/320) |

Crashes (controller exceptions):

- cmd: `ValueError: math domain error` × 1 (e.g. s_cmd_b62_t0_d0)

## Detector coverage and false alarms (A's sites)

| site | band | not masked (off) | detected (on) | coverage | detected while masked (off) | latency median / max (periods) |
|---|---|---|---|---|---|---|
| meas | 0.1 | 582 | 158 | 27.1 % (158/582) | 0 | 0 / 1 |
| kf_x | 0.1 | 497 | 10 | 2.0 % (10/497) | 0 | 0 / 0 |
| kf_P | 0.1 | 452 | 78 | 17.3 % (78/452) | 0 | 0 / 0 |
| pid_i | 0.1 | 536 | 25 | 4.7 % (25/536) | 0 | 0 / 0 |
| cmd | 0.1 | 497 | 15 | 3.0 % (15/497) | 0 | 0 / 0 |
| all | 0.1 | 2564 | 286 | 11.2 % (286/2564) | 0 | 0 / 1 |
| meas | 1.75 | 131 | 127 | 96.9 % (127/131) | 31 | 0 / 1 |
| kf_x | 1.75 | 13 | 5 | 38.5 % (5/13) | 5 | 0 / 0 |
| kf_P | 1.75 | 0 | 0 | – | 78 | 0 / 0 |
| pid_i | 1.75 | 0 | 0 | – | 25 | 0 / 0 |
| cmd | 1.75 | 22 | 15 | 68.2 % (15/22) | 0 | 0 / 0 |
| all | 1.75 | 166 | 147 | 88.6 % (147/166) | 139 | 0 / 1 |

Detections with no fault pending (before k0, or after the first recovery): 1 in 1 of 3200 runs ['s_meas_b54_t7_d1']

**A's five sites, detector off, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| all | 3200 | 19.9 | 0.0 | 79.8 | 0.0 | 0.3 | 0.0 |

**A's five sites, detector on, b = 0.1 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| all | 3200 | 19.9 | 0.0 | 80.1 | 0.0 | 0.0 | 0.0 |

**A's five sites, detector off, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| all | 3200 | 94.8 | 4.8 | 0.1 | 0.0 | 0.3 | 0.0 |

**A's five sites, detector on, b = 1.75 deg** (per cent of runs)

| | n | masked | recovered | degraded | lost, reacq. | lost, not rec. | crash |
|---|---|---|---|---|---|---|---|
| all | 3200 | 98.5 | 1.5 | 0.0 | 0.0 | 0.0 | 0.0 |

## Persistence (periods), b = 0.1 deg

| site | detector | n | median | p90 | max |
|---|---|---|---|---|---|

## Persistence (periods), b = 1.75 deg

| site | detector | n | median | p90 | max |
|---|---|---|---|---|---|
| meas | off | 127 | 29 | 36 | 47 |
| meas | on | 31 | 24 | 29 | 31 |
| kf_x | off | 13 | 11 | 30 | 44 |
| kf_x | on | 8 | 10 | 16 | 26 |
| kf_P | on | 1 | 10 | 10 | 10 |
| cmd | off | 12 | 17 | 29 | 31 |
| cmd | on | 7 | 9 | 24 | 26 |
| cmd_bitflip | off | 26 | 31 | 33 | 34 |

Second band: 1.75 deg (the smallest multiple of 0.25 deg at which every floor run below is masked).

## Decorrelation floor

1052 runs with a flip of relative size < 2^-20, not masked at 0.1 deg, no extra loss. d over their last 5 s, pooled: p50 0.210, p90 0.424, p99 0.646, p99.9 0.815, max 1.314 deg. Largest d from k0 + 3 s on, per run: median 0.716, max 1.545 deg.

- the same 1690 small flips (including masked ones) at b = 0.1: {'masked': 638, 'recovered': 0, 'degraded': 1052, 'lost_reacquired': 0, 'lost_not_recovered': 0, 'crash': 0}
- the same 1690 small flips (including masked ones) at b = 1.75: {'masked': 1690, 'recovered': 0, 'degraded': 0, 'lost_reacquired': 0, 'lost_not_recovered': 0, 'crash': 0}

## Track time-outs and the re-acquisition gap

Runs where A's track timed out (COAST -> ACQUIRE) more often than in the twin, and runs with a COAST stretch of `coast_max` (30) periods after k0 (the twin had none).

| site | detector | n | more time-outs than twin | full-length coast | re-initialised more than twin |
|---|---|---|---|---|---|
| meas | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 21.6 % (138/640) |
| meas | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 4.8 % (31/640) |
| kf_x | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 6.4 % (41/640) |
| kf_x | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 6.4 % (41/640) |
| kf_P | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| kf_P | on | 640 | 0.5 % (3/640) | 0.0 % (0/640) | 12.2 % (78/640) |
| pid_i | off | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| pid_i | on | 640 | 0.3 % (2/640) | 0.0 % (0/640) | 3.9 % (25/640) |
| cmd | off | 640 | 0.9 % (6/640) | 0.9 % (6/640) | 1.6 % (10/640) |
| cmd | on | 640 | 0.0 % (0/640) | 0.0 % (0/640) | 0.0 % (0/640) |
| cmd_bitflip | off | 320 | 0.0 % (0/320) | 0.0 % (0/320) | 0.0 % (0/320) |

## Hypotheses

Filter at steady state, a measurement every period: K0 = 0.587, K1 = 25.17 s^-1, |eig((I - KH)F)| = 0.642, 0.642; an error falls 10x in 5.2 periods.

kf_x by element kind, detector off, b = 0.1 deg:

- angle: n 320, shares masked 18, degraded 82; persistence median nan, p90 nan periods (n 0); recovered runs with more re-inits than the twin: 0
- rate: n 320, shares masked 26, degraded 74; persistence median nan, p90 nan periods (n 0); recovered runs with more re-inits than the twin: 0

kf_x by element kind, detector off, b = 1.75 deg:

- angle: n 320, shares masked 97, recovered 3; persistence median 11, p90 26 periods (n 11); recovered runs with more re-inits than the twin: 6
- rate: n 320, shares masked 99, recovered 1; persistence median 36, p90 42 periods (n 2); recovered runs with more re-inits than the twin: 2

- kf_x (off): max d over all runs 14.14 deg; median of max d 0.703; runs with extra losses 0; crashes 0
- kf_P (off): max d over all runs 1.24 deg; median of max d 0.665; runs with extra losses 0; crashes 0
- pid_i (off): max d over all runs 1.74 deg; median of max d 0.709; runs with extra losses 0; crashes 0
- meas (off): max d over all runs 27.08 deg; median of max d 0.782; runs with extra losses 0; crashes 0
- cmd (off): max d over all runs 107.11 deg; median of max d 0.689; runs with extra losses 9; crashes 1
- pid_i flips that left |ki * i| > i_max (or non-finite): 25; their max d: median 1.483, max 1.738 deg; extra losses 0

Perception against state and control (detector off), non-masked and lost-or-crash shares:

- b = 0.1, meas: not masked 90.9 %, lost or crash 0.0 %, degraded 90.9 %
- b = 0.1, kf_x: not masked 77.7 %, lost or crash 0.0 %, degraded 77.7 %
- b = 0.1, kf_P: not masked 70.6 %, lost or crash 0.0 %, degraded 70.6 %
- b = 0.1, pid_i: not masked 83.8 %, lost or crash 0.0 %, degraded 83.8 %
- b = 0.1, cmd: not masked 77.7 %, lost or crash 1.6 %, degraded 76.1 %
- b = 1.75, meas: not masked 20.5 %, lost or crash 0.0 %, degraded 0.6 %
- b = 1.75, kf_x: not masked 2.0 %, lost or crash 0.0 %, degraded 0.0 %
- b = 1.75, kf_P: not masked 0.0 %, lost or crash 0.0 %, degraded 0.0 %
- b = 1.75, pid_i: not masked 0.0 %, lost or crash 0.0 %, degraded 0.0 %
- b = 1.75, cmd: not masked 3.4 %, lost or crash 1.6 %, degraded 0.0 %

## Fault rates (faults_20261123T100027Z_rate, 990 runs)

### Rate runs against their twins

| site | p | detect | n | Δrms mean (deg) | Δmax mean (deg) | extra losses | unrecovered | success | applied | dropped | cmd_invalid | cmd_clamped | detections | crashes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| meas | 0.0001 | 0 | 30 | 0.013 | 0.391 | 0 | 0 | 30/30 | 12 | 0 | 0 | 0 | 0 | 0 |
| meas | 0.001 | 0 | 30 | 0.074 | 1.799 | 0 | 0 | 30/30 | 83 | 19 | 0 | 0 | 0 | 0 |
| meas | 0.01 | 0 | 30 | 1.074 | 7.885 | 0 | 0 | 30/30 | 803 | 100 | 2238 | 0 | 0 | 0 |
| kf_x | 0.0001 | 0 | 30 | 0.000 | 0.003 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| kf_x | 0.001 | 0 | 30 | 0.024 | 0.054 | 0 | 0 | 30/30 | 72 | 0 | 0 | 0 | 0 | 0 |
| kf_x | 0.01 | 0 | 30 | 0.040 | 1.108 | 0 | 0 | 30/30 | 843 | 0 | 0 | 0 | 0 | 0 |
| kf_P | 0.0001 | 0 | 30 | -0.000 | 0.005 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| kf_P | 0.001 | 0 | 30 | -0.001 | 0.009 | 0 | 0 | 30/30 | 51 | 0 | 0 | 0 | 0 | 0 |
| kf_P | 0.01 | 0 | 30 | 0.003 | 0.045 | 0 | 0 | 30/30 | 807 | 0 | 0 | 0 | 0 | 0 |
| pid_i | 0.0001 | 0 | 30 | -0.000 | 0.000 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| pid_i | 0.001 | 0 | 30 | 0.024 | 0.059 | 0 | 0 | 30/30 | 93 | 0 | 0 | 0 | 0 | 0 |
| pid_i | 0.01 | 0 | 30 | 0.010 | 0.317 | 0 | 0 | 30/30 | 921 | 0 | 0 | 0 | 0 | 0 |
| cmd | 0.0001 | 0 | 30 | 0.001 | 0.025 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| cmd | 0.001 | 0 | 30 | 0.024 | 0.097 | 0 | 0 | 30/30 | 102 | 0 | 0 | 1 | 0 | 0 |
| cmd | 0.01 | 0 | 30 | 7.566 | 16.604 | 12 | 2 | 25/30 | 808 | 0 | 145 | 2990 | 0 | 1 |
| cmd_bitflip | 0.0001 | 0 | 30 | 0.001 | -0.001 | 0 | 0 | 30/30 | 6 | 0 | 0 | 0 | 0 | 0 |
| cmd_bitflip | 0.001 | 0 | 30 | 0.027 | 0.806 | 0 | 0 | 30/30 | 78 | 0 | 0 | 4 | 0 | 0 |
| cmd_bitflip | 0.01 | 0 | 30 | 0.243 | 3.813 | 0 | 0 | 30/30 | 954 | 0 | 0 | 38 | 0 | 0 |
| meas | 0.0001 | 1 | 30 | -0.000 | -0.026 | 0 | 0 | 30/30 | 12 | 0 | 0 | 0 | 6 | 0 |
| meas | 0.001 | 1 | 30 | 0.002 | 0.168 | 0 | 0 | 30/30 | 86 | 16 | 0 | 0 | 19 | 0 |
| meas | 0.01 | 1 | 30 | 0.153 | 2.952 | 0 | 0 | 30/30 | 811 | 92 | 0 | 0 | 184 | 0 |
| kf_x | 0.0001 | 1 | 30 | 0.000 | 0.003 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| kf_x | 0.001 | 1 | 30 | 0.024 | 0.054 | 0 | 0 | 30/30 | 72 | 0 | 0 | 0 | 0 | 0 |
| kf_x | 0.01 | 1 | 30 | 0.028 | 0.838 | 0 | 0 | 30/30 | 843 | 0 | 0 | 0 | 17 | 0 |
| kf_P | 0.0001 | 1 | 30 | -0.000 | 0.005 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| kf_P | 0.001 | 1 | 30 | -0.001 | 0.047 | 0 | 0 | 30/30 | 51 | 0 | 0 | 0 | 6 | 0 |
| kf_P | 0.01 | 1 | 30 | 0.005 | 0.185 | 0 | 0 | 30/30 | 807 | 0 | 0 | 0 | 119 | 0 |
| pid_i | 0.0001 | 1 | 30 | -0.000 | 0.000 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| pid_i | 0.001 | 1 | 30 | 0.023 | 0.041 | 0 | 0 | 30/30 | 93 | 0 | 0 | 0 | 1 | 0 |
| pid_i | 0.01 | 1 | 30 | 0.002 | 0.076 | 0 | 0 | 30/30 | 921 | 0 | 0 | 0 | 16 | 0 |
| cmd | 0.0001 | 1 | 30 | 0.001 | 0.025 | 0 | 0 | 30/30 | 9 | 0 | 0 | 0 | 0 | 0 |
| cmd | 0.001 | 1 | 30 | 0.023 | 0.097 | 0 | 0 | 30/30 | 102 | 0 | 0 | 0 | 1 | 0 |
| cmd | 0.01 | 1 | 30 | 0.033 | 1.025 | 0 | 0 | 30/30 | 819 | 0 | 0 | 0 | 21 | 0 |

| site | p | detector | runs with a crash | runs changed (d > 0.1 deg or a loss) | runs with non-finite cmds | with clamped cmds | reacq max (s, worst) |
|---|---|---|---|---|---|---|---|
| meas | 0.0001 | off | 0 | 9/30 | 0 | 0 | 0.00 |
| meas | 0.001 | off | 0 | 21/30 | 0 | 0 | 0.00 |
| meas | 0.01 | off | 0 | 30/30 | 3 | 0 | 0.00 |
| kf_x | 0.0001 | off | 0 | 3/30 | 0 | 0 | 0.00 |
| kf_x | 0.001 | off | 0 | 27/30 | 0 | 0 | 0.00 |
| kf_x | 0.01 | off | 0 | 30/30 | 0 | 0 | 0.00 |
| kf_P | 0.0001 | off | 0 | 3/30 | 0 | 0 | 0.00 |
| kf_P | 0.001 | off | 0 | 22/30 | 0 | 0 | 0.00 |
| kf_P | 0.01 | off | 0 | 30/30 | 0 | 0 | 0.00 |
| pid_i | 0.0001 | off | 0 | 9/30 | 0 | 0 | 0.00 |
| pid_i | 0.001 | off | 0 | 27/30 | 0 | 0 | 0.00 |
| pid_i | 0.01 | off | 0 | 30/30 | 0 | 0 | 0.00 |
| cmd | 0.0001 | off | 0 | 6/30 | 0 | 0 | 0.00 |
| cmd | 0.001 | off | 0 | 24/30 | 0 | 1 | 0.00 |
| cmd | 0.01 | off | 1 | 30/30 | 9 | 11 | 19.53 |
| cmd_bitflip | 0.0001 | off | 0 | 6/30 | 0 | 0 | 0.00 |
| cmd_bitflip | 0.001 | off | 0 | 27/30 | 0 | 4 | 0.00 |
| cmd_bitflip | 0.01 | off | 0 | 30/30 | 0 | 15 | 0.00 |
| meas | 0.0001 | on | 0 | 9/30 | 0 | 0 | 0.00 |
| meas | 0.001 | on | 0 | 21/30 | 0 | 0 | 0.00 |
| meas | 0.01 | on | 0 | 30/30 | 0 | 0 | 0.00 |
| kf_x | 0.0001 | on | 0 | 3/30 | 0 | 0 | 0.00 |
| kf_x | 0.001 | on | 0 | 27/30 | 0 | 0 | 0.00 |
| kf_x | 0.01 | on | 0 | 30/30 | 0 | 0 | 0.00 |
| kf_P | 0.0001 | on | 0 | 3/30 | 0 | 0 | 0.00 |
| kf_P | 0.001 | on | 0 | 22/30 | 0 | 0 | 0.00 |
| kf_P | 0.01 | on | 0 | 30/30 | 0 | 0 | 0.00 |
| pid_i | 0.0001 | on | 0 | 9/30 | 0 | 0 | 0.00 |
| pid_i | 0.001 | on | 0 | 27/30 | 0 | 0 | 0.00 |
| pid_i | 0.01 | on | 0 | 30/30 | 0 | 0 | 0.00 |
| cmd | 0.0001 | on | 0 | 6/30 | 0 | 0 | 0.00 |
| cmd | 0.001 | on | 0 | 24/30 | 0 | 0 | 0.00 |
| cmd | 0.01 | on | 0 | 30/30 | 0 | 0 | 0.00 |

Rate twins with the detector on: 30, detections 0.

