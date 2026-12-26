"""Check the frozen reference against new timing traces without fitting."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collections
import csv
import gzip
import hashlib
import json

from reference import reference
from timing import evidence_dir, load, perturb, sha, table

assert (
    sha(evidence_dir.parent / "reference.py")
    == "72a9c4ad3156d2c052d87ad54e4755a4794ab08fd0b4c559345d8a72b80da379"
)
pending_cases = collections.defaultdict(list)
for r in csv.DictReader(open(evidence_dir / "timings.csv")):
    pending_cases[r["unit"], r["key"]].append(r)
out = []
for u in ["U0", "U1"]:
    for t, g, _, _, c in load(u):
        for r in pending_cases[u, t]:
            mode = r["mode"]
            m, delta = perturb(g, mode, c)
            assert delta == int(r["extra_service"])
            ans = reference(m)
            ev = [[x["Start"], x["Finish"], x["Resource"]] for x in ans]
            raw = gzip.open(evidence_dir / "events" / (u + "-" + mode + "-" + t + ".gz")).read()
            assert hashlib.sha256(raw).hexdigest() == r["event_sha256"]
            x = json.loads(raw)
            assert len(x) == len(ev)
            diff = sum(a != b for a, b in zip(x, ev))
            out.append(
                dict(
                    unit=u,
                    key=t,
                    mode=mode,
                    nodes=len(x),
                    different=diff,
                    primary=int(r["cycles"]),
                    reference=max(v[1] for v in ev),
                )
            )
    print(u, len(out), sum(x["different"] for x in out), flush=True)
table("holdout.csv", out)
assert len(out) == sum(map(len, pending_cases.values())) and all(
    x["different"] == 0 and x["primary"] == x["reference"] for x in out
)
print("PASS", len(out), sum(x["nodes"] for x in out))
