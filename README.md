# Stage-wise reduction and twiddle storage for the ML-KEM forward NTT

**Scientific distribution 1.1.0-rc.2** · Software model and reproducibility materials

The model propagates coefficient intervals through seven stages, prices conversions and normalization, schedules phase graphs on shared resources, and chooses a policy sequence and table layout under a storage cap. The generic search covers five policies, 78,125 words, two layouts and eight configurations. A separate study compares K²RED and Montgomery assignments. The results establish neither a combined seven-policy optimum nor physical FPGA performance.

## Start here

1. Use the complete **MLKEM_NTT_Reproducibility_1.1.0-rc.2.zip** for execution. The GitHub tree exposes scientific sources directly for review. Its source download omits the large scientific inputs and traces.
2. Compare the archive SHA-256 with the approved external manifest before extracting into a new short local path. Keep the extracted tree unchanged. From its root run `python -I -B prepare.py` using the specified Windows interpreter. The checker requires exact file membership. Run it in the extracted study outside Git.
3. Follow [REPRODUCE.md](REPRODUCE.md) for the environment, staging and commands. Start with S6 for the main manuscript tables. Each step uses its own new directory and frozen upstream inputs.
4. Use [VALIDATION.md](VALIDATION.md) to interpret the comparisons and [PROVENANCE.md](PROVENANCE.md) for the path mapping and limitations.

## Source guide

| Study | Entry point or directory | Purpose |
|---|---|---|
| S1 | [prefix.py](prefix.py), [R11A](R11A/tests/regression.py) | Prefix identity, budget and tie regression |
| S2 | [R12](R12/tests/domains.py) | Directional stores and boundary domains |
| S3 | [R13](R13/check.py) | Multiplication contracts and input bounds |
| S4 | [R14](R14/ablation.py) | Terminal normalization, converter and bypass |
| S5 | [R15](R15/timing.py) | Timing sensitivity and independent event checks |
| S6 | [Simulator](R16/package/reproduce.py), [solver](R16/package/src/selection.py), [contracts](R16/package/CONTRACTS.md) | Dynamic programming, enumeration, Tables 4–6 and Figure 1 |
| S7 | [R17](R17/audit.py) | Frontier coordinates and multiplicities |
| S8 | [R21](R21/compare.py) | Matched comparisons and savings denominators |
| S9 | [R22](R22/benchmark.py) | Separate two-policy baseline |
| S10 | [R23](R23/timing.py) | Clocked U1 interface simulation and selected replay |
| S11 | [R24](R24/coverage.py) | Evidence coverage and archived twiddle fetches |
| S12 | [R25](R25/summarize.py) | Robustness across resources, conversion costs and memory |

The S6 reference folder includes per-phase charges, homogeneous controls and frontier points. R14/evidence, R15/evidence, R21, R22/Final_R22, R23/results and R25 hold the saved comparison records in the complete distribution. The data and code have no assigned public identifier in this candidate. See [release notes](RELEASE.md).

## Licensing

Software is available under MIT. Research data, results and standalone documentation are available under CC BY 4.0. See [license scope and attribution](LICENSING.md).
