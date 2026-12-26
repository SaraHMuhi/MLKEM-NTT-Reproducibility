# Reproducing the twelve studies

## Prepare a Windows environment

Use 64-bit CPython 3.11.4, NumPy 1.25.0 and SciPy 1.10.1. S2–S5 expect a Windows Conda-style environment with Library/bin and Lib/site-packages beside python.exe. Installing packages alone cannot guarantee this layout. Use a new environment or an existing compatible one. Do not use optimized Python or disable assertions.

An example for a Windows Conda prompt follows. Skip creation if the verified interpreter is already available. Installation requires access to compatible packages and was not repeated during packaging.

    conda create -n ntt-repro python=3.11.4 numpy=1.25.0 scipy=1.10.1
    conda activate ntt-repro
    python -I -B -c "import sys,struct,numpy,scipy,pathlib; print(sys.version,struct.calcsize('P')*8,numpy.__version__,scipy.__version__); print([(pathlib.Path(sys.executable).parent / p).is_dir() for p in ('Library/bin','Lib/site-packages')])"

Check for 64 bits, the stated versions and two True values. Keep several GB free for output and use short paths. No wheels or operating system are included. The inventory and comparison tools use only the Python 3.11 standard library.

## Stage and compare

Use Windows Command Prompt with the tested environment active. Start in the extracted distribution root. Define STUDY once per session. The following commands place outputs in a sibling directory. Use a short local path and keep the source tree free of extra files.

    set "STUDY=%CD%"
    set "RUNS=%CD%/../ntt-runs"
    python -I -B prepare.py

For a complete S6 run, use the following commands. The study produces 941 listed files for comparison. Existing destinations are rejected.

    python -I -B prepare.py 6 "%RUNS%/06"
    cd /d "%RUNS%/06/study/work/R16/package"
    python -I -B -u reproduce.py --out ../new-results --jobs 4 --traces
    cd /d "%STUDY%"
    python -I -B compare.py 6 "%RUNS%/06/study/work"

Skip S6 below if already completed. For any other section set SECTION to its number and WORK to a fresh target. The example below stages S4.

    cd /d "%STUDY%"
    set "SECTION=4"
    set "WORK=%RUNS%/04"
    python -I -B prepare.py %SECTION% "%WORK%"
    cd /d "%WORK%/study/work"

Run only the corresponding section block below, starting in study/work. After the last command compare the outputs using the following commands.

    cd /d "%STUDY%"
    python -I -B compare.py %SECTION% "%WORK%/study/work"

Check each exit status before proceeding. Stop on failure and retain local logs outside the study. Each section starts from the distributed inputs, even when earlier sections have already run. Keep Python assertions enabled and do not share raw logs or machine-specific environment records.

The comparison tool checks the expected outputs listed in outputs.csv. Gzip streams are compared after decompression. S1 uses sorted compact JSON. Other records use bytes. The S6 PASS.json target adjusts only the archived version field to the current release. Additional files and successful command completion require separate checks. See VALIDATION.md for counts.

## Section commands

### S1 — Prefix and budget regression

    python -I -B prefix.py

This distribution adapter uses the regression function, generic saved certificate and the solver distributed with S6. Compare the per-unit records with R11A/results/A. Use S6 for a full solver/enumerator comparison. Historic A/B certification files document earlier independent runs. This command does not recreate the historical machine.

### S2 — Normalization domains

    python -I -B -S -u R12/tests/domains.py ../../copy R12/check

Compare classes.csv and summary.json with R12/evidence/check. The archived check covers 119 classes.

### S3 — Kernel contracts

    python -I -B -S -u R13/check.py ../../copy

Compare R13/evidence/checks.csv, contracts.csv, witnesses.csv and twiddles.csv with the distributed tables. SciPy reads the frozen constant banks.

### S4 — Exit, conversion and bypass

    python -I -B -S -u R14/ablation.py ../../copy

Inspect R14/evidence/results.csv, ties.csv, exits.csv, domains.csv, phase_switches.csv and the unit cost files. The archived run scheduled 16 exits and reselected under the original stage charges.

### S5 — Scheduler and sensitivity

From the staged work directory, use Windows Command Prompt for the redirection below so the log is plain text. The scripts compare 172 archived graphs and 972 changed cases. timing.py uses five workers.

    python -I -B -S -u R15/timing.py > R15/evidence/timing.log
    python -I -B -S -u R15/compare.py
    python -I -B -S -u R15/holdout.py
    python -I -B -S -u R15/selection.py

Optional checks after S5, from the same staged work directory, export all 172 representative inputs and test a 30-graph subset. Run export only once. It creates a new folder. Fresh compression headers may differ.

    python -I -B -S -u R15/export.py
    python -B R15/portable.py

### S6 — Generic simulator, DP and exhaustive enumeration

    cd R16/package
    python -I -B -u reproduce.py --out ../new-results --jobs 4 --traces

Use one worker if needed. Inspect PASS.json, the five checks for Tables 4–6, Figure 1 and SVG markers, per-phase charges and independent comparison records. The generic target covers 1,250,000 combinations before feasibility filtering. The archived rc.1 output includes all 150 displayed table cells and 31 frontier coordinates. Figure rendering is independent of Word typography.

### S7 — Frontier membership

    python -I -B R17/audit.py R16/package R17/new-results

Compare coordinates.csv and members.csv. The optional third argument is the original R11A/tables/frontiers.csv from the release, specified by its absolute path.

### S8 — Matched accounting

    python -I -B R21/compare.py

Compare R21/controls.csv, fixed.csv and matched.csv. Percentages use the indicated denominator. Round the original integer ratio directly for display.

### S9 — Separate D/M baseline

    cd R22
    python -I -B benchmark.py run
    python -I -B report.py

Compare run/arithmetic.json, stages.csv, grid.csv, comparison.csv and budgets.csv. The formatted 64-case companion table is R22/Final_R22/all_allowances.csv in the release. Benchmark and report operate on modeled schedules.

### S10 — Clocked U1

    cd R23
    python -I -B timing.py
    python -I -B select_u1.py
    python -I -B replay.py

Compare results/clocks.csv, winners.csv, ties.csv, frontier.csv and replay.csv. U1 inputs include the archived generic, specialized and D/M graphs. The 440-bit reserve affects eligibility only. There are 18 selected replays.

### S11 — Coverage and archived fetches

    python -I -B R24/coverage.py R24/coverage "%STUDY%/inputs"
    python -I -B R24/witness_layout.py

The final argument must identify the inputs directory of the extracted distribution. S11 checks the release-side file and a distinct staged copy against the input digest. The 160 recorded witnesses are read without replaying the transform.

### S12 — Robustness aggregation

    python -I -B R25/summarize.py

S12 reads the local R17, R22/Final_R22 and R23/Final_R23 manifests directly. R25/inputs.sha256 records the eleven data digests. Compare summary.csv, margins.csv, variants.csv, steps.csv, control.csv and clocked.csv. These are joins of prior results.
