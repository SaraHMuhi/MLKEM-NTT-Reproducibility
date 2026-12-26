"""Join previously verified arithmetic, layout, graph and witness evidence.
Run from staged work with python -I -B R24/coverage.py NEW_DIRECTORY RELEASE_INPUTS.
No scientific module is imported and no search, schedule or vector is rerun.
"""

import csv
import gzip
import hashlib
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

assert __debug__
out = Path(sys.argv[1])
out.mkdir()


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def rows(p):
    return list(csv.DictReader(p.open(encoding="utf-8-sig")))


def save(name, x):
    (out / name).write_text(json.dumps(x, indent=2, sort_keys=True), encoding="utf8")


def table(name, cols, x):
    with (out / name).open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols.split())
        w.writerows(x)


inputs = {}


def pin(root, key):
    p = Path(root) / key
    h = {
        l[66:]: l[:64]
        for l in (Path(root) / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines()
    }[key]
    assert sha(p) == h, p
    inputs[p.as_posix()] = h
    return p


copy = Path("../../copy")
release_inputs = Path(sys.argv[2]).resolve(strict=True)
if release_inputs == copy.resolve():
    raise ValueError(
        "Supply the original distribution inputs directory, separate from the staged copy."
    )
archive = read(Path("R11A/inputs.json"))


def frozen(p):
    relative = p.relative_to(copy)
    key = (Path("inputs") / relative).as_posix()
    original = release_inputs / relative
    assert original.resolve().is_relative_to(release_inputs)
    assert p.resolve().is_relative_to(copy.resolve()) and not original.samefile(p)
    assert sha(p) == archive[key] == sha(original), p
    inputs[key] = archive[key]
    return p


R = next(copy.glob("results/paper1_stage_sliced_fullspace*"))
F = next(copy.glob("results/paper1_boundary_certified_fullspace*"))


def src(k):
    return pin("R16/package", "reference/" + k)


s2 = rows(pin("R12", "evidence/check/classes.csv"))
sites = {(v["site"], v["token"], v["arm"], int(v["lo"]), int(v["hi"])): v for v in s2}
assert len(sites) == 119
contracts = {
    (v["token"], int(v["lo"]), int(v["hi"])): set(map(int, v["stages"].split()))
    for v in rows(pin("R13", "evidence/contracts.csv"))
}
witness = rows(pin("R13", "evidence/witnesses.csv"))
domains = {(int(v["lo"]), int(v["hi"])): v for v in rows(pin("R14", "evidence/domains.csv"))}
tw = rows(pin("R13", "evidence/twiddles.csv"))
encoded = rows(frozen(R / "Frozen_Encoded_Words.csv"))
val = read(frozen(R / "Layout_Validation.json"))
catalog = read(frozen(R / "Layout_Catalog.json"))
assert val["PASS"] and sha(R / "Layout_Catalog.json") == val["ImageCatalogSHA256"]
assert sha(frozen(R / "Images.bin")) == val["ImageBlobSHA256"]
assert len(encoded) == 381 and len(tw) == 127
lookup = {(x["Family"], int(x["FIPSIndex"])): int(x["FrozenUnsignedWord"]) for x in encoded}
for v in tw:
    for family, key in [("plantard", "P"), ("barrett", "zeta"), ("kred", "K")]:
        assert lookup[family, int(v["index"])] == int(v[key])
tokens = ("P", "B0", "L", "C", "K")
family = {"P": "P", "B0": "B", "L": "B", "C": "B", "K": "K"}
pattern_counts = Counter(
    "".join(family[t] for t in word) for word in itertools.product(tokens, repeat=7)
)
assert set(pattern_counts) == set(catalog) and len(catalog) == 2187
for pat, n in pattern_counts.items():
    assert n == 3 ** pat.count("B") and catalog[pat]["PublicLookups"] == 896
table(
    "family_coverage.csv",
    "pattern words packed_bits",
    [(k, n, catalog[k]["ImageBits"]) for k, n in sorted(pattern_counts.items())],
)
print("Layout join passed", flush=True)


def flow(g, h, token, requires):
    nodes = {int(i): r for i, r in g["descriptors"].items()}
    assert all(r["Stage"] == h for r in nodes.values())
    writes = [r for r in nodes.values() if r["Kind"] == 2]
    assert sorted(r["Address"] for r in writes) == list(range(256))
    assert sorted(r["Address"] for r in nodes.values() if r["Kind"] == 1) == list(range(256))
    if h in (0, 8):
        for w in writes:
            norm = nodes[w["Source1"]]
            assert norm["Semantic"] == 4
            rd = nodes[norm["Source1"]]
            assert rd["Kind"] == 1 and rd["Address"] == w["Address"]
        return
    assert sum(r["Kind"] == 4 for r in nodes.values()) == 128
    length = 128 >> (h - 1)
    n = 1 << (h - 1)
    for w in writes:
        dest = w["Address"]
        block, off = divmod(dest, 2 * length)
        a = 2 * length * block + off % length
        b = a + length
        arm = 1 + (off >= length)
        r = nodes[w["Source1"]]
        if token == "P":
            assert w["SourceIndex"] == arm
        else:
            assert r["Semantic"] == 4 and r["SourceIndex"] == arm
            r = nodes[r["Source1"]]
        assert r["Semantic"] == 3
        prod = nodes[r["Source2"]]
        assert prod["Semantic"] == 5
        z = nodes[prod["Source2"]]
        assert (
            z["Kind"] == 4
            and z["Address"] == n + block - 1
            and z["Context"] == {"B": 1, "P": 2, "K": 3}[family[token]]
        )
        for idx, target in ((r["Source1"], a), (prod["Source1"], b)):
            rd = nodes[idx]
            if requires:
                assert rd["Semantic"] == 4
                rd = nodes[rd["Source1"]]
            assert rd["Kind"] == 1 and rd["Address"] == target


def measure(u):
    at = read(src(u + "-atlas.json"))
    ph = {r["key"]: r for r in rows(src(u + "-phases.csv")) if r["scope"] == "optimized"}
    assert len(ph) == 261
    seen = set()
    used = set()
    reached = defaultdict(set)
    ends = set()
    evidence = {}

    def site(kind, t, arm, interval):
        key = (kind, t, arm, *interval)
        seen.add(key)
        v = sites[key]
        return (int(v["minimum"]), int(v["maximum"])), v["rule"]

    def register(key, h, t="-", needs=False):
        row = ph[key]
        assert int(row["phase"]) == h
        used.add(key)
        digest = row["graph_sha256"]
        label = (h, family.get(t, "-"), needs, t == "P")
        if digest in evidence:
            assert evidence[digest] == label
            return
        p = Path("R16/regenerated/traces") / (u + "-" + digest + ".json.gz")
        with gzip.open(p) as fp:
            g = json.load(fp)["graph"]
        assert hashlib.sha256(json.dumps(g, separators=(",", ":")).encode()).hexdigest() == digest
        flow(g, h, t, needs)
        evidence[digest] = label

    assert site("entry", "ENTRY", "", (-6658, 6657))[0] == (0, 3328)
    register(at["EntryKey"], 0)
    edges = {(x["From"], x["Token"]): x for x in at["Transitions"]}
    assert len(edges) == len(at["Transitions"]) == 760
    counts = {at["Initial"]: 1}
    visited = set()
    for h in range(1, 8):
        nxt = Counter()
        for prev, count in counts.items():
            s, last, lo, hi, mask = at["States"][prev]
            assert s == h - 1
            for t in tokens:
                edge = edges[prev, t]
                visited.add((prev, t))
                assert edge["Phase"] == h
                inp, rule = site("boundary", t, "", (lo, hi)) if h > 1 else ((lo, hi), "identity")
                reached[t, *inp].add(h)
                assert h in contracts[t, *inp]
                mn, mx = (-1664, 1664) if t == "P" else (0, 3328)
                a, _ = site("store", t, "A", (inp[0] + mn, inp[1] + mx))
                b, _ = site("store", t, "B", (inp[0] - mx, inp[1] - mn))
                dest = edge["To"]
                assert at["States"][dest] == [
                    h,
                    t,
                    min(a[0], b[0]),
                    max(a[1], b[1]),
                    mask | {"P": 1, "B": 2, "K": 4}[family[t]],
                ], (prev, t, dest, a, b)
                register(edge["PhaseKey"], h, t, rule != "identity")
                nxt[dest] += count
        counts = nxt
        assert sum(counts.values()) == 5**h
    assert set(counts) == set(at["Terminals"]) and len(counts) == 45 and set(edges) == visited
    for k, count in counts.items():
        iv = tuple(at["States"][k][2:4])
        ends.add(iv)
        assert site("exit", "EXIT", "", iv)[0] == (0, 3328)
        assert int(domains[iv]["cases"]) == iv[1] - iv[0] + 1
        register(at["Terminals"][k], 8)
    assert set(sites) == seen and set(domains) == ends and contracts == reached and set(ph) == used
    records = read(frozen(F / u / "Whole_Graph_Qualification.json"))
    sub = [v for v in witness if v["unit"] == u]
    assert len(sub) == len(records)
    for v in sub:
        x = records[v["id"]]
        num = x["Numerical"]
        assert (
            num["PASS"] and x["Policy"] == v["policy"].split() and num["FinalSHA256"] == v["digest"]
        )
        assert num["Polynomials"] == 524 and num["ExactStageStoreValues"] == 939008
        assert len(x["Drains"]) == 9 and all(
            t["LiveOwnersAtBoundary"] == 0 and t["LatestReservationEnd"] <= t["Finish"]
            for t in x["Drains"]
        )
    save(u + ".json", dict(graphs=evidence, terminal_word_counts=counts))
    return [
        u,
        len(visited),
        len(counts),
        sum(counts.values()),
        len(seen),
        len(reached),
        len(ends),
        len(used),
        len(evidence),
        sum(1 <= v[0] <= 7 for v in evidence.values()),
        len(records),
    ]


res = []
for i in range(8):
    row = measure("U" + str(i))
    print(row, flush=True)
    res.append(row)
table(
    "coverage.csv",
    "unit edges terminal_keys words normalization_classes kernel_intervals exit_intervals semantic_classes distinct_graphs stage_graphs witnesses",
    res,
)
save("pins.json", inputs)
print(
    "PASS",
    len(inputs),
    "pins",
    sum(x[-1] for x in res),
    "witness records",
    len({v["policy"] for v in witness}),
    "distinct words",
)
