# IJIES 20268370 | Reproduce Tables 4–6 and Figure 1

**Version 1.1.0-rc.2** · Author review candidate · Generic canonical exit

This package simulates the paper's original generic-exit experiment. It starts from eight resource descriptions, four allowances and the arithmetic contracts. It builds and schedules phase graphs, checks each new schedule, and solves the policy problem by dynamic programming and exhaustive enumeration. It does not read the manuscript, an external project tree or a prior timing cache. The specialized-exit and operation-cost studies in Supplements S4 and S5 are separate experiments.

## Run from an extracted copy

Use CPython 3.11 with NumPy 1.25.0. The tested interpreter is 64-bit CPython 3.11.4 on Windows. No MATLAB, FPGA tools, network connection, SciPy or plotting library is required for the reproduction command. NumPy must already be available or installed in the chosen environment. Optional historical file readers in the validator are unused.

With that interpreter active in the directory containing reproduce.py, run

    python -I -B -u reproduce.py --out ../ijies-results --jobs 2

For full phase graphs and event traces, add **--traces**. Use two workers and traces for the comparison inventory. Use **--jobs 1** on a small machine. The output directory must not exist. Avoid Python optimization flags because the scientific assertions are active checks. No result is accepted until the run finishes with PASS and writes PASS.json. The command creates the requested output directory. Existing result directories are never cleared.

For a fresh environment with an approved package source, install the single dependency using **python -m pip install -r requirements.txt**. For offline installation from a local wheel directory use **python -m pip install --no-index --find-links WHEEL_DIRECTORY -r requirements.txt**. No runtime or wheels are bundled.

## How to inspect the result

1. Inspect PASS.json, report_check.json and phase_disagreements.json. The last file should be an empty list. A mismatch record contains configuration, semantic phase key, simulated cycles and expected cycles. Missing PASS.json indicates an incomplete or failed run.
2. Compare Table4.csv and Table5.csv with their printed U0–U4 rows. The files also include U5–U7. Table6.csv contains all eight configurations. Table percentages use the corresponding comparator as denominator. Figure1.svg is a new vector plot of Figure1.csv, with one representative per nondominated coordinate. The check compares coordinates and SVG marker metadata, not pixels in a word processor.
3. For each U0…U7, open the corresponding compressed policy CSV. It has 78,125 rows, total modeled cycles, full and sliced payload bits, and entry, stages 1–7 and exit in p0…p8. The controls.csv file contains the same nine components for the five original and five optimized homogeneous policies per configuration.
4. To trace a word, start at Initial in the unit's atlas JSON, follow each From and Token pair and read its PhaseKey. Use EntryKey and the final state's Terminals entry for the two sweeps. Look up each key in the unit's phases CSV. With --traces, its graph_sha256 identifies the compressed graph, events, issue order and validation counts under traces. Original homogeneous stages are indexed by token and phase. The integer IDs in JSON object keys are stored as strings.
5. Inspect the search JSON and ties CSV per configuration for the Bellman certificate, predecessor ties, terminal payloads, joint and restricted layouts, and mixed-only minima. All word–layout pairs share a word's timing under the streamed constant-port assumption. The sliced image changes payload and feasibility. It does not change request order.
6. Inspect vector_checks.csv for both arithmetic paths and Validator_Self_Test_Results.csv for positive and negative event fixtures. The 524-polynomial corpus is tested on 28 distinct policy words, including all homogeneous controls. This is an arithmetic check, not scheduled memory replay for every word.

## Files and interpretation

- [Arithmetic and architecture contracts](CONTRACTS.md) describe the five policies, conversions, original controls and scheduler.
- [Provenance](PROVENANCE.md) identifies the retained source modules, comparison targets and portability adaptations.
- [Release notes](RELEASE.md) describe the simulator and the terms that apply to its components.
- SHA256SUMS.txt covers source, data and documentation. Keep the original line endings. The runner verifies this inventory before starting. Reference values are used for comparison only. The numbers in the paper are modeled results, without hardware calibration.

The reference arithmetic changes representation but preserves residues. The scheduling validator checks feasibility and resource ownership. The independent enumerator compares the Bellman certificate against every prefix. Agreement of these tests cannot establish the physical accuracy of operation latencies or the correctness of all possible implementations.

## Licensing

Software is available under MIT. Research data, results and standalone documentation are available under CC BY 4.0. See [license scope and attribution](../../LICENSING.md).
