# Verification of 1.1.0-rc.2

All twelve affected workflows completed on 64-bit Windows with CPython 3.11.4, NumPy 1.25.0 and SciPy 1.10.1. Each used its own working tree. S6 used four workers with trace output. S5 also exported 172 inputs matching after decompression and checked 30 representative traces. The environment already existed.

The independent comparison covered 2,265 outputs. Relative to the archived targets 2,256 matched byte for byte after decompression where applicable. Eight S1 JSON files agree as parsed values. The S6 PASS.json record changes only the version from 1.0.0-rc.1 to 1.1.0-rc.2. Compared with the previous reproduction output, 2,264 matched byte for byte with the same version difference. The reference data are retained. The expected digest in outputs.csv accounts for that single version change.

## Section results

| Section | Study | Files compared | Result |
|---|---|---:|---|
| S1 | Prefix and budget regression | 8 | Eight prefix records matched as JSON values, with different indentation. |
| S2 | Normalization domains | 6 | 1,535,761 integer–class cases in 119 classes passed. |
| S3 | Arithmetic contracts | 5 | 3,807,714 input–twiddle comparisons. The 160 historical witness records were read as evidence. |
| S4 | Matched exits and switches | 29 | 64 settings and 408 tie records matched, including the exit schedules and signed word costs. |
| S5 | Resource and cost sensitivity | 1,010 | 172 reference comparisons, 972 changed cases and 232 selection cells matched. |
| S6 | Generic simulator and enumeration | 941 | 1,250,000 combinations. All 150 printed cells and 31 frontier points matched. |
| S7 | Pareto coordinates | 2 | 31 points including 15 intermediate coordinates. |
| S8 | Comparison accounting | 3 | Matched and original controls, fixed words and reselected results agreed. |
| S9 | K²RED/Montgomery baseline | 117 | 112 stage schedules and 1,024 configuration–word rows matched. |
| S10 | Clocked U1 study | 124 | 100 phase schedules and 18 selected replays matched. |
| S11 | Coverage and witness layout | 11 | 160 archived sliced witness records and 143,360 fetches checked. |
| S12 | Robustness aggregation | 9 | 11 pinned inputs, 232 cells, 32 frontier checks and 64 control matches. |

The generic simulator checked 888 unique schedules and 2,088 phase classes with zero phase disagreements. All 20 event-validator tests passed. Selection retained 328 latency-tie entries across the evaluated scopes. The five report checks cover Tables 4, 5 and 6, the numerical frontier and SVG markers. The specialized-exit study reselects policies under pinned upstream costs. The additional clocked study uses software interfaces. These checks cannot establish physical implementation performance.

After the run, three module descriptions were clarified and the two embedded S5 integrity digests were updated for the changed reference documentation. Executable syntax was unchanged apart from the digest literals. Both guards were checked against the final reference module. No numerical code or input was modified after testing.
