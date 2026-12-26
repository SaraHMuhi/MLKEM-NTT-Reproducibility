"""Independent one-direction stores and their original-model cost mapping."""

from copy import deepcopy
from types import SimpleNamespace as NS

import numpy as np
from model import Builder, accumulate, graph, ledger, width

Q = 3329
T = 3355
SHIFT = 13  # Sign extension of a proved signed 14-bit intermediate.
METHODS = ("XOR_CONTROL", "MASKED_DELTA", "SIGN_SHIFT", "PREDICATE_MUL")


def correct(values, role, method):
    """The dispatch is on public descriptors, outside the charged kernel."""
    z = np.asarray(values, dtype=np.int64)
    if method == "SIGN_SHIFT":
        mask = (T - z) >> SHIFT if role == "A" else z >> SHIFT
        delta = Q & mask
        return (z - delta if role == "A" else z + delta).astype(np.int64)

    predicate = z > T if role == "A" else z < 0
    flag = predicate.astype(np.int64)
    if method == "XOR_CONTROL":
        candidate = z - Q if role == "A" else z + Q
        changed_bits = candidate ^ z
        return ((changed_bits & -flag) ^ z).astype(np.int64)
    if method == "MASKED_DELTA":
        delta = Q & -flag
    elif method == "PREDICATE_MUL":
        delta = Q * flag
    else:
        raise ValueError(method)
    return (z - delta if role == "A" else z + delta).astype(np.int64)


def store_descriptor(original, role, method):
    lo, hi = map(int, original.InputDomain)
    assert (lo, hi) in ([(0, 6656), (0, 6683)] if role == "A" else [(-3328, 3328), (-3328, 3355)])
    assert original.Variant == "LBN_TARGET_ONE_SLOT" and original.K == 1
    assert list(original.Target) == [0, T] and not original.UseV6
    d = deepcopy(original)
    d.Variant = method + "_" + role
    d.Cost = ledger(False)
    c = d.Cost
    c.Slots = c.NormalizationCalls = 1
    setattr(c, "Sub" if role == "A" else "Add", 1)
    bounds = [lo, hi, *map(int, d.OutputDomain), -1, 0, 1, Q]
    if method == "SIGN_SHIFT":
        c.Cast, c.Shift, c.AND = 2, 1, 1
        if role == "A":
            c.Sub += 1
            bounds.extend((T - hi, T - lo))
    else:
        c.Cast, c.Compare = 3, 1
        if method == "PREDICATE_MUL":
            c.Mul = 1
        else:
            c.Negate = c.AND = 1
            if method == "XOR_CONTROL":
                c.XOR, c.Select = 2, 1
                adjustment = -Q if role == "A" else Q
                bounds.extend((lo + adjustment, hi + adjustment))
    assert width(bounds) <= 14
    d.BoundWidth = 14
    return d


def specialize(plan, cost, method):
    assert method in METHODS
    plan, cost = deepcopy((plan, cost))
    for stage in plan.Stages:
        if stage.Policy != "L":
            continue
        for role in ("A", "B"):
            attr = "Store" + role
            original = getattr(stage, attr)
            d = store_descriptor(original, role, method)
            accumulate(cost, original.Cost, -128)
            accumulate(cost, d.Cost, 128)
            setattr(stage, attr, d)
    return plan, cost


class PredicateMultiplyBuilder(Builder):
    """Use the existing shared multiplier between two correction-ALU blocks."""

    def norm(self, d, inp, index=1, existing=0):
        if d.Variant not in ("PREDICATE_MUL_A", "PREDICATE_MUL_B"):
            return super().norm(d, inp, index, existing)
        assert not existing and self.h in range(1, 8)
        self.nj += 1
        job = self.nj
        lock = self.put(10, inp)
        self.last_normal_lock = lock
        c = self.a["CastLatency"]
        alu = self.a["ALULatency"]
        compare = self.put(6, [lock, inp], alu + 2 * c)
        multiply = self.mul(compare, job)
        update = self.put(6, multiply, alu + c)
        release = self.put(11, update)
        for node in (lock, compare, update, release):
            self.nodes[node]["NormJob"] = job
        self.contexts.append(NS(Desc=d, Target=d.Target.copy(), Variant=d.Variant, UseV6=False))
        self.sem(release, 4, inp, 0, index, len(self.contexts))
        return release


def build_graph(plan, a, cost, method):
    if method != "PREDICATE_MUL":
        return graph(plan, a, cost)
    b = PredicateMultiplyBuilder(a)
    barrier = b.sweep(plan.Entry, b.put(12))
    for stage in plan.Stages:
        barrier = b.stage(stage, barrier)
    b.h = 8
    final = b.put(12, b.sweep(plan.Exit, barrier))
    b.sem(final, 7, context=8)
    return b.model(final, plan, cost, True), NS(
        Plan=plan,
        Contexts=b.contexts,
        Native=b.native,
        Arch=NS(**a),
        Mapping="XOR",
        Placement="STREAMED",
    )
