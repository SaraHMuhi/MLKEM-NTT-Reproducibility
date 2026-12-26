"""Reselect feasible policy words and retain all minimum-latency ties."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import gzip
import json
import math

from timing import F, S, checked, evidence_dir, perturb, read, table

v = Path(sys.executable).parent
dll = os.add_dll_directory(str(v / "Library/bin"))
sys.path.append(str(v / "Lib/site-packages"))
import numpy as np


def base(a):
    return (
        5120
        + 52 * (5 * a["ButterflyUnits"] + 8 * a["NormalizationUnits"])
        + 16 * a["Banks"]
        + 52 * a["Multipliers"] * math.ceil(a["MulLatency"] / a["MulII"])
        + 52 * a["Dividers"] * math.ceil(a["DivLatency"] / a["DivII"])
    )


def rows(n):
    return list(csv.DictReader((evidence_dir / n).open()))


assert "PASS" in (evidence_dir / "timing.log").read_text()
changes = {(r["unit"], r["mode"], r["key"]): int(r["cycles"]) for r in rows("timings.csv")}
phase = []
result = []
ties = []
fixed = []
archs = {}
ctl = {}


def select(tag, a, e, cost):
    b = base(a)
    archs[tag] = dict(a, base=b)
    assert len(cost) == 78125
    for extra in [2048, 4096, 6144, 8192]:
        valid = payload <= extra
        eligible = valid.any(axis=1)
        r = dict(
            test=tag,
            exit=e,
            allowance=extra,
            base=b,
            cap=b + extra,
            words=int(eligible.sum()),
            pairs=int(valid.sum()),
        )
        for name, x in [
            ("winner", eligible),
            ("pure", eligible & pure),
            ("mixed", eligible & ~pure),
        ]:
            t = int(cost[x].min())
            idx = np.flatnonzero(x & (cost == t))
            ordered = sorted(
                (b + int(payload[i, l]), ids[i], ["FullTable", "StageSliced"][l], words[i])
                for i in idx
                for l in [0, 1]
                if valid[i, l]
            )
            size, ident, layout, word = ordered[0]
            r.update(
                {
                    name: word,
                    name + "_cycles": t,
                    name + "_bits": size,
                    name + "_layout": layout,
                    name + "_word_ties": len(idx),
                    name + "_pairs": len(ordered),
                }
            )
            for sz, k, lay, w in ordered:
                ties.append(
                    dict(
                        test=tag,
                        exit=e,
                        allowance=extra,
                        scope=name,
                        cycles=t,
                        policy=w,
                        id=k,
                        bits=sz,
                        layout=lay,
                    )
                )
        r["mixed_gain"] = r["pure_cycles"] - r["mixed_cycles"]
        r["pct"] = round(100 * r["mixed_gain"] / r["pure_cycles"], 6)
        result.append(r)
    for label, j in targets.items():
        fixed.append(
            dict(
                test=tag,
                exit=e,
                word=label,
                cycles=int(cost[j]),
                full=b + int(payload[j, 0]),
                sliced=b + int(payload[j, 1]),
            )
        )


for u in ["U" + str(i) for i in range(8)]:
    a = read(F + u + "/COMPLETE.json")
    b = base(a["Architecture"])
    assert b == a["Caps"]["Intermediate"] - 6144
    a = a["Architecture"]
    with gzip.open(checked(str(Path("R14/evidence") / (u + "-costs.csv.gz"))), "rt") as f:
        lines = csv.reader(f)
        hdr = next(lines)
        data = list(lines)
    ids = [x[0] for x in data]
    wordlist = [x[1].split("|") for x in data]
    words = ["".join(x) for x in wordlist]
    targets = {
        k: words.index(k)
        for k in ("PPPPPPP", "LLLLLLL", "PPPPPPL", "PPPPPLP", "LPPPPPP", "LLLLLLP")
    }
    pure = np.array([len(set(w)) == 1 for w in wordlist])
    arr = np.array([r[2:] for r in data], dtype=np.int64)
    payload = arr[:, :2] - b
    assert len(set(words)) == len(data) == 78125 and min(payload.flat) >= 0
    if u == "U0":
        basewords = words
        payload0 = payload.copy()
    assert words == basewords and np.array_equal(payload0, payload)
    for label, c in [("base", 1), ("reference", 0)]:
        for e in [0, 1]:
            cost = arr[:, 2] + c * arr[:, 3] + arr[:, 4] + e * arr[:, 5]
            select(u + "_" + label, a, e, cost)
            if c:
                ctl[u, e] = cost
    if u not in ("U0", "U1"):
        continue
    A = read(S + u + "/Transition_Atlas.json")
    J = read(F + u + "/Phase_Qualification.json")["PhaseClasses"]
    regs = read(S + u + "/Phase_Registry.json")
    timing = {k: v["TimingKey"] for k, v in J.items()}
    T = sorted(set(timing.values())) + ["lazy", "reciprocal"]
    index = {k: i for i, k in enumerate(T)}
    ix = {k: index[t] for k, t in timing.items()}
    edges = {(x["From"], x["Token"]): (x["To"], ix[x["PhaseKey"]]) for x in A["Transitions"]}
    routes = []
    for w in wordlist:
        state = A["Initial"]
        pathrow = [ix[A["EntryKey"]]]
        for t in w:
            state, j = edges[state, t]
            pathrow.append(j)
        k = A["Terminals"][state]
        l, h = regs[k]["Component"]["InputDomain"]
        last = ix[k]
        routes.append(
            pathrow
            + [last, last if (l, h) == (0, 3328) else index["lazy" if l == 0 else "reciprocal"]]
        )
    routes = np.array(routes)
    frozen = {v["TimingKey"]: v["Cycles"] for v in J.values()}
    for r in csv.DictReader(open("R14/evidence/exits.csv")):
        if r["unit"] == u and r["rule"] != "identity":
            frozen[r["rule"]] = int(r["specialized"])
    assert set(frozen) == set(T)
    modes = ["base", "read", "address", "mul1", "correction", "conv1"] + (
        ["mul3"] if u == "U1" else ["serial", "wide"]
    )
    for m in modes:
        values = np.array([changes.get((u, m, t), frozen[t]) for t in T])
        if m != "base":
            assert any((u, m, t) in changes for t in T)
        arch = perturb(dict(arch=a, descriptors={}), m, False)[0]["arch"]
        for e in [0, 1]:
            times = values[routes[:, list(range(8)) + [8 + e]]]
            cost = times.sum(axis=1)
            if m == "base":
                assert np.array_equal(cost, ctl[u, e])
            else:
                select(u + "_" + m, arch, e, cost)
            for label, j in targets.items():
                phase.append(
                    dict(
                        test=u + "_" + m,
                        exit=e,
                        word=label,
                        cycles=int(cost[j]),
                        **{"p" + str(i): int(v) for i, v in enumerate(times[j])},
                    )
                )
    print(u, "checked", flush=True)
for r in result:
    if r["allowance"] == 6144 and r["test"].endswith(("base", "reference")):
        u, mode = r["test"].split("_")
        (z,) = [
            x
            for x in csv.DictReader(open("R14/evidence/results.csv"))
            if x["unit"] == u
            and int(x["exit"]) == r["exit"]
            and x["bypass"] == "1"
            and int(x["converter"]) == int(mode == "base")
        ]
        assert (r["winner"], r["winner_cycles"], r["mixed_gain"]) == (
            z["all"],
            int(z["all_cycles"]),
            int(z["mixed_gain"]),
        )
for n, items in [("selections", result), ("ties", ties), ("fixed", fixed), ("phases", phase)]:
    table(n + ".csv", items)
(evidence_dir / "architectures.json").write_text(json.dumps(archs, indent=2))
print("PASS", len(result), len(ties), len(phase))
