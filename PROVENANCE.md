# Scientific provenance and portability

The authors of the associated manuscript are Sara Hussien Muhi, Ivan Abdulzahraa Hashim and Jabbar Khalaf Mohammed. The citation file identifies the proposed software creators for confirmation. Preserve source attribution and distinguish the software version from the manuscript revision.

## Portable input mapping

- The top-level `inputs/` namespace replaces the historical workstation project root. Logical keys use forward slashes. The same suffix identifies the file under the staged copy. R12/pins.json uses paths relative to that namespace. S5 also consumes staged `R14/evidence/` keys.
- Live maps contain 397 entries in R11A, 30 in R12, 39 in R13, 65 in R14 and 258 in R15. An entry may recur across studies. The coordinate maps for U0 and U1 each bind 84 phase identities to saved traces.
- The 16 phase and whole-graph qualification records retain their original values except for path translation. Eight COMPLETE.json records carry updated qualification hashes. The historical records describe a larger research archive. In particular, 468 U2–U7 phase references are provenance identifiers only. No supported command requires those missing historical traces. The outer manifest is authoritative for shipped files.
- S11 compares independent staged and distribution-side files with the pinned digest. S12 reads local inventories for the selected inputs. Neither workflow needs the original machine.
- The qualification.py file in inputs is a pinned source record for S2. It depends on historical modules that are not required or supplied for execution. Do not run that file as an entry point. Optional historical HDF readers in the validator are outside the tested workflows. No h5py installation is required for the documented route.
- Retained copies of common modules are intentional. The isolated generic simulator and the staged study inputs each validate their own relative files. The two U1 trace locations support a cross-copy check.

## Interpretation

An independent validator checks feasibility given the input graphs. Exact search is conditional on the charges and payloads. The original generic replay, selected clocked replays, integer checks, and formal verification are distinct. No formal verification of this Python source or hardware timing is claimed. S6 checks numerical frontiers and SVG marker data, without testing Word image identity.
