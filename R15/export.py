"""Extract portable timing inputs and expected traces for independent comparison."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gzip
import json

from timing import evidence_dir, load

out = evidence_dir / "inputs"
out.mkdir()
for u in ("U0", "U1"):
    for t, g, ev, s, flag in load(u):
        with gzip.open(out / (u + "-" + t + ".json.gz"), "xt", compresslevel=3) as fp:
            json.dump(
                dict(
                    graph=g,
                    primary=[[v["ID"], v["Start"], v["Finish"], v["Resource"]] for v in ev],
                    converter=flag,
                ),
                fp,
                separators=(",", ":"),
            )
print("Exported", len(list(out.glob("*"))))
