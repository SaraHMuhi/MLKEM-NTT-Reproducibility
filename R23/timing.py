"""Clocked U1 registered-memory profile. Use python -I -B timing.py from R23."""

import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Enable assertions")
home = Path(__file__).resolve().parent
root = home.parent
pkg = root / "R16/package"
ref = pkg / "reference"
result = home / "results"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(p):
    return list(csv.DictReader(p.open(encoding="utf-8-sig")))


def write(p, fields, values):
    with p.open("x", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(fields.split())
        w.writerows(values)


def read(p):
    return json.loads(p.read_text())


def pin(folder):
    return {s[66:]: s[:64] for s in (folder / "SHA256SUMS.txt").read_text().splitlines()}


assert digest(root / "R15/reference.py") == pin(root / "R15")["reference.py"]
for k, h in pin(pkg).items():
    if k.startswith(("data/", "src/", "reference/U1", "reference/configs")):
        assert digest(pkg / k) == h
sys.path[:0] = [str(pkg / "src"), str(root / "R15")]
from Independent_Validator import validate
from reference import reference


def load(p):
    with gzip.open(p) as fp:
        return json.load(fp)


def convert(g):
    # One 32-bit P request occupies both 16-bit ports, wide products issue two limbs.
    a = g["arch"]
    assert a == read(pkg / "data/configurations.json")["U1"]
    a["MemoryReadLatency"] = a["ConstantReadLatency"] = 2
    wide = any(r["Kind"] == 4 and r["Context"] == 2 for r in g["descriptors"].values())
    if wide:
        a["ConstantPorts"] = 1
    nodes = {}
    parents = {}
    mapping = {0: 0}
    splits = 0

    def emit(r, pp):
        n = len(nodes) + 1
        nodes[n] = r
        parents[n] = pp
        return n

    for key, r in g["descriptors"].items():
        pp = [mapping[i] for i in g["parents"][key]]
        for field in ("Source1", "Source2"):
            r[field] = mapping[r[field]]
        if r["Kind"] in [1, 4]:
            r["Duration"] = 2
        if wide and r["Kind"] == 3 and r["Source2"] and nodes[r["Source2"]]["Kind"] == 4:
            assert not r["NormJob"]
            low = emit(r.copy(), pp)
            high = emit(r.copy(), pp)
            i = emit(dict(r, Kind=5, Duration=1, II=1, Source1=low, Source2=high), [low, high])
            splits += 1
        else:
            i = emit(r, pp)
        mapping[int(key)] = i
    if wide:
        assert splits == 128
        g["ledger"]["Mul"] += 128
        g["ledger"]["Add"] += 128
    g.update(
        descriptors=nodes,
        parents=parents,
        edges=[(p, i) for i, pp in parents.items() for p in pp],
        final=mapping[g["final"]],
    )
    return g


def run(name, p, expected=None):
    t = load(p)
    g = t["graph"]
    if expected:
        assert hashlib.sha256(json.dumps(g, separators=(",", ":")).encode()).hexdigest() == expected
    g = convert(g)
    ev = [dict(g["descriptors"][e["ID"]], **e) for e in reference(g)]
    total = max(e["Finish"] for e in ev)
    v = validate(g, ev, total)
    assert not v["issues"], v["issues"][:3]
    assert all(
        e["Start"] + (e["Duration"] if e["Kind"] in (5, 6) else e["II"]) <= total
        for e in ev
        if e["Kind"] in (1, 2, 3, 4, 5, 6, 7, 13)
    )
    with gzip.open(result / "traces" / (name + ".json.gz"), "xt", compresslevel=2) as f:
        json.dump(
            dict(graph=g, events=ev, checks=v["checks"], clocks=total), f, separators=(",", ":")
        )
    return [name, total, len(ev), digest(p)]


if __name__ == "__main__":
    (result / "traces").mkdir(parents=True)
    cases = {}
    for x in rows(ref / "U1-phases.csv"):
        if x["scope"] == "optimized":
            h = x["graph_sha256"]
            cases[h] = (root / "R16/regenerated/traces" / ("U1-" + h + ".json.gz"), h)
    for k in ("lazy", "reciprocal"):
        p = root / "R14/evidence" / ("U1-" + k + ".json.gz")
        assert digest(p) == pin(root / "R14")["evidence/" + p.name]
        cases[k] = (p, None)
    for x in rows(root / "R22/run/stages.csv"):
        if x["unit"] == "U1":
            key = x["token"] + x["stage"]
            p = root / "R22/run/traces" / ("U1-" + key + ".json.gz")
            assert digest(p) == digest(root / "R22/Final_R22/run/traces" / p.name)
            cases[key] = (p, None)
    print("Distinct graph count", len(cases), flush=True)
    records = []
    for k, (p, h) in cases.items():
        records.append(run(k, p, h))
        if len(records) % 20 == 0:
            print("Validated", len(records), flush=True)
    write(result / "clocks.csv", "key clocks events input_sha256", records)
    print("PASS", len(records), sum(x[2] for x in records))
