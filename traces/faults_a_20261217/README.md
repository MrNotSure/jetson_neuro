# Fault study for controller A: campaigns and board session, 17 Dec 2026

The data behind `docs/faults_a.md`:
- the two Mac campaigns of 23 Nov 2026 (`docs/spec_faults.md` R6), as tables
  and twins;
- the board session of 17 Dec 2026, with the Jetson confirmation sample
  (R7) and the detector's time on the board (R8).

Results are in `docs/faults_a.md` (campaigns §3–§11, board §12).

## What's here

- **Code.**
  - The campaigns ran `d28ff3f`. The board session ran `09dfd04` on both
    machines, `git_dirty` false.
  - `src/` is the same tree in both (`0fec8ae`).
  - The board ran a fresh clone from a git bundle, since its radio is off.
- **`commands.log`** lists every command with its UTC time. The nine `sudo`
  calls are marked ROOT: timers (×2 stop, ×2 start), the clock (×2),
  `nvpmodel -q --verbose` (×2) and one warm reboot.
- **`campaign_single/`, `campaign_rate/`** hold each campaign's files:
  - `runlist.csv`: every run's spec, written before the first run;
  - `campaign.csv`: one row per run, outcome and metrics;
  - `campaign.json`: settings and versions;
  - `tables.md`, plus `report.md` in the single folder: summary tables;
  - `timing.csv`, `determinism.json` (R5.2), `invocations.jsonl`,
    `incomplete.csv` (empty);
  - `twins/<id>/`: each clean twin's `meta.json`, `summary.json` and
    `result.json`;
  - `campaign_single/jetson_sample.txt`: the R7 sample list (57 runs), fixed
    on 23 Nov.
- **Not included from the campaigns:** the faulted runs' own folders (1.9 GB
  and 296 MB). Every run is reproducible from `runlist.csv` with
  `scripts/fault_campaign.py`. `campaign.csv`'s `dev_records` reclassify any
  band ≥ 0.1° without them.
- **`sample_mac/<run_id>/`** holds the 57 Mac reference runs with full
  `periods.csv`, rerun on 23 Nov. Interrupted earlier attempts are left out.
- **`sample_board/<run_id>/<sim run>/`** holds the same 57 runs with the
  controller on the Jetson.
  - `driver.csv` has one row per run: exit codes, status, wall time.
  - `logs/` has each run's controller and simulator output.
- **`r8/`** holds the six 60 s realtime runs, detector off and on
  interleaved:
  - `sim/T<n>_d<detect>/`;
  - `driver.csv`, `logs/`;
  - `board_state.txt`, read-only snapshots before each run;
  - `r8_result.txt` and `.json`.
- **`raw/`** has the session's records:
  - board state at the start, after the reboot and at the end;
  - the power mode before and after the reboot (`power_mode*.txt`,
    `nvpmodel_verbose*.txt`, `nvpmodel_journal.txt`);
  - `versions.txt`;
  - the R7 comparison (`r7_compare.txt`), the summary comparison
    (`r7_summary_diff.txt`) and the weaker criterion (`r7_weak.txt`, `.csv`);
  - the libm check (`mathcheck_compare.txt`).
- **`scripts/`** has the scripts as they ran:
  - `jetson_sample.py`, the board driver, also in `scripts/`;
  - `fault_campaign.py` at `09dfd04`;
  - `r7_weak.py`, `r8_analyze.py`, `mathcheck.py`;
  - `clocksync.py`, from `t6b_20261102`.
- **`plots/`** has copies of `docs/img/faults_*.png`, made by
  `fault_campaign.py report`.

## Reproducing the analyses (no hardware)

```sh
T=traces/faults_a_20261217
.venv/bin/python scripts/fault_campaign.py compare $T/sample_board $T/sample_mac   # R7.2: 30 identical, 27 different
.venv/bin/python $T/scripts/r7_weak.py $T/sample_board $T/sample_mac /private/tmp/r7_weak   # R7.5
.venv/bin/python $T/scripts/r8_analyze.py $T/r8                                    # R8, rewrites r8_result.*
```

## Notes

- `periods.csv` files are `gzip -9` of the original. The scripts above read
  them as they are.
- The libm check's arrays (`mathcheck_*.npz`, 46 MB each) are left out. Run
  `scripts/mathcheck.py OUT.npz` on each machine, then
  `mathcheck.py --compare A.npz B.npz`.
- **R7 ran before the warm reboot,** with the power mode not applied. Lockstep
  results don't depend on it (R7.4). R8 ran after the reboot, in 25 W mode
  with the masks applied.
- **Both parts went through an ssh tunnel over the USB link**
  (`127.0.0.1:5556` → `192.168.55.1:5555`). macOS refused direct
  connections from the venv's Python (Local Network permission). The
  controller bound only the board's USB-link address.
- A first R7 attempt failed to connect on its first run and was set aside;
  it isn't included (`commands.log`, 10:50:40).

Copied from `runs/faults_a_20261217/`, `runs/jetson_sample_20261217/` and the
two `runs/faults_20261123T*` campaign folders on the Mac.
