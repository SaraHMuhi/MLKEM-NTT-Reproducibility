"""S1 prefix regression over the generic inputs and exact-cost solver."""

import csv
import gzip
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
reference_dir = root / "R16/package/reference"
sys.path[:0] = [str(root / "R16/package/src"), str(root / "R11A/tests")]
from regression import regress
from selection import solve

if not __debug__:
    raise RuntimeError("Assertions must be enabled")
for unit, config in json.loads((reference_dir / "configs.json").read_text()).items():
    atlas = json.loads((reference_dir / (unit + "-atlas.json")).read_text())
    with (reference_dir / (unit + "-phases.csv")).open(newline="") as fp:
        costs = {
            x["key"]: int(x["cycles"]) for x in csv.DictReader(fp) if x["scope"] == "optimized"
        }
    with gzip.open(reference_dir / (unit + "-search.json.gz")) as fp:
        certificate = json.load(fp)
    evidence = regress(atlas, costs, config["base"], certificate, solve, unit)
    with (root / (unit + "-regression.json")).open("x") as f:
        json.dump(evidence, f, indent=2, sort_keys=True)
    print(unit, "PASS")
