"""Process validated phase times. Run from R22 after benchmark.py run."""

import csv
import hashlib
import itertools
import json
from pathlib import Path


def load(name):
    return list(csv.DictReader(Path(name).open(encoding="utf8")))


def save(name, header, rows):
    with Path("run/" + name + ".csv").open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(header.split())
        w.writerows(rows)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


for k, h in json.loads(Path("../R21/verified_inputs.json").read_text()).items():
    assert sha("../" + k) == h
t = {(x["unit"], x["token"], int(x["stage"])): int(x["cycles"]) for x in load("run/stages.csv")}
assert len(t) == 112
sel = load("../R15/evidence/selections.csv")
ctrl = load("../R16/package/reference/controls.csv")
ends = load("../R14/evidence/exits.csv")
grid = []
summary = []
budgets = []
for i in range(8):
    u = "U" + str(i)
    (l,) = [x for x in ctrl if x["unit"] == u and x["policy"] == "L"]
    entry = int(l["optimized_p0"])
    exits = {
        (int(x["generic"]), int(x["specialized"]))
        for x in ends
        if x["unit"] == u and x["rule"] == "lazy"
    }
    assert len(exits) == 1
    g, s = exits.pop()
    assert g == int(l["optimized_p8"])
    costs = {}
    for w in map("".join, itertools.product("DM", repeat=7)):
        parts = [t[u, k, j] for j, k in enumerate(w, 1)]
        costs[w] = sum(parts) + entry
        grid.append([u, w, entry, *parts, g, s, costs[w] + g, costs[w] + s])
    best = min(costs.values())
    mixed = min(c for w, c in costs.items() if len(set(w)) == 2)
    winners = [w for w, c in costs.items() if c == best]
    mixes = [w for w, c in costs.items() if c == mixed and len(set(w)) == 2]
    for x in sel:
        if x["test"] != u + "_base":
            continue
        e = int(x["exit"])
        exit_ = [g, s][e]
        budget = int(x["allowance"])
        base = int(x["base"])
        ref = int(x["winner_cycles"])
        assert base + 2048 <= int(x["cap"])
        budgets.append(
            [u, e, budget, base + 2048, x["winner"], ref, best + exit_, best + exit_ - ref]
        )
        if budget == 6144:
            summary.append(
                [
                    u,
                    e,
                    entry,
                    exit_,
                    costs["D" * 7] + exit_,
                    costs["M" * 7] + exit_,
                    mixed + exit_,
                    "|".join(mixes),
                    "|".join(winners),
                    x["winner"],
                    ref,
                    best + exit_ - ref,
                    int(x["pure_cycles"]),
                    int(x["pure_cycles"]) - best - exit_,
                ]
            )
save(
    "grid",
    "unit word entry p1 p2 p3 p4 p5 p6 p7 generic_exit special_exit generic specialized",
    grid,
)
save(
    "comparison",
    "unit special entry exit pure_D pure_M best_mixed mixed_ties winners original_word original_cycles best_minus_original prior_pure prior_pure_minus_best",
    summary,
)
save(
    "budgets",
    "unit special allowance total_bits original_word original_cycles comparator comparator_minus_original",
    budgets,
)
assert len(grid) == 1024 and len(budgets) == 64 and len(summary) == 16
