"""Bellman certification for stage-wise policies, layouts and homogeneous controls."""

import csv
import gzip
import json
from collections import defaultdict
from functools import lru_cache

BANK = dict(B="barrett", P="plantard", K="kred")
WIDTH = dict(B=2, P=4, K=2)


def allocate(counts):
    position = 16
    regions = {}
    for f, n in zip(BANK, counts):
        w = WIDTH[f]
        depth = 1 << (n - 1).bit_length() if n else 0
        gap = (-position) % w if n else 0
        position += gap
        regions[f] = dict(ByteBase=position, Used=n, Capacity=depth, Width=w, AlignmentBytes=gap)
        position += depth * w
    return position, regions


TOKENS = ("P", "B0", "L", "C", "K")
LAYOUTS = ("FullTable", "StageSliced")
SCOPES = ("Joint", *LAYOUTS)
FAMILY = dict(P=1, B0=0, L=0, C=0, K=2)


def solve(atlas, costs, base, budgets):
    """Keep all equal-cost predecessors for each state, table count and purity flag."""
    root = (atlas["Initial"], (0, 0, 0), True)
    layer = {root}
    values, parents = {root: costs[atlas["EntryKey"]]}, {root: []}
    edges = {(r["From"], r["Token"]): r for r in atlas["Transitions"]}
    for h in range(7):
        upcoming = set()
        for u in sorted(layer):
            state, counts, pure = u
            last = state.split("|")[1]
            for token in TOKENS:
                edge = edges[state, token]
                tally = list(counts)
                tally[FAMILY[token]] += 1 << h
                v = (edge["To"], tuple(tally), pure and (h == 0 or last == token))
                upcoming.add(v)
                score = values[u] + costs[edge["PhaseKey"]]
                if v not in values or score < values[v]:
                    values[v], parents[v] = score, [(u, token)]
                elif score == values[v]:
                    parents[v].append((u, token))
        layer = upcoming

    @lru_cache(maxsize=None)
    def words(state):
        if state == root:
            return (0,)
        return tuple(5 * i + TOKENS.index(t) for u, t in parents[state] for i in words(u))

    def state_id(key):
        s, counts, pure = key
        return s + ";" + ",".join(map(str, counts)) + ";" + str(int(pure))

    terminals = {}
    cells = []
    for v in sorted(layer):
        state, counts, pure = v
        final = values[v] + costs[atlas["Terminals"][state]]
        bits = (
            base + sum(w for n, w in zip(counts, (2048, 4096, 2048)) if n),
            base + 8 * allocate(counts)[0],
        )
        terminals[state_id(v)] = dict(Cycles=final, **dict(zip(LAYOUTS, bits)))
        cells.extend((v, layout, final, payload) for layout, payload in zip(LAYOUTS, bits))

    def expand(group):
        return sorted(
            (
                dict(CandidateID="FS%05d" % (i + 1), Layout=layout, Cycles=cycles, PayloadBits=bits)
                for v, layout, cycles, bits in group
                for i in words(v)
            ),
            key=lambda r: (r["PayloadBits"], r["CandidateID"], r["Layout"]),
        )

    def best(group, limit):
        cycles = min((c[2] for c in group if c[3] <= limit), default=None)
        ties = expand(c for c in group if c[2] == cycles and c[3] <= limit)
        bits = ties[0]["PayloadBits"] if ties else None
        return dict(
            Cycles=cycles,
            MinimumPayloadBits=bits,
            LatencyTies=ties,
            Selected=[r for r in ties if r["PayloadBits"] == bits],
        )

    answers, frontiers, mixed = {}, {}, {}
    for scope in SCOPES:
        pool = [c for c in cells if scope == "Joint" or scope == c[1]]
        mixed_pool = [c for c in pool if not c[0][2]]
        answers[scope] = {b: best(pool, limit) for b, limit in budgets.items()}
        mixed[scope] = {b: best(mixed_pool, limit) for b, limit in budgets.items()}
        groups = {}
        for cell in pool:
            group = groups.get(cell[3])
            if group is None or cell[2] < group[0][2]:
                groups[cell[3]] = [cell]
            elif cell[2] == group[0][2]:
                group.append(cell)
        front, best_so_far = [], float("inf")
        for _, group in sorted(groups.items()):
            if group[0][2] < best_so_far:
                front.extend(group)
                best_so_far = group[0][2]
        frontiers[scope] = expand(front)
    return dict(
        Values={state_id(v): val for v, val in values.items()},
        OptimalPredecessors={
            state_id(v): sorted([state_id(u), t] for u, t in pp) for v, pp in parents.items()
        },
        Terminals=terminals,
        Budgets=answers,
        Mixed=mixed,
        Pareto=frontiers,
    )


# The exhaustive path neither calls solve() nor uses its allocator or state updates.
# Traverse all prefixes, even when another prefix has a lower cost at the same key.
def exhaustive(unit, graph, costs, base, budgets, out):
    """Enumerate every word and compare all feasible layouts without Bellman pruning."""
    labels = ("P", "B0", "L", "C", "K")
    layouts = ("FullTable", "StageSliced")
    scopes = ("Joint", *layouts)
    edge = {(r["From"], r["Token"]): (r["To"], r["PhaseKey"]) for r in graph["Transitions"]}
    if len(edge) != len(graph["Transitions"]):
        raise ValueError("Duplicate transition")
    initial = graph["Initial"]
    root = initial + ";0,0,0;1"
    entry = costs[graph["EntryKey"]]
    scores, parents, terminal = {root: entry}, {root: set()}, {}
    ties = {(s, b, f): [] for s in scopes for b in budgets for f in ("Budgets", "Mixed")}
    coords = {s: defaultdict(list) for s in scopes}
    eligible = defaultdict(int)
    n = 0

    def extend(prefix, node, prev, subtotal, phases):
        nonlocal n
        for token in labels:
            word = prefix + (token,)
            state, key = edge[node, token]
            steps = phases + (costs[key],)
            elapsed = subtotal + costs[key]
            counts = [
                sum(2**i for i, t in enumerate(word) if t in family)
                for family in (("B0", "L", "C"), ("P",), ("K",))
            ]
            h, last, lo, hi, mask = state.split("|")
            if (int(h), last, int(mask)) != (
                len(word),
                token,
                sum(x for x, c in zip((2, 1, 4), counts) if c),
            ):
                raise ValueError(("Inconsistent public state", state, word))
            mixed = len(set(word)) != 1
            now = state + ";" + ",".join(map(str, counts)) + ";" + str(int(not mixed))
            if now not in scores or elapsed < scores[now]:
                scores[now] = elapsed
                parents[now] = set()
            if scores[now] == elapsed:
                parents[now].add((prev, token))
            if len(word) < 7:
                extend(word, state, now, elapsed, steps)
                continue
            n += 1
            candidate_id = "FS%05d" % n
            tail = costs[graph["Terminals"][state]]
            total = elapsed + tail
            full, end = base, 16
            for count, width in zip(counts, (2, 4, 2)):
                if count:
                    full += 128 * width * 8
                    size = 1
                    while size < count:
                        size *= 2
                    end = ((end + width - 1) // width + size) * width
            sliced = base + end * 8
            writer.writerow([candidate_id, "|".join(word), total, full, sliced, *steps, tail])
            terminal[now] = dict(Cycles=scores[now] + tail, FullTable=full, StageSliced=sliced)
            for layout, bits in zip(layouts, (full, sliced)):
                row = (bits, candidate_id, layout, total)
                for scope in ("Joint", layout):
                    by_size = coords[scope][bits]
                    if by_size and total < by_size[0][-1]:
                        by_size.clear()
                    if not by_size or total == by_size[0][-1]:
                        by_size.append(row)
                    for budget, cap in budgets.items():
                        if bits > cap:
                            continue
                        eligible[scope + "|" + budget] += 1
                        for kind in ("Budgets", "Mixed") if mixed else ("Budgets",):
                            group = ties[scope, budget, kind]
                            if group and total < group[0][-1]:
                                group.clear()
                            if not group or total == group[0][-1]:
                                group.append(row)

    with gzip.GzipFile(
        filename=str(out / (unit + ".csv.gz")), mode="xb", mtime=0, compresslevel=4
    ) as raw:
        import io

        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                ["id", "policy", "cycles", "full", "sliced", *("p%d" % i for i in range(9))]
            )
            extend((), initial, root, entry, (entry,))
    if n != 78125:
        raise ValueError("Incomplete policy enumeration")

    def rows(group):
        return [
            dict(PayloadBits=b, CandidateID=i, Layout=l, Cycles=t) for b, i, l, t in sorted(group)
        ]

    certificate = dict(
        Values=scores,
        OptimalPredecessors={k: sorted(map(list, v)) for k, v in parents.items()},
        Terminals=terminal,
        Budgets={},
        Mixed={},
        Pareto={},
    )
    for scope in scopes:
        for kind in ("Budgets", "Mixed"):
            answers = certificate[kind][scope] = {}
            for budget in budgets:
                group = rows(ties[scope, budget, kind])
                size = group[0]["PayloadBits"] if group else None
                answers[budget] = dict(
                    Cycles=group[0]["Cycles"] if group else None,
                    MinimumPayloadBits=size,
                    LatencyTies=group,
                    Selected=[t for t in group if t["PayloadBits"] == size],
                )
        groups = coords[scope]
        certificate["Pareto"][scope] = rows(
            [
                row
                for b, g in groups.items()
                if not any(m < b and other[0][-1] <= g[0][-1] for m, other in groups.items())
                for row in g
            ]
        )
    return certificate, {s + "|" + b: eligible[s + "|" + b] for s in scopes for b in budgets}


def run(unit, graph, costs, base, out, allowances=(2048, 4096, 6144, 8192)):
    """Check every Bellman and terminal record, layout-restricted and joint minima and frontiers."""
    budgets = dict(
        zip(("Tight", "Pilot", "Intermediate", "Nonbinding"), (base + int(v) for v in allowances))
    )
    if len(allowances) != 4:
        raise ValueError("Supply four allowances in ascending order")
    certificate = solve(graph, costs, base, budgets)
    enumerated, counts = exhaustive(unit, graph, costs, base, budgets, out)
    for key in certificate:
        if certificate[key] != enumerated[key]:
            raise ValueError((unit, "DP and exhaustive enumeration disagree", key))
    with gzip.GzipFile(
        filename=str(out / (unit + "-search.json.gz")), mode="xb", mtime=0, compresslevel=4
    ) as f:
        f.write(json.dumps(certificate, sort_keys=True, separators=(",", ":")).encode())
    with (out / (unit + "-ties.csv")).open("x", encoding="utf8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "scope",
                "allowance",
                "population",
                "id",
                "layout",
                "cycles",
                "bits",
                "minimum_payload",
            ]
        )
        n = 0
        for name in ("Budgets", "Mixed"):
            for scope, answers in certificate[name].items():
                for label, answer in answers.items():
                    for r in answer["LatencyTies"]:
                        n += 1
                        writer.writerow(
                            [
                                scope,
                                budgets[label] - base,
                                "All" if name == "Budgets" else "Mixed",
                                r["CandidateID"],
                                r["Layout"],
                                r["Cycles"],
                                r["PayloadBits"],
                                r in answer["Selected"],
                            ]
                        )
    return dict(
        words=78125,
        pairs=156250,
        eligible=counts,
        latency_ties=n,
        states=len(certificate["Values"]),
        terminals=len(certificate["Terminals"]),
        DP_equals_exhaustive=True,
    )
