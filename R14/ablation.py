"""Compare matched exit rules, boundary conversion and identity bypass on pinned inputs."""

import collections
import csv
import gzip
import hashlib
import itertools
import json
import os
import sys
from pathlib import Path

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
evidence_dir = Path(__file__).resolve().parent / "evidence"
input_root = Path(sys.argv[1]).resolve()
python_dir = Path(sys.executable).parent
dll = os.add_dll_directory(str(python_dir / "Library/bin"))
sys.path.append(str(python_dir / "Lib/site-packages"))
import numpy as np

pins = json.loads((evidence_dir / "before.json").read_text())


def path(s):
    (k,) = [key for key in pins if key.startswith("inputs/") and key.endswith(s)]
    p = (input_root / Path(k).relative_to("inputs")).resolve()
    assert p.is_relative_to(input_root)
    assert hashlib.sha256(p.read_bytes()).hexdigest() == pins[k]
    return p


def read(s):
    return json.loads(path(s).read_text())


def table(n, rows):
    with (evidence_dir / n).open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def pack(n, x):
    with gzip.open(evidence_dir / n, "xt") as f:
        json.dump(x, f, separators=(",", ":"))


src = [
    path("/" + n + ".py")
    for n in ["model", "Independent_Python_Scheduler", "Independent_Validator"]
]
sys.path.extend(str(p.parent) for p in src)
import Independent_Python_Scheduler as sched
import Independent_Validator as validator
import model

assert [Path(m.__file__).resolve() for m in [model, sched, validator]] == src
print(sys.version, np.__version__, src, flush=True)


class Sweep(model.Builder):
    def norm(self, d, inp, index=1, existing=0):
        assert self.h == 8 and existing
        self.nj += 1
        j = self.nj
        self.nodes[existing]["NormJob"] = j

        def alu(dep, t):
            v = self.put(6, dep, t * self.a["ALULatency"])
            self.nodes[v]["NormJob"] = j
            return v

        if d == "reciprocal":
            p = self.mul([existing, inp], j)
            m = alu(p, 2)
            v = alu(self.mul(m, j), 1)
        else:
            assert d == "lazy"
            v = alu([existing, inp], 4)
        end = self.put(11, v)
        self.nodes[end]["NormJob"] = j
        self.sem(end, 4, inp, 0, index, j)
        return end


def measure(u, a, d):
    model.reset_condition(a)
    b = Sweep(a)
    b.h = 8
    last = b.put(12, b.sweep(d, b.put(12)))
    b.sem(last, 7, context=8)
    g = b.model(last)
    ev, s = sched.schedule(g, "FIFO_READY")
    t = s["Cycles"]
    ck = validator.validate(g, ev, t)
    assert not ck["issues"], ck["issues"][:3]
    assert g["norm_jobs"] == 256 and max(e["Finish"] for e in ev) == t
    assert all(
        sorted(e["Address"] for e in ev if e["Kind"] == k) == list(range(256)) for k in [1, 2]
    )
    assert all(
        e["Start"] + (e["Duration"] if e["Kind"] == 6 else e["II"]) <= t
        for e in ev
        if e["Kind"] in (1, 2, 3, 6, 7)
    )
    pack(u + "-" + d + ".json.gz", dict(graph=g, events=ev, summary=s, validation=ck))
    return t


def rule(l, h):
    return "identity" if (l, h) == (0, 3328) else "lazy" if (l, h) == (0, 3355) else "reciprocal"


def check(l, h):
    d = rule(l, h)
    z = np.arange(l, h + 1, dtype=np.int64)
    if d == "identity":
        r = z
    elif d == "lazy":
        t = z - 3329
        r = t + ((t >> 13) & 3329)
    else:
        m = (20159 * z + 1788) >> 26
        assert np.array_equal(m, z // 3329)
        r = z - 3329 * m
    assert np.array_equal(r, z % 3329)
    return dict(
        lo=l,
        hi=h,
        rule=d,
        cases=len(z),
        minimum=int(r.min()),
        maximum=int(r.max()),
        sha256=hashlib.sha256(r.astype("<i8").tobytes()).hexdigest(),
    )


def run(i):
    u = "U" + str(i)
    s = "paper1_signed_shift_fullspace_v1_20261107T135641654729Z/" + u + "/"
    f = "paper1_boundary_certified_fullspace_v1_20261108T071200333739Z/" + u + "/"
    A = read(s + "Transition_Atlas.json")
    reg = read(s + "Phase_Registry.json")
    old = read(s + "Qualified_Phase_Costs.json")
    comp = read(f + "COMPLETE.json")
    a = comp["Architecture"]
    cap = comp["Caps"]["Intermediate"]
    assert cap - comp["Caps"]["Tight"] == 4096
    q = read(f + "Phase_Qualification.json")
    assert q["PASS"]
    classes = q["PhaseClasses"]
    assert set(classes) == set(reg) == set(old)
    switches = {}
    domains = set()
    for k, v in classes.items():
        h = v["Phase"]
        p = v.get("Proof", {})
        c = bool(p.get("ConvertedJobs"))
        b = bool(p.get("IdentityBypasses"))
        assert not (c and b)
        if not (c or b):
            assert v["Cycles"] == old[k]
        if h == 8:
            domains.add(tuple(reg[k]["Component"]["InputDomain"]))
        switches[k] = "C" if c else "B" if b else "-"
        phases.append(dict(unit=u, key=k, phase=h, switch=switches[k], off=old[k], on=v["Cycles"]))
    assert collections.Counter(switches.values()) == {"C": 72, "B": 85, "-": 104}
    if i == 0:
        assert len(domains) == 15
        table("domains.csv", [check(*d) for d in sorted(domains)])
    else:
        assert domains == known
    known.update(domains)
    times = {d: measure(u, a, d) for d in ("lazy", "reciprocal")}
    print(u, cap, times, flush=True)
    terms = {}
    for state, k in A["Terminals"].items():
        l, h = reg[k]["Component"]["InputDomain"]
        d = rule(l, h)
        t = times.get(d, old[k])
        terms[state] = (k, t)
        exits.append(dict(unit=u, state=state, lo=l, hi=h, rule=d, generic=old[k], specialized=t))
    E = {(x["From"], x["Token"]): (x["To"], x["PhaseKey"]) for x in A["Transitions"]}
    assert len(E) == 760
    # Build the four stage/entry/exit components along each archived policy.
    parts = []
    names = []
    ids = []
    bits = []
    pure = []
    seen = set()
    with gzip.open(path(f + "All_Policies.csv.gz"), "rt") as fp:
        for r in csv.DictReader(fp):
            word = r["Policy"]
            tok = word.split("|")
            state = A["Initial"]
            keys = [A["EntryKey"]]
            for t in tok:
                state, k = E[state, t]
                keys.append(k)
            k, ex = terms[state]
            keys.append(k)
            on = [classes[k]["Cycles"] for k in keys]
            assert on == [int(r["Phase%dCycles" % j]) for j in range(9)] and sum(on) == int(
                r["Cycles"]
            )
            cb = [
                sum(classes[k]["Cycles"] - old[k] for k in keys if switches[k] == x) for x in "CB"
            ]
            off = sum(old[k] for k in keys)
            assert off + sum(cb) == sum(on)
            parts.append((off, *cb, ex - on[-1], on[-2], on[-1]))
            names.append(word)
            ids.append(r["CandidateID"])
            pure.append(len(set(tok)) == 1)
            bits.append([int(r["FullTableBits"]), int(r["StageSlicedBits"])])
            assert all(
                (bits[-1][j] <= cap) == (r["Intermediate" + n + "Eligible"] == "True")
                for j, n in enumerate(["FullTable", "StageSliced"])
            )
            seen.add(tuple(tok))
    assert len(seen) == len(names) == 78125 and len(set(ids)) == 78125
    arr = np.array(parts, dtype=np.int64)
    bits = np.array(bits)
    pure = np.array(pure)
    masks = bits <= cap
    ok = masks.any(axis=1)
    assert ok.all() or ok.sum() > 0
    idx = [names.index("|".join(x)) for x in ["PPPPPPP", "LLLLLLL", "PPPPPPL"]]
    assert all(ok[idx])
    if i == 0:
        assert arr[idx[2], 4] - arr[idx[0], 4] == 502 and arr[idx[0], 5] - arr[idx[2], 5] == 2184
    with gzip.open(evidence_dir / (u + "-costs.csv.gz"), "xt", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(
            [
                "id",
                "policy",
                "full_bits",
                "sliced_bits",
                "all_off",
                "converter_delta",
                "bypass_delta",
                "exit_delta",
                "baseline_stage7",
                "generic_exit",
            ]
        )
        w.writerows((ids[j], names[j], *bits[j], *parts[j]) for j in range(len(names)))
    for e, c, b in itertools.product([0, 1], repeat=3):
        cost = arr[:, 0] + c * arr[:, 1] + b * arr[:, 2] + e * arr[:, 3]
        rec = dict(
            unit=u,
            exit=e,
            converter=c,
            bypass=b,
            cap=cap,
            words=int(ok.sum()),
            pairs=int(masks.sum()),
        )
        for name, mask in [("all", ok), ("pure", ok & pure), ("mixed", ok & ~pure)]:
            best = int(cost[mask].min())
            tops = np.flatnonzero(mask & (cost == best))
            order = sorted(
                (int(bits[j, l]), ids[j], ["FullTable", "StageSliced"][l], names[j])
                for j in tops
                for l in [0, 1]
                if masks[j, l]
            )
            for size, ident, layout, word in order:
                ties.append(
                    dict(
                        unit=u,
                        exit=e,
                        converter=c,
                        bypass=b,
                        scope=name,
                        policy=word,
                        id=ident,
                        layout=layout,
                        bits=size,
                        cycles=best,
                    )
                )
            rec[name] = order[0][3].replace("|", "")
            rec[name + "_cycles"] = best
            rec[name + "_ties"] = len(order)
            rec[name + "_words"] = len(tops)
        rec.update(
            P=int(cost[idx[0]]),
            L=int(cost[idx[1]]),
            P6L=int(cost[idx[2]]),
            mixed_gain=rec["pure_cycles"] - rec["mixed_cycles"],
            gain_pct=round(
                100 * (rec["pure_cycles"] - rec["mixed_cycles"]) / rec["pure_cycles"], 6
            ),
        )
        results.append(rec)
    print(u, results[-1], flush=True)


known = set()
phases = []
results = []
exits = []
ties = []
for i in range(8):
    run(i)
for n, x in [("results", results), ("phase_switches", phases), ("exits", exits), ("ties", ties)]:
    table(n + ".csv", x)
print("PASS", len(results), len(ties))
