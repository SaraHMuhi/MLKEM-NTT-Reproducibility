"""Separate public planner/DAG port. No scheduler, outcomes, or file access.

Specifications: frozen us_plan.m, us_graph.m, rhn_graph.m. Phase extraction
preserves order and all dependencies; it does not modify the original scheduler.
"""

import hashlib
import json
from types import SimpleNamespace as NS

import numpy as np

Q = 3329
TOKENS = ("P", "B0", "L", "C", "K")
ADDITIVE = (
    "Add",
    "Sub",
    "Mul",
    "Shift",
    "AND",
    "XOR",
    "Compare",
    "BoolAND",
    "BoolOR",
    "Negate",
    "Cast",
    "Lookup",
    "Division",
)
LABELS = ("Select", "Slots", "ModularMul", "NormalizationCalls")
FIELDS = (
    "Kind",
    "Stage",
    "BFJob",
    "NormJob",
    "Address",
    "Bank",
    "PhysicalRow",
    "Duration",
    "II",
    "Semantic",
    "Source1",
    "Source2",
    "SourceIndex",
    "Context",
)


def plain(x):
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (NS,)) or hasattr(x, "_fieldnames"):
        return {k: plain(v) for k, v in vars(x).items() if not k.startswith("_")}
    if isinstance(x, np.ndarray):
        return plain(x.tolist())
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    return x


def canonical(x):
    return json.dumps(plain(x), sort_keys=True, separators=(",", ":"), allow_nan=False)


def identity(x):
    return hashlib.sha256(canonical(x).encode()).hexdigest()


def total(c):
    d = vars(c) if not isinstance(c, dict) else c
    return sum(d.get(k, 0) for k in ADDITIVE)


def ledger(native=True):
    return NS(**{k: 0 for k in ADDITIVE + LABELS if native or k != "Division"})


def accumulate(dst, src, factor=1):
    for k in vars(dst):
        setattr(dst, k, getattr(dst, k) + factor * getattr(src, k, 0))


def width(values):
    values = [int(v) for v in values]
    pos = max(0, max(values))
    neg = max(1, -min(values))
    return max(1, 1 + pos.bit_length(), 1 + (neg - 1).bit_length())


def descriptor(inp, target, quotient=False, lazy=False):
    lo, hi = map(int, inp)
    target = list(map(int, target))
    inside = lo >= target[0] and hi <= target[1]
    k = 0 if inside else max((max(0, -lo) + Q - 1) // Q, max(0, hi) // Q)
    variant = "FIXED_QUOTIENT" if quotient else "FIXED_STEP_MASKED"
    if lazy:
        assert target == [0, 3355] and lo >= -3328 and hi <= 6683
        variant, k = "LBN_TARGET_ONE_SLOT", int(not inside)
    c = ledger(False)
    c.Compare, c.BoolOR, c.Cast, c.NormalizationCalls = 2, 1, 2, 1
    w = width([lo, hi, lo - Q, hi - Q, lo + Q, hi + Q])
    if k:
        if quotient:
            assert target == [0, 3355] and lo >= -426112 and hi <= 426112
            vals = dict(
                Add=1,
                Sub=2,
                Mul=2,
                Shift=1,
                Compare=3,
                Cast=4,
                Negate=2,
                AND=2,
                XOR=4,
                Select=2,
                Slots=1,
            )
            w = max(w, width([0, 852224 * 1290167]))
        else:
            vals = dict(
                Add=k,
                Sub=k,
                Compare=2 + 2 * k,
                BoolAND=2 * k,
                Cast=2 + 2 * k,
                Negate=2 * k,
                AND=2 * k,
                XOR=4 * k,
                Select=2 * k,
                Slots=k,
            )
        vars(c).update(vals)
    lower, upper = max(lo, target[0]), min(hi, target[1])
    out = (
        [lo, hi] if inside else ([0, 3328] if lower > upper else [min(lower, 0), max(upper, 3328)])
    )
    assert w <= 52 and out[0] >= target[0] and out[1] <= target[1]
    return NS(
        Cost=c,
        K=k,
        BoundWidth=w,
        InputDomain=np.array([lo, hi], dtype=np.int64),
        OutputDomain=np.array(out, dtype=np.int64),
        Target=np.array(target, dtype=np.int64),
        UseV6=bool(quotient),
        Variant=variant,
    )


def next_stage(s, token, prev, domain, banks):
    assert token in TOKENS and 1 <= s <= 7
    method = "plantard" if token == "P" else "kred" if token == "K" else "barrett"
    target = [-426112, 426112] if token == "P" else [0, 3328] if token in ("C", "K") else [0, 3355]
    reduced = [-1664, 1664] if token == "P" else [0, 3328]
    boundary = np.array([])
    d = list(map(int, domain))
    if s > 1:
        quotient = prev == "P" and token in ("B0", "L")
        if quotient:
            assert d[0] >= -426112 and d[1] <= 426112
        boundary = descriptor(d, target, quotient)
        d = list(map(int, boundary.OutputDomain))
    assert d[0] >= target[0] and d[1] <= target[1]
    length = 2 ** (8 - s)
    k = np.arange(128, dtype=np.int64)
    group = k // length
    aa = 2 * length * group + k % length
    bb = aa + length
    zi = 2 ** (s - 1) + group
    cc = np.asarray(banks[method], dtype=np.int64)[zi - 1]
    products = [v * c for v in d for c in (int(cc.min()), int(cc.max()))]
    c = ledger()
    c.ModularMul, c.Lookup = 1, 1
    if method == "barrett":
        assert d[0] >= 0 and max(products) <= 11082240 and min(cc) >= 0 and max(cc) <= 3328
        vars(c).update(Mul=4, Sub=2, Shift=1, Compare=1, Cast=4)
        w = width([0] + [v * 5039 for v in products])
    elif method == "plantard":
        vars(c).update(Mul=3, Add=1, Sub=1, Shift=2, AND=1, Compare=1, Cast=8)
        w = width(products + [4294967296])
    else:
        assert (
            d[0] >= 0
            and d[1] <= 3328
            and max(products) <= 11075584
            and min(cc) >= 0
            and max(cc) <= 3328
        )
        vars(c).update(Mul=5, Add=2, Sub=2, Shift=2, AND=2, Division=1, Compare=1, Cast=10)
        w = width(products + [265471])
    assert w <= 52
    sa = descriptor([d[0] + reduced[0], d[1] + reduced[1]], target, lazy=token == "L")
    sb = descriptor([d[0] - reduced[1], d[1] - reduced[0]], target, lazy=token == "L")
    out = [
        min(int(sa.OutputDomain[0]), int(sb.OutputDomain[0])),
        max(int(sa.OutputDomain[1]), int(sb.OutputDomain[1])),
    ]
    assert out[0] >= -(2**19) and out[1] < 2**19
    return NS(
        Stage=s,
        Policy=token,
        Method=method,
        Boundary=boundary,
        Operand=NS(OutputDomain=np.array(d, dtype=np.int64)),
        StoreA=sa,
        StoreB=sb,
        Native=c,
        AddressesA=aa,
        AddressesB=bb,
        NativeBoundWidth=w,
        StoredDomain=np.array(out, dtype=np.int64),
        TwiddleIndices=zi,
        InputRepresentation="ORDINARY_RESIDUE",
        OutputRepresentation="ORDINARY_RESIDUE",
    )


def plan(tokens, banks):
    assert len(tokens) == 7 and all(t in TOKENS for t in tokens)
    entry = descriptor([-6658, 6657], [0, 3328])
    cost = ledger()
    accumulate(cost, entry.Cost, 256)
    stages, domain, prev = [], list(entry.OutputDomain), None
    for s, token in enumerate(tokens, 1):
        st = next_stage(s, token, prev, domain, banks)
        if s > 1:
            accumulate(cost, st.Boundary.Cost, 256)
        accumulate(cost, st.Native, 128)
        accumulate(cost, st.StoreA.Cost, 128)
        accumulate(cost, st.StoreB.Cost, 128)
        cost.Add += 128
        cost.Sub += 128
        stages.append(st)
        prev, domain = token, list(st.StoredDomain)
    exit_ = descriptor(domain, [0, 3328])
    accumulate(cost, exit_.Cost, 256)
    p = NS(
        Entry=entry,
        Stages=np.array(stages, dtype=object),
        Exit=exit_,
        Schedule="".join("B" if t in ("B0", "L", "C") else t for t in tokens),
        Variant="FIXED_QUOTIENT",
        StagePolicies=np.array(tokens, dtype=object),
        BoundaryPolicy="DIRECT_GENERIC_CANONICAL_V1",
    )
    assert cost.ModularMul == 896 and cost.NormalizationCalls == 3840
    return p, cost


def check_arch(a):
    assert set(a) == set(
        (
            "ALULatency AddressLatency Banks ButterflyUnits CastLatency ConstantPorts "
            "ConstantReadLatency DivII DivLatency Dividers MemoryReadLatency MemoryWordBits "
            "MulII MulLatency Multipliers NormalizationUnits ReducerOutputLatency"
        ).split()
    )
    assert all(type(v) == int and v >= 0 for v in a.values())
    assert a["Banks"] in (4, 8)
    assert all(
        a[k] > 0
        for k in (
            "ButterflyUnits",
            "NormalizationUnits",
            "Multipliers",
            "Dividers",
            "MulLatency",
            "MulII",
            "DivLatency",
            "DivII",
        )
    )
    assert {
        k: a[k]
        for k in (
            "ALULatency",
            "AddressLatency",
            "CastLatency",
            "ConstantPorts",
            "ConstantReadLatency",
            "MemoryReadLatency",
            "MemoryWordBits",
            "ReducerOutputLatency",
        )
    } == dict(
        ALULatency=1,
        AddressLatency=1,
        CastLatency=0,
        ConstantPorts=2,
        ConstantReadLatency=1,
        MemoryReadLatency=1,
        MemoryWordBits=20,
        ReducerOutputLatency=0,
    )


def reset_condition(a):
    check_arch(a)
    if a["MulII"] > a["MulLatency"] or a["DivII"] > a["DivLatency"]:
        raise ValueError("No simple DP reset theorem: residual issue reservation may survive")


def location(addr, banks):
    row, bank = divmod(addr, banks)
    high = row
    while high:
        bank ^= high % banks
        high //= banks
    return bank, row


class Builder:
    def __init__(self, a):
        check_arch(a)
        self.a = dict(a)
        self.nodes = {}
        self.parents = {}
        self.contexts = []
        self.native = []
        self.n = self.bf = self.nj = self.h = 0

    def put(self, kind, deps=(), duration=0):
        if isinstance(deps, int):
            deps = [deps]
        self.n += 1
        self.nodes[self.n] = dict(
            zip(FIELDS, [kind, self.h, self.bf, 0, -1, -1, -1, int(duration), 1, 0, 0, 0, 1, 0])
        )
        self.parents[self.n] = sorted(set(int(d) for d in deps if d > 0))
        return self.n

    def sem(self, i, sem, s1=0, s2=0, index=1, context=0):
        self.nodes[i].update(
            Semantic=sem, Source1=s1, Source2=s2, SourceIndex=index, Context=context
        )

    def mem(self, kind, addr, dep):
        a = self.put(7, dep, self.a["AddressLatency"])
        bank, row = location(int(addr), self.a["Banks"])
        self.nodes[a].update(Address=int(addr), Bank=bank, PhysicalRow=row)
        v = self.put(kind, a, self.a["MemoryReadLatency"] if kind == 1 else 1)
        self.nodes[v].update(Address=int(addr), Bank=bank, PhysicalRow=row)
        self.sem(v, 1 if kind == 1 else 2, 0 if kind == 1 else dep)
        return v

    def mul(self, dep, job=0):
        i = self.put(3, dep, self.a["MulLatency"])
        self.nodes[i].update(II=self.a["MulII"], NormJob=job)
        return i

    def norm(self, d, inp, index=1, existing=0):
        self.nj += 1
        job = self.nj
        lock = existing or self.put(10, inp)
        self.nodes[lock]["NormJob"] = job
        self.last_normal_lock = lock  # frozen MATLAB shared parent lock semantics
        c = d.Cost
        count = total(c) - c.Mul - c.Cast
        self.contexts.append(NS(Desc=d, Target=d.Target.copy(), Variant=d.Variant, UseV6=d.UseV6))
        context = len(self.contexts)

        def alu(dep, t):
            v = self.put(6, dep, t)
            self.nodes[v]["NormJob"] = job
            return v

        if c.Mul == 2:
            v = alu([lock, inp], 4 * self.a["ALULatency"] + self.a["CastLatency"])
            v = self.mul(v, job)
            v = alu(v, self.a["ALULatency"])
            v = self.mul(v, job)
            v = alu(v, (count - 5) * self.a["ALULatency"] + (c.Cast - 1) * self.a["CastLatency"])
        else:
            v = alu([lock, inp], count * self.a["ALULatency"] + c.Cast * self.a["CastLatency"])
        result = self.put(11, v)
        self.nodes[result]["NormJob"] = job
        self.sem(result, 4, inp, 0, index, context)
        return result

    def sweep(self, d, dependency):
        old = self.bf
        self.bf = 0
        ends = []
        for address in range(256):
            lock = self.put(10, dependency)
            v = self.mem(1, address, lock)
            v = self.norm(d, v, existing=lock)
            self.nodes[v]["Kind"] = 12
            w = self.mem(2, address, v)
            release = self.put(11, w)
            self.nodes[release]["NormJob"] = self.nj
            ends.append(release)
        self.bf = old
        return self.put(12, ends)

    def stage(self, st, barrier):
        self.h = int(st.Stage)
        ends = []
        al, cast = self.a["ALULatency"], self.a["CastLatency"]
        for aa, bb in zip(st.AddressesA, st.AddressesB):
            self.bf += 1
            lock = self.put(8, barrier)
            va, vb = self.mem(1, int(aa), lock), self.mem(1, int(bb), lock)
            if self.h > 1:
                va = self.norm(st.Boundary, va)
                vb = self.norm(st.Boundary, vb)
                lock = self.last_normal_lock  # preserve actual frozen constant dependency
            zi = 2 ** (self.h - 1) + int(aa) // (2 * 2 ** (8 - self.h))
            constant = self.put(4, lock, self.a["ConstantReadLatency"])
            self.nodes[constant]["Address"] = zi - 1
            self.sem(constant, 6, context=("barrett", "plantard", "kred").index(st.Method) + 1)
            v = self.mul([vb, constant])
            self.nodes[v].update(Source1=vb, Source2=constant)
            if st.Method == "barrett":
                v = self.mul(v)
                v = self.put(5, v, al + 2 * cast)
                v = self.mul(v)
                v = self.put(5, v, 2 * al + cast)
                v = self.mul(v)
                v = self.put(5, v, al)
            elif st.Method == "plantard":
                v = self.put(5, v, 2 * al + 3 * cast)
                v = self.mul(v)
                v = self.put(5, v, 3 * al + 2 * cast)
                v = self.mul(v)
                v = self.put(5, v, al + 2 * cast)
            else:
                v = self.put(5, v, 2 * al + 4 * cast)
                v = self.mul(v)
                v = self.put(13, v, self.a["DivLatency"])
                self.nodes[v]["II"] = self.a["DivII"]
                v = self.mul(v)
                v = self.put(5, v, 4 * al + 4 * cast)
                v = self.mul(v)
                v = self.put(5, v, 2 * al + cast)
                v = self.mul(v)
                v = self.put(5, v, al)
            v = self.put(5, v, cast + self.a["ReducerOutputLatency"])
            self.native.append(NS(Method=st.Method, Domain=st.Operand.OutputDomain.copy()))
            self.sem(v, 5, vb, constant, 1, len(self.native))
            sums = self.put(5, [va, v], 2 * al)
            self.sem(sums, 3, va, v)
            oa = self.norm(st.StoreA, sums, 1)
            ob = self.norm(st.StoreB, sums, 2)
            wa, wb = self.mem(2, int(aa), oa), self.mem(2, int(bb), ob)
            ends.append(self.put(9, [wa, wb]))
        barrier = self.put(12, ends)
        self.sem(barrier, 7, context=self.h)
        return barrier

    def model(self, final, p=None, cost=None, ntt=False):
        m = dict(
            arch=self.a,
            descriptors=self.nodes,
            parents=self.parents,
            edges=[(p, i) for i in self.parents for p in self.parents[i]],
            final=final,
            mapping="XOR",
            placement="STREAMED",
            bf_jobs=self.bf,
            norm_jobs=self.nj,
            ntt=ntt,
        )
        if p is not None:
            m["schedule"] = p.Schedule
        if cost is not None:
            m["ledger"] = vars(cost).copy()
        return m


def graph(p, a, cost):
    b = Builder(a)
    root = b.put(12)
    barrier = b.sweep(p.Entry, root)
    for st in p.Stages:
        barrier = b.stage(st, barrier)
    b.h = 8
    barrier = b.sweep(p.Exit, barrier)
    final = b.put(12, barrier)
    b.sem(final, 7, context=8)
    m = b.model(final, p, cost, True)
    g = NS(
        Nodes=np.array([list(v.values()) for v in b.nodes.values()], dtype=np.int64),
        Parents=list(b.parents.values()),
        Contexts=np.array(b.contexts, dtype=object),
        Native=np.array(b.native, dtype=object),
        BFJobs=b.bf,
        NormJobs=b.nj,
        Final=final,
        Plan=p,
        Mapping="XOR",
        Placement="STREAMED",
        Arch=NS(**a),
        Edges=np.array(m["edges"], dtype=np.int64),
    )
    return m, g


def phase_graph(h, component, a):
    reset_condition(a)
    b = Builder(a)
    b.h = h
    root = b.put(12)
    if h in (0, 8):
        final = b.sweep(component, root)
        if h == 8:
            final = b.put(12, final)
            b.sem(final, 7, context=8)
    else:
        final = b.stage(component, root)
    return b.model(final)


def family_bit(token):
    return 1 if token == "P" else 4 if token == "K" else 2


def state(stage, previous, domain, mask):
    return (int(stage), previous, int(domain[0]), int(domain[1]), int(mask))


def state_id(z):
    return "|".join(map(str, z))


def payload_from_mask(a, mask):
    base = (
        256 * a["MemoryWordBits"]
        + 52 * (5 * a["ButterflyUnits"] + 8 * a["NormalizationUnits"])
        + 16 * a["Banks"]
        + 52 * a["Multipliers"] * ((a["MulLatency"] + a["MulII"] - 1) // a["MulII"])
        + 52 * a["Dividers"] * ((a["DivLatency"] + a["DivII"] - 1) // a["DivII"])
        + 52 * a["ButterflyUnits"] * a["ReducerOutputLatency"]
    )
    return base + 4096 * bool(mask & 1) + 2048 * bool(mask & 2) + 2048 * bool(mask & 4)


def phase_key(h, component, a):
    # Includes complete semantic descriptors/targets and architecture, not only work.
    return identity(dict(Phase=h, Component=component, Architecture=a))


def decompose_events(model, events):
    """Return local temporal signatures; do not alter or execute a schedule."""
    result = {}
    byid = {r["ID"]: r for r in events}
    for h in range(9):
        ids = [i for i, v in model["descriptors"].items() if v["Stage"] == h]
        origin = min(byid[i]["Start"] for i in ids)
        finish = max(byid[i]["Finish"] for i in ids)
        # The standalone non-entry graph has one additional synthetic root.
        shift = 0 if h == 0 else 1
        result[h] = dict(
            Origin=origin,
            Finish=finish,
            Cycles=finish - origin,
            Temporal=[
                (i - ids[0] + 1 + shift, byid[i]["Start"] - origin, byid[i]["Finish"] - origin)
                for i in ids
            ],
        )
    return result
