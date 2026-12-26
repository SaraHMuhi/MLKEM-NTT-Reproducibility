"""Exact representative-preserving boundary kernels and public DAG rewrites."""

from copy import deepcopy
from types import SimpleNamespace as NS

import numpy as np
from identity_graph import bypassable
from model import Builder, accumulate, ledger, plan
from store_baselines import specialize

Q, TARGET, C, BIAS, SHIFT = 3329, 3355, 20159, 1343, 26
SHORT = "EXACT_SIGNED_WINDOW_V1"
WIDE = "EXACT_SIGNED_RECIPROCAL_V1"


def boundary_kernel(z, variant):
    if variant == SHORT:
        return z + (Q & (z >> 13)) - (Q & ((TARGET - z) >> 13))
    assert variant == WIDE
    needs = (z < 0) | (z > TARGET)
    quotient = (z * C + BIAS) >> SHIFT
    return z - Q * (quotient & -needs.astype(np.int64))


def transform_descriptor(d):
    if not d.UseV6 or d.K == 0:
        return d
    lo, hi = map(int, d.InputDomain)
    if tuple(d.Target) != (0, TARGET) or not (-9984 <= lo <= hi <= 13312):
        return d
    new = deepcopy(d)
    c = new.Cost = ledger(False)
    c.NormalizationCalls = c.Slots = 1
    if -Q <= lo and hi <= 2 * Q - 1:
        new.Variant, new.BoundWidth = SHORT, 14
        c.Add, c.Sub, c.Shift, c.AND = 1, 2, 2, 2
    else:
        new.Variant, new.BoundWidth = WIDE, 30
        c.Add, c.Sub, c.Mul, c.Shift, c.Compare = 1, 1, 2, 1, 2
        c.BoolOR, c.Cast, c.Negate, c.AND = 1, 1, 1, 1
    return new


def plans(word, banks):
    original, ledger0 = plan(tuple(word), banks)
    frozen, cost = specialize(original, ledger0, "SIGN_SHIFT")
    result, changed = deepcopy((frozen, cost))
    for h, s in enumerate(result.Stages):
        if h == 0:
            continue
        old = s.Boundary
        new = transform_descriptor(old)
        if old is not new:
            accumulate(changed, old.Cost, -256)
            accumulate(changed, new.Cost, 256)
            s.Boundary = new
    return original, ledger0, frozen, cost, result, changed


class ConversionBuilder(Builder):
    def norm(self, d, inp, index=1, existing=0):
        if d.Variant != WIDE:
            return super().norm(d, inp, index, existing)
        assert not existing and 2 <= self.h <= 7
        self.nj += 1
        job = self.nj
        lock = self.put(10, inp)
        self.nodes[lock]["NormJob"] = job
        self.last_normal_lock = lock
        self.contexts.append(NS(Desc=d, Target=d.Target.copy(), Variant=d.Variant, UseV6=d.UseV6))

        def alu(dep, duration):
            i = self.put(6, dep, duration)
            self.nodes[i]["NormJob"] = job
            return i

        al, cast = self.a["ALULatency"], self.a["CastLatency"]
        first = alu([lock, inp], 4 * al + cast)  # Two tests, OR, signed mask.
        middle = alu(self.mul(first, job), 3 * al)  # Bias, shift, mask quotient.
        last = alu(self.mul(middle, job), al)  # Subtract the multiple of q.
        release = self.put(11, last)
        self.nodes[release]["NormJob"] = job
        self.sem(release, 4, inp, 0, index, len(self.contexts))
        return release


def graph(p, arch, cost):
    b = ConversionBuilder(arch)
    root = b.put(12)
    barrier = b.sweep(p.Entry, root)
    for stage in p.Stages:
        barrier = b.stage(stage, barrier)
    b.h = 8
    final = b.put(12, b.sweep(p.Exit, barrier))
    b.sem(final, 7, context=8)
    return b.model(final, p, cost, True), NS(Arch=NS(**arch), Contexts=b.contexts, Native=b.native)


def identity_jobs(model, ctx, widened):
    rows, parents = model["descriptors"], model["parents"]
    removals = {}
    for release, row in rows.items():
        if row["Kind"] != 11 or row["Semantic"] != 4 or not 1 <= row["Stage"] <= 7:
            continue
        source = row["Source1"]
        kind = rows[source]["Semantic"]
        store = kind == 3 and (row["Stage"] == 7 or widened)
        boundary = kind == 1 and row["Stage"] >= 2 and widened
        if not (store or boundary):
            continue
        d = ctx.Contexts[row["Context"] - 1].Desc
        if not bypassable(d, model["arch"]["MemoryWordBits"]):
            continue
        (service,) = parents[release]
        (lock,) = set(parents[service]) - {source}
        assert rows[lock]["Kind"] == 10 and rows[service]["Kind"] == 6 and parents[lock] == [source]
        removals[release] = (source, lock, service, store, d)
    return removals


def bypass(model, ctx, widened):
    """Forward exact inputs and remove only eligible normalization triplets."""
    rows, parents = model["descriptors"], model["parents"]
    jobs = identity_jobs(model, ctx, widened)
    removed = set()
    skipped = set()
    substitutes = {}
    store_arms = {}
    cost = model["ledger"].copy()
    for release, (source, lock, service, store, d) in jobs.items():
        removed.update((lock, service, release))
        skipped.add(rows[release]["NormJob"])
        substitutes[release] = substitutes[lock] = source
        if store:
            store_arms[release] = rows[release]["SourceIndex"]
        for k, v in vars(d.Cost).items():
            cost[k] -= v
    assert len(removed) == 3 * len(jobs) == 3 * len(skipped)
    ids = {i: n for n, i in enumerate((j for j in rows if j not in removed), 1)}
    norm_ids = {0: 0}
    norm_ids.update(
        {
            i: n
            for n, i in enumerate(
                (j for j in range(1, model["norm_jobs"] + 1) if j not in skipped), 1
            )
        }
    )
    new_rows, new_parents = {}, {}
    for i, n in ids.items():
        row = rows[i].copy()
        if row["Kind"] == 2 and row["Source1"] in store_arms:
            row["SourceIndex"] = store_arms[row["Source1"]]
        for field in ("Source1", "Source2"):
            p = row[field]
            if p:
                row[field] = ids[substitutes.get(p, p)]
        row["NormJob"] = norm_ids[row["NormJob"]]
        new_rows[n] = row
        new_parents[n] = sorted({ids[substitutes.get(p, p)] for p in parents[i]})
    return (
        dict(
            model,
            descriptors=new_rows,
            parents=new_parents,
            edges=[(p, i) for i, pp in new_parents.items() for p in pp],
            final=ids[model["final"]],
            norm_jobs=model["norm_jobs"] - len(jobs),
            ledger=cost,
        ),
        ids,
        jobs,
    )
