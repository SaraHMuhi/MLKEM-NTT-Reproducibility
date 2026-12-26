"""Run from the staged working directory with python -I -B R25/summarize.py."""

import csv
import gzip
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

out = Path("R25")
pins = {}


def load(root, names):
    root = Path(root)
    manifest = (root / "SHA256SUMS.txt").read_text(encoding="utf-8-sig")
    hashes = {s[66:]: s[:64] for s in manifest.splitlines()}
    for name in names:
        p = root / name
        assert sha256(p.read_bytes()).hexdigest() == hashes[name]
        pins[p] = hashes[name]


def rows(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(name, data):
    with (out / name).open("w", newline="") as f:
        w = csv.DictWriter(f, list(data[0]))
        w.writeheader()
        w.writerows(data)


load(
    "R15",
    ["evidence/" + s for s in ["architectures.json", "fixed.csv", "ties.csv", "selections.csv"]],
)
load("R17", ["results/coordinates.csv"])
load("R22/Final_R22", ["all_allowances.csv"])
load("R23/Final_R23", ["results/winners.csv"])
units = ["U0", "U5", "U6", "U7"]
paths = ["reference/" + u + ".csv.gz" for u in units]
load("R16/package", paths)
streams = [gzip.open(Path("R16/package") / p, "rt") for p in paths]
counts = defaultdict(Counter)
for group in zip(*(csv.DictReader(f) for f in streams), strict=True):
    ref = group[0]
    for u, r in zip(units[1:], group[1:]):
        assert (ref["id"], ref["policy"]) == (r["id"], r["policy"])
        counts[u, "K" in ref["policy"]][int(r["cycles"]) - int(ref["cycles"])] += 1
for f in streams:
    f.close()
differences = []
for (u, k), c in counts.items():
    assert sum(c.values()) == (61741 if k else 16384)
    if not k:
        assert max(map(abs, c)) <= int(u == "U7")
    differences.append(
        dict(
            unit=u,
            has_K=k,
            total=sum(c.values()),
            unchanged=c[0],
            faster=sum(v for d, v in c.items() if d < 0),
            slower=sum(v for d, v in c.items() if d > 0),
            min_delta=min(c),
            max_delta=max(c),
        )
    )
save("variants.csv", differences)
ev = Path("R15/evidence")
arch = json.loads((ev / "architectures.json").read_text())
selections = rows(ev / "selections.csv")


def key(r):
    return r["test"], r["exit"], r["allowance"]


index = {key(r): r for r in selections}
assert len(selections) == len(index) == 232
ties = defaultdict(list)
for r in rows(ev / "ties.csv"):
    ties[key(r), r["scope"]].append(r)
groups = defaultdict(list)
for r in selections:
    assert int(r["cap"]) == arch[r["test"]]["base"] + int(r["allowance"])
    for s in ["winner", "pure", "mixed"]:
        a = ties[key(r), s]
        assert len(a) == int(r[s + "_pairs"]) and len(set(x["policy"] for x in a)) == int(
            r[s + "_word_ties"]
        )
        assert all(x["cycles"] == r[s + "_cycles"] and int(x["bits"]) <= int(r["cap"]) for x in a)
        first = min(a, key=lambda x: (int(x["bits"]), x["id"], x["layout"]))
        assert (first["policy"], first["layout"], first["bits"]) == (
            r[s],
            r[s + "_layout"],
            r[s + "_bits"],
        )
    d = int(r["pure_cycles"]) - int(r["mixed_cycles"])
    assert d == int(r["mixed_gain"]) and d != 0
    assert r["winner"] == r["mixed" if d > 0 else "pure"]
    if r["allowance"] == "2048":
        assert r["words"] == r["pairs"] == "2188"
    r["pct"] = format(100 * d / int(r["pure_cycles"]), ".6f")
    groups[r["exit"], r["allowance"]].append(r)
save("margins.csv", selections)
summary = []
for (e, b), a in sorted(groups.items()):
    assert {r["test"] for r in a} == set(arch)
    ds = [int(r["mixed_gain"]) for r in a]
    ps = [100 * d / int(r["pure_cycles"]) for d, r in zip(ds, a)]
    summary.append(
        dict(
            exit=e,
            bits=b,
            min_d=min(ds),
            max_d=max(ds),
            min_pct=f"{min(ps):.3f}",
            max_pct=f"{max(ps):.3f}",
            word_ties=sum(int(r["winner_word_ties"]) > 1 for r in a),
            pair_ties=sum(int(r["winner_pairs"]) > 1 for r in a),
            representatives=str(dict(Counter(r["winner"] for r in a))),
        )
    )
save("summary.csv", summary)
coordinates = rows("R17/results/coordinates.csv")
for i in range(8):
    a = [r for r in coordinates if r["unit"] == "U" + str(i)]
    for b in (2048, 4096, 6144, 8192):
        r = index["U%d_base" % i, "0", str(b)]
        p = min((x for x in a if int(x["additional_bits"]) <= b), key=lambda x: int(x["cycles"]))
        assert (p["cycles"], p["word"], p["bits"]) == (
            r["winner_cycles"],
            r["winner"],
            r["winner_bits"],
        )
save("steps.csv", coordinates)
control = rows("R22/Final_R22/all_allowances.csv")
assert len(control) == 64
for x in control:
    r = index[x["unit"] + "_base", str(int(x["exit"] != "Generic")), x["additional_bits"]]
    assert (x["cap"], x["A_word"], x["A_cycles"]) == (r["cap"], r["winner"], r["winner_cycles"])
    assert int(x["M_minus_A"]) == int(x["M_cycles"]) - int(x["A_cycles"])
save("control.csv", control)
save("clocked.csv", rows("R23/Final_R23/results/winners.csv"))
save("fixed.csv", rows(ev / "fixed.csv"))
save("ties.csv", rows(ev / "ties.csv"))
(out / "architectures.json").write_bytes((ev / "architectures.json").read_bytes())
for p, h in pins.items():
    assert sha256(p.read_bytes()).hexdigest() == h
(out / "inputs.sha256").write_text("".join(h + "  " + p.as_posix() + "\n" for p, h in pins.items()))
print(
    "Verified",
    len(pins),
    "inputs,",
    len(index),
    "settings x exit x budget cells,",
    len(control),
    "control matches, 32 frontier matches.",
)
