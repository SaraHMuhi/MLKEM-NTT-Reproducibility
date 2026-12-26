"""Exhaustively reprice the two separate alphabets without recomputing original schedules."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import gzip
import itertools

from timing import read, ref, result, rows, write

atlas = read(ref / "U1-atlas.json")
keys = {(e["From"], e["Token"]): (e["To"], e["PhaseKey"]) for e in atlas["Transitions"]}
graphs = {
    x["key"]: x["graph_sha256"] for x in rows(ref / "U1-phases.csv") if x["scope"] == "optimized"
}
clocks = {x["key"]: int(x["clocks"]) for x in rows(result / "clocks.csv")}


def path(word, special):
    st = atlas["Initial"]
    out = [graphs[atlas["EntryKey"]]]
    if word[0] in "MD":
        return (
            out
            + [k + str(j) for j, k in enumerate(word, 1)]
            + [
                "lazy"
                if special
                else graphs[
                    atlas["Terminals"][next(x for x in atlas["Terminals"] if x.startswith("7|L|"))]
                ]
            ]
        )
    for k in word:
        st, ph = keys[st, k]
        out.append(graphs[ph])
    last = graphs[atlas["Terminals"][st]]
    if special:
        if word[-1] == "P":
            last = "reciprocal"
        if word[-1] in ["B0", "L"]:
            last = "lazy"
    return out + [last]


def cost(word):
    p = path(word, False)
    t = sum(clocks[k] for k in p)
    return [t, t - clocks[p[-1]] + clocks[path(word, True)[-1]]]


if __name__ == "__main__":
    base = 9188
    extra = 4 * 20 + 2 * 16 + 6 * 52 + 16
    assert extra == 440
    data = []
    front = []
    wins = []
    ties = []
    with gzip.open(ref / "U1.csv.gz", "rt") as f:
        for x in csv.DictReader(f):
            w = x["policy"].split("|")
            u, v = cost(w)
            for k, l, h in [("full", "FullTable", 0), ("sliced", "StageSliced", 14)]:
                data.append((x["id"], "".join(w), l, int(x[k]), int(x["cycles"]), u + h, v + h))
    assert len(data) == 156250
    for j, w in enumerate(itertools.product("DM", repeat=7)):
        u, v = cost(w)
        data.append(("DM%03d" % j, "".join(w), "FullTable", base + 2048, "", u, v))
    with gzip.open(result / "grid.csv.gz", "xt", newline="") as fp:
        wr = csv.writer(fp)
        wr.writerow(
            "id word layout paper_bits paper_generic registered_generic registered_special".split()
        )
        wr.writerows(data)
    for scope, pool in [("A", data[:156250]), ("DM", data[156250:])]:
        for index, rule in [(5, "generic"), (6, "special")]:
            choices = sorted((x[3], x[index], x[0], x[2], x[1]) for x in pool)
            low = float("inf")
            for bits, t, cid, l, w in choices:
                if t < low:
                    front.append([scope, rule, bits, bits + extra, t, w, l, cid])
                    low = t
            for budget, overhead in itertools.product((2048, 4096, 6144, 8192), (0, extra)):
                cap = base + budget - overhead
                eligible = [(t, b, i, l, w) for b, t, i, l, w in choices if b <= cap]
                group = []
                if eligible:
                    best = min(eligible)[0]
                    group = sorted(x for x in eligible if x[0] == best)
                    for t, b, i, l, w in group:
                        ties.append([scope, rule, budget, overhead, w, l, b, t, i])
                wins.append(
                    [
                        scope,
                        rule,
                        budget,
                        overhead,
                        len(eligible),
                        len(group),
                        *(group[0] if group else [""] * 5),
                    ]
                )
    write(
        result / "frontier.csv",
        "scope exit paper_bits provisioned_bits cycles word layout id",
        front,
    )
    write(
        result / "winners.csv",
        "scope exit allowance overhead_in_cap eligible ties cycles paper_bits id layout word",
        wins,
    )
    write(
        result / "ties.csv",
        "scope exit allowance overhead_in_cap word layout paper_bits cycles id",
        ties,
    )
    print("PASS", len(data), len(front), len(wins), len(ties))
