"""Build the generic-exit experiments from arithmetic contracts. No result files as inputs."""

import csv
import gzip
import hashlib
import json
from copy import copy
from pathlib import Path
from types import SimpleNamespace as NS

import boundary_model
import model
import numpy as np
import search
import signed_atlas
from Independent_Python_Scheduler import schedule
from Independent_Validator import validate

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def write(p, x):
    p.write_text(json.dumps(x, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def banks():
    q = 3329
    # Positions 1..127 are used in the forward direction. Preserve the scale slot.
    z = [pow(17, int(format(i, "07b")[::-1], 2), q) for i in range(1, 128)] + [3303]
    M = 1 << 32
    return {
        k: np.array(v, dtype=np.int64)
        for k, v in dict(
            barrett=z,
            plantard=[((-M * t) % q) * pow(q, -1, M) % M for t in z],
            kred=[256 * t % q for t in z],
        ).items()
    }


def build(h, item, a):
    if h in (0, 8):
        return model.phase_graph(h, item, a)
    st = copy(item)
    if h > 1:
        st.Boundary = boundary_model.transform_descriptor(item.Boundary)
    b = boundary_model.ConversionBuilder(a)
    b.h = h
    final = b.stage(st, b.put(12))
    c = model.ledger()
    if h > 1:
        model.accumulate(c, st.Boundary.Cost, 256)
    for entry in (st.Native, st.StoreA.Cost, st.StoreB.Cost):
        model.accumulate(c, entry, 128)
    c.Add += 128
    c.Sub += 128
    graph = b.model(final, cost=c)
    ctx = NS(Contexts=b.contexts, Native=b.native, Arch=NS(**a))
    return boundary_model.bypass(graph, ctx, True)[0]


def validate_drained(g, events, t):
    v = validate(g, events, t)
    if v["issues"]:
        raise ValueError(v["issues"][:5])
    assert max(r["Finish"] for r in events) == t
    for r in events:
        if r["Kind"] in (1, 2, 3, 4, 5, 6, 7, 13):
            assert r["Start"] + (r["Duration"] if r["Kind"] in (5, 6) else r["II"]) <= t
    return v["checks"]


def run_unit(job):
    """Schedule each unique phase graph once within a resource configuration."""
    u, a, folder, save_traces, allowances = job
    out = Path(folder)
    model.reset_condition(a)
    base = model.payload_from_mask(a, 0)
    bank = banks()
    atlas, _, _ = signed_atlas.signed_atlas(a, bank)
    public = search.public(atlas)
    assert len(public["Transitions"]) == 760 and len(atlas["Components"]) == 261
    write(out / (u + "-atlas.json"), public)
    schedule_cache = {}
    costs = {}
    phases = []
    controls = []

    def charge(g, h, key, scope):
        # Identical serialized models share one local schedule, never a prior study's costs.
        digest = hashlib.sha256(json.dumps(g, separators=(",", ":")).encode()).hexdigest()
        if digest not in schedule_cache:
            events, s = schedule(g, "FIFO_READY")
            t = s["Cycles"]
            checks = validate_drained(g, events, t)
            trace = hashlib.sha256(
                json.dumps(
                    [[r["ID"], r["Start"], r["Finish"], r["Resource"]] for r in events],
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
            if save_traces:
                with gzip.open(
                    out / "traces" / (u + "-" + digest + ".json.gz"), "xt", compresslevel=2
                ) as f:
                    json.dump(
                        dict(graph=g, events=events, summary=s, checks=checks),
                        f,
                        separators=(",", ":"),
                    )
            schedule_cache[digest] = (t, trace)
        t, trace = schedule_cache[digest]
        phases.append([u, scope, h, key, t, digest, trace, len(g["descriptors"])])
        return t

    for key, (h, item) in atlas["Components"].items():
        costs[key] = charge(build(h, item, a), h, key, "optimized")
    for token in model.TOKENS:
        word = (token,) * 7
        plan, _ = model.plan(word, bank)
        entries = [plan.Entry, *plan.Stages, plan.Exit]
        original_costs = [
            charge(model.phase_graph(h, item, a), h, token, "original")
            for h, item in enumerate(entries)
        ]
        keys, _ = search.path(atlas, word)
        optimized_costs = [costs[k] for k in keys]
        controls.append(
            [u, token, sum(original_costs), sum(optimized_costs), *original_costs, *optimized_costs]
        )
    with (out / (u + "-phases.csv")).open("w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(
            ["unit", "scope", "phase", "key", "cycles", "graph_sha256", "trace_sha256", "nodes"]
        )
        w.writerows(phases)
    print(u, "simulated", len(schedule_cache), "unique graphs", flush=True)
    import selection

    stats = selection.run(u, public, costs, base, out, tuple(allowances))
    return (
        u,
        controls,
        dict(base=base, graphs=len(schedule_cache), classes=len(costs), search=stats),
    )
