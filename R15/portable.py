"""Portable representative comparison. Python 3.11 standard library, no project tree."""

import csv
import gzip
import json
from pathlib import Path

from reference import reference

d = Path(__file__).resolve().parent / "evidence"
for r in csv.DictReader((d / "comparison.csv").open()):
    if not r["paths"] and r["key"] not in ("lazy", "reciprocal"):
        continue
    p = d / "inputs" / (r["unit"] + "-" + r["key"] + ".json.gz")
    with gzip.open(p) as fp:
        artifact = json.load(fp)
    events = reference(artifact["graph"])
    actual = [[x["ID"], x["Start"], x["Finish"], x["Resource"]] for x in events]
    if actual != artifact["primary"]:
        raise RuntimeError(str(p))
    print(r["unit"], r["paths"] or r["key"], len(events), max(x[2] for x in actual))
