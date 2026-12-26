"""R1.2 functional checks of the copied normalizers. No scheduling or policy optimization."""

import os
import sys
from pathlib import Path

python_dir = Path(sys.executable).parent
dlls = os.add_dll_directory(str(python_dir / "Library/bin"))
import collections
import csv
import datetime
import hashlib
import json

if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site):
    raise SystemExit("Use -I -B -S")
input_root = Path(sys.argv[1]).resolve()
K = Path(__file__).resolve().parents[1]
out = Path(sys.argv[2]).resolve()
out.mkdir()


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save(n, x):
    with (out / n).open("x", encoding="utf8") as f:
        json.dump(x, f, indent=2, sort_keys=True)


def table(n, rows):
    with (out / n).open("x", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


evidence_dir = input_root / "results/paper1_signed_shift_fullspace_v1_20261107T135641654729Z"
F = input_root / "results/paper1_boundary_certified_fullspace_v1_20261108T071200333739Z"
paths = [
    "metrics/certified_optimization_pilot_v1r2/model.py",
    "proposed/paper1_strong_store_baselines_v1/store_baselines.py",
    "proposed/paper1_identity_store_bypass_v1/identity_graph.py",
    "proposed/paper1_boundary_conversion_pilot_v1/boundary_model.py",
    "results/scientific_validation_closure_v2_20261031T012134000/Numerical_Executor.py",
    "proposed/paper1_boundary_certified_fullspace_v1/qualification.py",
]
units = ["U" + str(i) for i in range(8)]
files = [input_root / p for p in paths] + [
    p
    for u in units
    for p in (
        evidence_dir / u / "Transition_Atlas.json",
        evidence_dir / u / "Phase_Registry.json",
        F / u / "Phase_Qualification.json",
    )
]
pins = read(K / "pins.json")


def hashes():
    return {p.relative_to(input_root).as_posix(): sha(p) for p in files}


assert hashes() == pins
save("before.json", hashes())
sys.path.extend(
    [str(python_dir / "Lib/site-packages")] + [str((input_root / p).parent) for p in paths]
)
import boundary_model as conv
import identity_graph
import model
import Numerical_Executor as executor
import numpy as np
import store_baselines as store

mods = [model, store, identity_graph, conv, executor]
assert [Path(m.__file__).resolve() for m in mods] == files[:5]
save(
    "environment.json",
    dict(
        python=sys.version,
        numpy=np.__version__,
        modules=[m.__name__ for m in mods + [np]],
        started=str(datetime.datetime.now()),
    ),
)
Q = 3329
canonical = (0, 3328)
lazy = (0, 3355)
plant = (-426112, 426112)
T = {"P": plant, "B0": lazy, "L": lazy, "C": canonical, "K": canonical}


def norm(I, target):
    l, h = I
    if target[0] <= l <= h <= target[1]:
        return I
    return (0, max(3328, min(h, target[1])))


def slots(I, t):
    l, h = I
    return 0 if t[0] <= l <= h <= t[1] else max((max(0, -l) + 3328) // 3329, max(0, h) // 3329)


def getstate(s):
    depth, t, l, h, m = s.split("|")
    return int(depth), t, (int(l), int(h)), int(m)


classes = {}
contexts = []
proof = {}
coverage = []


def test(place, token, arm, I, target, raw, prev=""):
    k = slots(I, target)
    boundary = place == "boundary" and prev == "P" and token in ("L", "B0")
    directional = place == "store" and token == "L"
    variant = "identity" if not k else "generic"
    if directional:
        variant = "directional-" + arm
    if boundary:
        variant = "short" if I[0] >= -Q and I[1] <= 2 * Q - 1 else "wide"
    key = (place, token, arm, I, target, variant)
    if key in classes:
        assert raw == classes[key][1], key
        return
    desc = model.descriptor(I, target, quotient=boundary, lazy=directional)
    if directional:
        desc = store.store_descriptor(desc, arm, "SIGN_SHIFT")
    assert model.plain(desc) == raw, (key, raw, model.plain(desc))
    assert tuple(desc.OutputDomain) == norm(I, target)
    z = np.arange(I[0], I[1] + 1, dtype=np.int64)
    if directional:
        result = store.correct(z, arm, "SIGN_SHIFT")
        reference = np.array(
            [int(v) - Q if v > 3355 else int(v) + Q if v < 0 else int(v) for v in z]
        )
        assert desc.K == 1 and desc.Cost.Slots == 1
        assert tuple(I) in (
            [(0, 6656), (0, 6683)] if arm == "A" else [(-3328, 3328), (-3328, 3355)]
        )
        testmask = 3355 - z if arm == "A" else z
        assert testmask.min() >= -8192 and testmask.max() < 8192
    else:
        reference = np.array(
            [v if target[0] <= v <= target[1] else v % Q for v in range(I[0], I[1] + 1)],
            dtype=np.int64,
        )
        result, _ = executor.normal(z, desc)
        assert desc.K == k
        if boundary:
            new = conv.transform_descriptor(desc)
            assert (
                new.Variant == {"short": conv.SHORT, "wide": conv.WIDE}[variant]
                and new.Cost.Slots == 1
            )
            assert np.array_equal(result, reference)
            result = conv.boundary_kernel(z, new.Variant)
            if variant == "wide":
                assert np.array_equal((20159 * z + 1343) >> 26, z // Q)
                assert (20159 * z + 1343).min() >= -(2**29) and (20159 * z + 1343).max() < 2**29
            else:
                assert all(a.min() >= -8192 and a.max() < 8192 for a in (z, 3355 - z))
            proof[I] = variant
        elif place == "boundary":
            assert conv.transform_descriptor(desc) is desc
    assert np.array_equal(result, reference), key
    assert np.all((result - z) % Q == 0) and result.min() >= target[0] and result.max() <= target[1]
    assert desc.OutputDomain[0] <= result.min() <= result.max() <= desc.OutputDomain[1]
    bypass = place in ("store", "boundary") and identity_graph.bypassable(desc, 20)
    assert bypass == (variant == "identity" and place in ("store", "boundary"))
    row = dict(
        site=place,
        token=token,
        arm=arm,
        lo=I[0],
        hi=I[1],
        target_lo=target[0],
        target_hi=target[1],
        rule=variant,
        generic_k=slots(I, target),
        charged_slots=int(desc.Cost.Slots),
        eligible_bypass=bool(bypass),
        cases=len(z),
        first=int(result[0]),
        last=int(result[-1]),
        minimum=int(result.min()),
        maximum=int(result.max()),
        output_sha256=hashlib.sha256(result.astype("<i8").tobytes()).hexdigest(),
    )
    classes[key] = (row, raw)


for u in units:
    graph = read(evidence_dir / u / "Transition_Atlas.json")
    reg = read(evidence_dir / u / "Phase_Registry.json")
    qualified = read(F / u / "Phase_Qualification.json")
    assert qualified["PASS"] and set(reg) == set(qualified["PhaseClasses"])

    def comp(k):
        return reg[k]["Component"]

    test("entry", "ENTRY", "", (-6658, 6657), canonical, comp(graph["EntryKey"]))
    root = graph["Initial"]
    assert root == "0|ENTRY|0|3328|0"
    depth = {root: 1}
    prefix = {root: ()}
    edges = graph["Transitions"]
    assert len({(e["From"], e["Token"]) for e in edges}) == len(edges)
    for s in range(1, 8):
        nxt = collections.Counter()
        newprefix = {}
        layer = [e for e in edges if e["Phase"] == s]
        assert {(e["From"], e["Token"]) for e in layer} == {(k, t) for k in depth for t in T}
        for e in layer:
            src = e["From"]
            dst = e["To"]
            t = e["Token"]
            item = comp(e["PhaseKey"])
            stage, prev, I, m = getstate(src)
            assert s == stage + 1 and item["Policy"] == t
            target = T[t]
            d = norm(I, target)
            if s > 1:
                test("boundary", t, "", I, target, item["Boundary"], prev)
            else:
                assert not item["Boundary"]
            assert list(d) == item["Operand"]["OutputDomain"]
            l, h = d
            aa, bb = (-1664, 1664) if t == "P" else (0, 3328)
            arms = [(l + aa, h + bb), (l - bb, h - aa)]
            for arm, v in zip("AB", arms):
                test("store", t, arm, v, target, item["Store" + arm])
            v, w = [norm(v, target) for v in arms]
            stored = (min(v[0], w[0]), max(v[1], w[1]))
            assert getstate(dst) == (s, t, stored, m | {"P": 1, "K": 4}.get(t, 2))
            assert tuple(item["StoredDomain"]) == stored
            nxt[dst] += depth[src]
            newprefix.setdefault(dst, prefix[src] + (t,))
            if u == "U0":
                contexts.append(
                    dict(
                        stage=s,
                        source=src,
                        token=t,
                        destination=dst,
                        example=" ".join(prefix[src] + (t,)),
                        prefix_count=depth[src],
                        phase=e["PhaseKey"],
                    )
                )
        depth, prefix = nxt, newprefix
        assert sum(depth.values()) == 5**s
    assert set(depth) == set(graph["Terminals"])
    for st, k in graph["Terminals"].items():
        _, prev, I, _ = getstate(st)
        test("exit", "EXIT", "", I, canonical, comp(k))
    archive = {tuple(v["Input"]): v for v in qualified["ExactConversionDomains"]}
    assert len(archive) == len(proof) == 11
    for I, variant in proof.items():
        a = archive[I]
        assert (
            a["Variant"] == {"short": conv.SHORT, "wide": conv.WIDE}[variant]
            and a["Cases"] == I[1] - I[0] + 1
            and a["ExactFrozenRepresentatives"]
        )
    coverage.append(
        dict(
            architecture=u,
            edges=len(edges),
            terminal_keys=len(depth),
            words=sum(depth.values()),
            classes=len(classes),
            phase_classes=len(reg),
            distinct_converters=len(archive),
        )
    )
    print(coverage[-1])
rows = [a for a, b in classes.values()]
table("classes.csv", rows)
table("edges.csv", contexts)
table("coverage.csv", coverage)
domains = []
for I, v in sorted(proof.items()):
    cases = [
        x
        for x in contexts
        if getstate(x["source"])[1] == "P"
        and getstate(x["source"])[2] == I
        and x["token"] in ("B0", "L")
    ]
    assert set(x["token"] for x in cases) == {"B0", "L"}
    domains.append(
        dict(
            lo=I[0],
            hi=I[1],
            rule=v,
            cases=I[1] - I[0] + 1,
            example=cases[0]["example"],
            stages=" ".join(map(str, sorted(set(x["stage"] for x in cases)))),
        )
    )
table("boundary.csv", domains)
examples = []
for z in [-4992, -3329, -1, 0, 3328, 3329, 3355, 3356, 6657, 6658, 6683, 8320]:
    value = int(conv.boundary_kernel(np.array([z], dtype=np.int64), conv.WIDE)[0])
    examples.append(
        dict(
            z=z,
            one_step=z + Q if z < 0 else z - Q if z > 3355 else z,
            wide=value,
            quotient=(20159 * z + 1343) // 2**26,
        )
    )
table("endpoints.csv", examples)
assert examples[0]["wide"] == 1666 and examples[-1]["wide"] == 1662
assert hashes() == pins
save("after.json", hashes())
save(
    "summary.json",
    dict(
        distinct_site_classes=len(rows),
        integer_site_cases=sum(r["cases"] for r in rows),
        boundary_domain_cases=sum(r["cases"] for r in domains),
        rules=dict(collections.Counter(r["rule"] for r in rows)),
        passed=True,
    ),
)
print(read(out / "summary.json"))
