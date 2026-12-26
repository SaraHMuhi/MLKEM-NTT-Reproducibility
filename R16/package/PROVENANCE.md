# Source and data provenance

The review candidate targets the original generic-exit study for IJIES 20268370. SHA256SUMS.txt identifies the exact files, including the comparison data. This edition cleans the scientific sources and keeps the archived reference data intact. S6 uses the cleaned solve routine and a separate exhaustive traversal. The stored PASS.json identifies the baseline simulator. The new run reports the current distribution version.

| Source in src | Function |
|---|---|
| model.py, search.py | Original plans, phase graphs, payload and transition handling |
| signed_atlas.py, store_baselines.py | Signed-shift stores and alternative store descriptors |
| identity_graph.py, boundary_model.py | Identity bypass and optimized conversion |
| Independent_Python_Scheduler.py, Independent_Validator.py | Scheduling and event checks |
| Numerical_Executor.py, packed_layout.py | Numerical controls, oracles and packed addressing |

The portable drivers replace project-specific orchestration. simulator.py constructs the forward banks and graphs and schedules each distinct serialized graph within one configuration. selection.py retains the solve routine from bypass_dp.py and the packed allocator and adds a separate exhaustive traversal. vectors.py compares original and optimized arithmetic. report.py chooses winners, computes gains and draws the frontiers. reproduce.py checks the inventory and coordinates the run.

The frozen input corpus and expected output use signed little-endian 64-bit integers, 524 consecutive polynomials of 256 coefficients each. Reshape to (256,524) in Fortran order. The expected matrix comes from the polynomial oracle and agrees with the canonical forward transform and all 160 archived final digests. vectors_words.json deduplicates the witness words. The arithmetic checks do not replay timed memory events.

The configurations and four additional budgets are model inputs. baseline_phases.json records the original qualified generic-exit charges. expected_report.json records displayed cells from the manuscript and the joint frontiers from the independent optimization check. The runner checks file hashes at startup, then compares numerical targets only after generating the corresponding results. No table value or archived latency seeds the optimizer.

The reference directory contains outputs of the extracted test run. It is provided for direct comparison and is never used to generate results. Compare decompressed CSV records, since gzip timestamps can differ. The phase trace digest covers ordered ID, start, finish and resource tuples. For complete graph and event records use --traces.
