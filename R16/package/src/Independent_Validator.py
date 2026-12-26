"""Independent saved-event feasibility checker. Never calls a MATLAB function.

Core uses Python's standard library. Optional MAT adapter uses scipy.io.loadmat
read-only for numeric Nodes/Edges and cell Parents; no MATLAB objects executed.
This validates a supplied schedule, not its optimality or arithmetic outputs.
"""

import argparse
import collections
import copy
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

FIELDS = [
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
]


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def address_map(addr, banks, mode):
    row, low = divmod(addr, banks)
    if mode == "XOR":
        high = row
        while high:
            low ^= high % banks
            high //= banks
    elif mode != "MODULO":
        raise ValueError("Unsupported bank mapping")
    return low, row


def load_saved(graph_path, events_path):
    import numpy as np
    from scipy.io import loadmat

    try:
        raw = loadmat(str(graph_path), squeeze_me=True, struct_as_record=False)
    except NotImplementedError:
        return load_hdf_saved(graph_path, events_path)
    g = raw["g"]
    arch = {k: int(getattr(g.Arch, k)) for k in g.Arch._fieldnames}
    nodes = np.atleast_2d(g.Nodes)
    parents = {i + 1: [int(x) for x in np.asarray(p).reshape(-1)] for i, p in enumerate(g.Parents)}
    edges = [(int(a), int(b)) for a, b in np.atleast_2d(g.Edges)]
    events = []
    for row in read_csv(events_path):
        # Do not silently round nonintegral descriptors or timestamps.
        parsed = {}
        for key, value in row.items():
            z = float(value)
            if not math.isfinite(z) or z != int(z):
                raise ValueError("Nonintegral " + key)
            parsed[key] = int(z)
        events.append(parsed)
    model = {
        "arch": arch,
        "parents": parents,
        "edges": edges,
        "final": int(g.Final),
        "mapping": str(g.Mapping),
        "placement": str(g.Placement),
        "descriptors": {
            i + 1: dict(zip(FIELDS, [int(x) for x in row])) for i, row in enumerate(nodes)
        },
        "bf_jobs": int(g.BFJobs),
        "norm_jobs": int(g.NormJobs),
        "schedule": str(g.Plan.Schedule),
        "ntt": True,
    }
    ledger = raw.get("cost")
    if ledger is not None:
        model["ledger"] = {k: int(getattr(ledger, k)) for k in ledger._fieldnames}
    return model, events


def load_hdf_saved(graph_path, events_path):
    """Read only the declared numeric/char/cell fields of a v7.3 MAT file."""
    lib = Path(__file__).resolve().parent / "reader_dependencies" / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    import h5py
    import numpy as np

    with h5py.File(str(graph_path), "r") as f:
        g = f["g"]
        scalar = lambda d: int(np.asarray(d).reshape(-1)[0])
        char = lambda d: "".join(chr(int(x)) for x in np.asarray(d).T.reshape(-1))
        nodes = np.asarray(g["Nodes"]).T
        parents = {}
        for i, ref in enumerate(np.asarray(g["Parents"]).reshape(-1)):
            p = f[ref]
            parents[i + 1] = (
                []
                if p.attrs.get("MATLAB_empty", 0)
                else [int(x) for x in np.asarray(p).reshape(-1)]
            )
        model = dict(
            arch={k: scalar(g["Arch"][k]) for k in g["Arch"]},
            parents=parents,
            edges=[tuple(int(x) for x in row) for row in np.asarray(g["Edges"]).T],
            final=scalar(g["Final"]),
            mapping=char(g["Mapping"]),
            placement=char(g["Placement"]),
            descriptors={
                i + 1: dict(zip(FIELDS, [int(x) for x in row])) for i, row in enumerate(nodes)
            },
            bf_jobs=scalar(g["BFJobs"]),
            norm_jobs=scalar(g["NormJobs"]),
            schedule=char(g["Plan"]["Schedule"]),
            ntt=True,
            ledger={k: scalar(f["cost"][k]) for k in f["cost"]},
        )
    events = []
    for row in read_csv(events_path):
        parsed = {}
        for key, value in row.items():
            z = float(value)
            if not math.isfinite(z) or z != int(z):
                raise ValueError("Nonintegral " + key)
            parsed[key] = int(z)
        events.append(parsed)
    return model, events


def validate(model, events, reported_cycles=None):
    issues = []
    checks = collections.Counter()

    def fail(code, text):
        issues.append({"Code": code, "Detail": str(text)})

    def test(condition, code, text):
        checks[code] += 1
        if not condition:
            fail(code, text)

    a = model["arch"]
    n = len(events)
    byid = {e["ID"]: e for e in events}
    if len(byid) != n or set(byid) != set(range(1, n + 1)):
        fail("SCHEMA", "IDs must be unique complete 1..N")
        return {"issues": issues, "checks": dict(checks)}
    for e in events:
        i = e["ID"]
        k = e["Kind"]
        s = e["Start"]
        f = e["Finish"]
        d = e["Duration"]
        test(1 <= k <= 13, "SCHEMA", "kind @" + str(i))
        test(all(isinstance(v, int) for v in e.values()), "INTEGER", "fields @" + str(i))
        test(s >= 0 and d >= 0 and f - s == d, "DURATION", i)
        test(0 <= e["Stage"] <= 8 and e["II"] >= 1, "SCHEMA", "phase/II @" + str(i))
        if "descriptors" in model:
            test(all(e[x] == model["descriptors"][i][x] for x in FIELDS), "DESCRIPTOR", i)
        expected = {
            1: (a["MemoryReadLatency"], 1),
            2: (1, 1),
            3: (a["MulLatency"], a["MulII"]),
            4: (a["ConstantReadLatency"], 1),
            7: (a["AddressLatency"], 1),
            8: (0, 1),
            9: (0, 1),
            10: (0, 1),
            11: (0, 1),
            12: (0, 1),
            13: (a["DivLatency"], a["DivII"]),
        }
        if k in expected:
            test((d, e["II"]) == expected[k], "ARCH_TIMING", i)
        if k in (5, 6):
            test(e["II"] == 1, "ARCH_TIMING", "private ALU descriptor II @" + str(i))
        capacity = {
            1: a["Banks"],
            2: a["Banks"],
            3: a["Multipliers"],
            4: a["ConstantPorts"],
            5: a["ButterflyUnits"],
            6: a["NormalizationUnits"],
            7: 2 * a["Banks"],
            8: a["ButterflyUnits"],
            9: a["ButterflyUnits"],
            10: a["NormalizationUnits"],
            11: a["NormalizationUnits"],
            12: 0,
            13: a["Dividers"],
        }.get(k, 0)
        test(e["Resource"] == 0 if k == 12 else 1 <= e["Resource"] <= capacity, "RESOURCE_RANGE", i)
    edges = []
    children = collections.defaultdict(list)
    degree = {i: 0 for i in byid}
    for v in byid:
        pp = model["parents"].get(v, [])
        test(len(pp) == len(set(pp)), "DAG_SCHEMA", "duplicate parents @" + str(v))
        for u in pp:
            if u not in byid or u == v:
                fail("DAG_SCHEMA", (u, v))
                continue
            edges.append((u, v))
            children[u].append(v)
            degree[v] += 1
            test(byid[u]["Finish"] <= byid[v]["Start"], "PRECEDENCE", (u, v))
        if "Ready" in byid[v]:
            ready = max([byid[p]["Finish"] for p in pp if p in byid] or [0])
            test(
                byid[v]["Ready"] == ready and byid[v]["ReadyWait"] == byid[v]["Start"] - ready,
                "READY_METADATA",
                v,
            )
        for field in ("Source1", "Source2"):
            u = byid[v].get(field, 0)
            if u:
                test(
                    u in byid and byid[u]["Finish"] <= byid[v]["Start"],
                    "OPERAND_AVAILABILITY",
                    (u, v),
                )
    test(set(edges) == set(model.get("edges", edges)), "DAG_SCHEMA", "Edges versus Parents")
    queue = collections.deque(i for i in byid if degree[i] == 0)
    visited = 0
    while queue:
        u = queue.popleft()
        visited += 1
        for v in children[u]:
            degree[v] -= 1
            if degree[v] == 0:
                queue.append(v)
    test(visited == n, "DAG_ACYCLIC", "Kahn traversal")
    # Reservations and issue intervals are different: pipelined units use II,
    # private ALUs occupy their lane for the entire operation duration.
    groups = collections.defaultdict(list)
    for e in events:
        if e["Kind"] in (1, 2, 3, 4, 5, 6, 7, 13):
            groups[(e["Kind"], e["Resource"])].append(e)
    for (k, r), group in groups.items():
        group.sort(key=lambda e: (e["Start"], e["ID"]))
        for p, q in zip(group, group[1:]):
            end = p["Finish"] if k in (5, 6) else p["Start"] + p["II"]
            code = {1: "READ_PORT", 2: "WRITE_PORT", 3: "MULTIPLIER_II", 13: "DIVIDER_II"}.get(
                k, "RESOURCE_OVERBOOK"
            )
            test(q["Start"] >= end, code, (p["ID"], q["ID"], r))
    ownership = {}
    intervals = []
    for acquire, release, field, cap in (
        (8, 9, "BFJob", a["ButterflyUnits"]),
        (10, 11, "NormJob", a["NormalizationUnits"]),
    ):
        starts = collections.defaultdict(list)
        ends = collections.defaultdict(list)
        for e in events:
            if e["Kind"] == acquire:
                starts[e[field]].append(e)
            if e["Kind"] == release:
                ends[e[field]].append(e)
        test(set(starts) == set(ends), "FRAME_PAIRING", field)
        perunit = collections.defaultdict(list)
        for job in set(starts) | set(ends):
            if job <= 0 or len(starts[job]) != 1 or len(ends[job]) != 1:
                fail("FRAME_PAIRING", (field, job))
                continue
            p = starts[job][0]
            q = ends[job][0]
            test(p["Resource"] == q["Resource"], "OWNERSHIP_RELEASE", (p["ID"], q["ID"]))
            test(
                p["Stage"] == q["Stage"] and p["Finish"] <= q["Start"],
                "OWNERSHIP_INTERVAL",
                (p["ID"], q["ID"]),
            )
            ownership[(field, job)] = (p, q)
            perunit[p["Resource"]].append((p["Start"], q["Finish"], job))
            intervals.append(
                {
                    "Pool": field,
                    "Job": job,
                    "Resource": p["Resource"],
                    "Start": p["Start"],
                    "Finish": q["Finish"],
                }
            )
        for r, xx in perunit.items():
            xx.sort()
            for p, q in zip(xx, xx[1:]):
                test(q[0] >= p[1], "FRAME_OVERBOOK", (field, r, p, q))
        expected = model.get("bf_jobs" if field == "BFJob" else "norm_jobs")
        if expected is not None:
            test(
                set(starts) == set(range(1, expected + 1)), "FRAME_PAIRING", "job coverage " + field
            )
    for e in events:
        k = e["Kind"]
        for field in ("BFJob", "NormJob"):
            job = e[field]
            # BFJob is also inherited by phase-marker nodes, which do not
            # own a private lane; only executable operations are checked.
            if not job or k not in (1, 2, 3, 4, 5, 6, 7, 13):
                continue
            pair = ownership.get((field, job))
            if pair is None:
                fail("OWNER_MISSING", (field, e["ID"]))
                continue
            p, q = pair
            test(
                p["Finish"] <= e["Start"] and e["Finish"] <= q["Start"],
                "OWNER_CONTAINMENT",
                (field, e["ID"]),
            )
            if (k == 5 and field == "BFJob") or (k == 6 and field == "NormJob"):
                test(e["Resource"] == p["Resource"], "PRIVATE_ALU_BINDING", e["ID"])
        if k == 5:
            test(e["BFJob"] > 0, "OWNER_MISSING", e["ID"])
        if k == 6:
            test(e["NormJob"] > 0, "OWNER_MISSING", e["ID"])
    # Bank mapping and persistent-cell hazards are checked independently.
    memory = collections.defaultdict(list)
    count = collections.Counter()
    for e in events:
        k = e["Kind"]
        if k in (1, 2, 7):
            addr = e["Address"]
            good = 0 <= addr < 256
            test(good, "MEMORY_ADDRESS", e["ID"])
            if good:
                bank, row = address_map(addr, a["Banks"], model["mapping"])
                test((bank, row) == (e["Bank"], e["PhysicalRow"]), "BANK_MAPPING", e["ID"])
            if k in (1, 2):
                test(e["Resource"] == e["Bank"] + 1, "BANK_RESOURCE", e["ID"])
                memory[addr].append(e)
                count[(e["Stage"], k, addr)] += 1
    for addr, mm in memory.items():
        mm.sort(key=lambda e: (e["Start"], e["ID"]))
        # Every earlier access to the same cell must finish before a write;
        # every read must follow completion of the preceding write.
        last_write = -1
        latest_prior_finish = -1
        for e in mm:
            required = latest_prior_finish if e["Kind"] == 2 else last_write
            test(e["Start"] >= required, "CELL_HAZARD", (addr, e["ID"]))
            latest_prior_finish = max(latest_prior_finish, e["Finish"])
            if e["Kind"] == 2:
                last_write = e["Finish"]
    phases = sorted(set(e["Stage"] for e in events))
    phase_rows = []
    for h in phases:
        xx = [e for e in events if e["Stage"] == h]
        phase_rows.append(
            {
                "Stage": h,
                "Start": min(e["Start"] for e in xx),
                "Finish": max(e["Finish"] for e in xx),
            }
        )
        if model.get("ntt"):
            # This auditor deliberately supports only STREAMED historical cases.
            test(model["placement"] == "STREAMED", "SUPPORTED_MODE", model["placement"])
            for kind in (1, 2):
                test(
                    all(count[(h, kind, addr)] == 1 for addr in range(256)),
                    "MEMORY_COVERAGE",
                    (h, kind),
                )
    for old, new in zip(phase_rows, phase_rows[1:]):
        test(new["Start"] >= old["Finish"], "PHASE_DRAIN", (old["Stage"], new["Stage"]))
    # Check that phase drains are structural, not only coincidental timings.
    if model.get("ntt"):
        for old, new in zip(phases, phases[1:]):
            boundary = [
                e
                for e in events
                if e["Stage"] == old
                and e["Kind"] == 12
                and e.get("Semantic") == 7
                and e.get("Context") == old
            ]
            if old == 0:
                boundary = [
                    e
                    for e in events
                    if e["Stage"] == 0
                    and e["Kind"] == 12
                    and len(model["parents"].get(e["ID"], [])) == 256
                ]
            test(len(boundary) == 1, "PHASE_BARRIER", "phase " + str(old))
            if len(boundary) == 1:
                root = boundary[0]["ID"]
                reachable = {root}
                qq = collections.deque([root])
                while qq:
                    for v in children[qq.popleft()]:
                        if v not in reachable:
                            reachable.add(v)
                            qq.append(v)
                test(
                    all(e["ID"] in reachable for e in events if e["Stage"] == new),
                    "PHASE_BARRIER",
                    "all next-phase nodes descend from " + str(root),
                )
    final = model["final"]
    span = max(e["Finish"] for e in events)
    test(final in byid and byid[final]["Finish"] == span, "FINAL_COMPLETION", final)
    if final in byid:
        ancestors = {final}
        qq = [final]
        while qq:
            for p in model["parents"].get(qq.pop(), []):
                if p not in ancestors:
                    ancestors.add(p)
                    qq.append(p)
        test(len(ancestors) == n, "FINAL_COVERAGE", "all nodes precede final")
    if reported_cycles is not None:
        test(span == reported_cycles, "MAKESPAN", (span, reported_cycles))
    if model.get("ledger"):
        c = model["ledger"]
        counts = collections.Counter(e["Kind"] for e in events)
        for k, label in ((3, "Mul"), (13, "Division"), (4, "Lookup"), (10, "NormalizationCalls")):
            test(counts[k] == c[label], "LEDGER", (k, label))
        additive = [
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
        ]
        nonmul = (
            sum(c.get(k, 0) for k in additive) - c["Mul"] - c["Division"] - c["Cast"] - c["Lookup"]
        )
        expected = (
            nonmul * a["ALULatency"]
            + c["Cast"] * a["CastLatency"]
            + model["bf_jobs"] * a["ReducerOutputLatency"]
        )
        test(
            sum(e["Duration"] for e in events if e["Kind"] in (5, 6)) == expected,
            "ALU_LEDGER",
            expected,
        )
    return {
        "issues": issues,
        "checks": dict(checks),
        "cycles": span,
        "nodes": n,
        "edges": len(edges),
        "phases": phase_rows,
        "ownership_intervals": intervals,
    }


def fixture():
    a = dict(
        ButterflyUnits=1,
        NormalizationUnits=1,
        Multipliers=1,
        Dividers=1,
        Banks=4,
        ConstantPorts=2,
        MulLatency=2,
        MulII=1,
        DivLatency=4,
        DivII=4,
        MemoryReadLatency=1,
        ConstantReadLatency=1,
        AddressLatency=1,
    )
    rows = []
    parents = {}

    def put(k, t, d, r=0, bf=0, norm=0, pp=(), phase=0, addr=-1):
        i = len(rows) + 1
        e = dict(zip(FIELDS, [k, phase, bf, norm, addr, -1, -1, d, 1, 0, 0, 0, 1, 0]))
        if k in (1, 2, 7):
            e["Bank"], e["PhysicalRow"] = address_map(addr, 4, "XOR")
        if k == 3:
            e["II"] = 1
        if k == 13:
            e["II"] = 4
        e.update(ID=i, Start=t, Finish=t + d, Resource=r)
        rows.append(e)
        parents[i] = list(pp)
        return i

    put(12, 0, 0)
    put(8, 0, 0, 1, bf=1, pp=(1,))
    put(7, 0, 1, 1, bf=1, pp=(2,), addr=0)
    put(1, 1, 1, 1, bf=1, pp=(3,), addr=0)
    put(4, 0, 1, 1, bf=1, pp=(2,))
    put(3, 2, 2, 1, bf=1, pp=(4, 5))
    put(10, 4, 0, 1, bf=1, norm=1, pp=(6,))
    put(6, 4, 1, 1, bf=1, norm=1, pp=(7, 6))
    put(11, 5, 0, 1, bf=1, norm=1, pp=(8,))
    put(5, 5, 1, 1, bf=1, pp=(9,))
    put(13, 6, 4, 1, bf=1, pp=(10,))
    put(7, 10, 1, 1, bf=1, pp=(11,), addr=0)
    put(2, 11, 1, 1, bf=1, pp=(12,), addr=0)
    put(9, 12, 0, 1, bf=1, pp=(13,))
    put(12, 12, 0, pp=(14,))
    put(12, 12, 0, pp=(15,), phase=1)
    put(4, 12, 1, 1, pp=(16,), phase=1)
    put(12, 13, 0, pp=(17,), phase=1)
    return dict(
        arch=a, parents=parents, final=18, mapping="XOR", placement="STREAMED", ntt=False
    ), rows


def self_tests(out):
    cases = []

    def run(name, expected, mutate=None):
        m, e = fixture()
        if mutate:
            mutate(m, e)
        result = validate(m, e, 13)
        codes = sorted(set(x["Code"] for x in result["issues"]))
        passed = (not codes) if expected == "VALID" else expected in codes
        cases.append(
            dict(
                Test=name,
                Expected=expected,
                DetectedCodes=";".join(codes),
                PASS=passed,
                EvidenceType="SYNTHETIC_VALIDATOR_TEST_NOT_NTT_EXPERIMENT",
            )
        )

    def move(e, i, t):
        e[i - 1].update(Start=t, Finish=t + e[i - 1]["Duration"])

    def clone(m, e, i, t):
        q = copy.deepcopy(e[i - 1])
        q.update(ID=len(e) + 1, Start=t, Finish=t + q["Duration"])
        e.append(q)
        m["parents"][q["ID"]] = m["parents"][i][:]
        m["parents"][m["final"]].append(q["ID"])

    run("Manually specified valid fixture; makespan13", "VALID")
    run("Dependency finishes too late", "PRECEDENCE", lambda m, e: move(e, 6, 1))
    run("Constant resource overbooked", "RESOURCE_OVERBOOK", lambda m, e: clone(m, e, 5, 0))
    run(
        "Release uses wrong frame",
        "OWNERSHIP_RELEASE",
        lambda m, e: (m["arch"].update(ButterflyUnits=2), e[13].update(Resource=2)),
    )
    run("Early frame release", "OWNER_CONTAINMENT", lambda m, e: move(e, 14, 9))
    run("Memory read port collision", "READ_PORT", lambda m, e: clone(m, e, 4, 1))
    run("Multiplier II violated", "MULTIPLIER_II", lambda m, e: clone(m, e, 6, 2))
    run("Divider II violated", "DIVIDER_II", lambda m, e: clone(m, e, 11, 7))
    run("Invalid phase boundary", "PHASE_DRAIN", lambda m, e: move(e, 17, 11))
    run("Invalid event duration", "DURATION", lambda m, e: e[3].update(Finish=3))
    run("Incorrect recorded II", "ARCH_TIMING", lambda m, e: e[10].update(II=1))
    run("Incorrect bank mapping", "BANK_MAPPING", lambda m, e: e[3].update(Bank=1, Resource=2))
    run("Wrong reported makespan", "MAKESPAN", lambda m, e: move(e, 18, 14))
    run("Pipelined multiply overlap allowed at II1", "VALID", lambda m, e: clone(m, e, 6, 3))
    run(
        "Simultaneous separate read and write ports to distinct cells",
        "VALID",
        lambda m, e: (
            clone(m, e, 13, 1),
            e[-1].update(Address=5, Bank=0, PhysicalRow=1, BFJob=0),
            m["parents"].__setitem__(len(e), [1]),
        ),
    )
    run(
        "Private ALU bound to wrong frame",
        "PRIVATE_ALU_BINDING",
        lambda m, e: (m["arch"].update(ButterflyUnits=2), e[9].update(Resource=2)),
    )

    def extra_frame(m, e, start, end):
        ac = copy.deepcopy(e[1])
        ac.update(ID=len(e) + 1, BFJob=2, Start=start, Finish=start)
        e.append(ac)
        m["parents"][ac["ID"]] = [1]
        re = copy.deepcopy(e[13])
        re.update(ID=len(e) + 1, BFJob=2, Start=end, Finish=end)
        e.append(re)
        m["parents"][re["ID"]] = [ac["ID"]]
        m["parents"][m["final"]].append(re["ID"])

    run("Overlapping frame reservations", "FRAME_OVERBOOK", lambda m, e: extra_frame(m, e, 0, 12))
    run("Memory write port collision", "WRITE_PORT", lambda m, e: clone(m, e, 13, 11))
    run(
        "Same-cell read/write hazard on separate ports",
        "CELL_HAZARD",
        lambda m, e: (
            clone(m, e, 13, 1),
            e[-1].update(BFJob=0),
            m["parents"].__setitem__(len(e), [1]),
        ),
    )
    run(
        "Frame reusable at exact release timestamp", "VALID", lambda m, e: extra_frame(m, e, 12, 12)
    )
    write_csv(out / "Validator_Self_Test_Results.csv", cases)
    if not all(x["PASS"] for x in cases):
        raise AssertionError("Validator self-test failed")
    return cases


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--graph")
    p.add_argument("--events")
    p.add_argument("--cycles", type=int)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    out = Path(args.output)
    if args.self_test:
        self_tests(out)
    else:
        model, events = load_saved(args.graph, args.events)
        result = validate(model, events, args.cycles)
        (out / "Single_Schedule_Validation.json").write_text(json.dumps(result, indent=2))
        print("PASS" if not result["issues"] else "FAIL")
