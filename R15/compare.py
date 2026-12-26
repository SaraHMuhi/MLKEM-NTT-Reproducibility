"""Compare scheduler traces against independently scheduled reference graphs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import gzip
import hashlib
import json

from reference import reference
from timing import F, S, evidence_dir, load, read, sha, table

assert (
    sha(evidence_dir.parent / "reference.py")
    == "72a9c4ad3156d2c052d87ad54e4755a4794ab08fd0b4c559345d8a72b80da379"
)
out = []
samples = []
for u in ["U0", "U1"]:
    A = read(S + u + "/Transition_Atlas.json")
    E = {(r["From"], r["Token"]): r for r in A["Transitions"]}
    j = read(F + u + "/Phase_Qualification.json")["PhaseClasses"]
    panel = {}
    for w in ["PPPPPPL", "PPPPPLP", "PPPPPPP", "LPPPPPP"]:
        state = A["Initial"]
        keys = [A["EntryKey"]]
        for t in w:
            e = E[state, t]
            keys.append(e["PhaseKey"])
            state = e["To"]
        keys.append(A["Terminals"][state])
        for h, k in enumerate(keys):
            panel.setdefault(j[k]["TimingKey"], []).append(w + "/" + str(h))
    for t, g, ev, s, conv in load(u):
        ref = reference(g)
        code = lambda r: [r[k] for k in ("ID", "Start", "Finish", "Resource")]
        pairs = list(zip(ev, ref))
        diff = sum(code(a) != code(b) for a, b in pairs)
        assert len(ev) == len(ref) == len(g["descriptors"])
        sample = t in panel or len(t) < 20
        if sample:
            with gzip.open(
                evidence_dir / "traces" / (u + "-" + t + ".csv.gz"), "xt", newline=""
            ) as f:
                wr = csv.writer(f)
                wr.writerow(
                    [
                        "id",
                        "kind",
                        "parents",
                        "start",
                        "finish",
                        "resource",
                        "ref_start",
                        "ref_finish",
                        "ref_resource",
                    ]
                )
                for a, b in pairs:
                    wr.writerow(
                        [
                            a["ID"],
                            a["Kind"],
                            " ".join(map(str, g["parents"][a["ID"]])),
                            *code(a)[1:],
                            *code(b)[1:],
                        ]
                    )
        digest = lambda vals: hashlib.sha256(
            json.dumps([code(x) for x in vals], separators=(",", ":")).encode()
        ).hexdigest()
        out.append(
            dict(
                unit=u,
                key=t,
                paths=" ".join(panel.get(t, [])),
                nodes=len(ev),
                cycles=s["Cycles"],
                ref_cycles=max(x["Finish"] for x in ref),
                different=diff,
                saved=digest(ev),
                reference=digest(ref),
            )
        )
    print(u, len(out), sum(r["nodes"] for r in out), sum(r["different"] for r in out), flush=True)
table("comparison.csv", out)
assert not any(r["different"] or r["cycles"] != r["ref_cycles"] for r in out)
print("PASS")
