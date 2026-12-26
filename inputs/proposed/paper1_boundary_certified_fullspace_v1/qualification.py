"""Qualify exact optimized phase graphs and full-transform witnesses."""

from copy import copy
from pathlib import Path
from types import SimpleNamespace as NS

from boundary_checks import check_conversion, prove, replay
from boundary_model import ConversionBuilder, bypass, plans, transform_descriptor
from boundary_model import graph as converted_graph
from checks import event_reset_check
from independent_packed import verify_binding
from Independent_Python_Scheduler import schedule
from Independent_Validator import validate
from model import (
    Builder,
    accumulate,
    graph,
    identity,
    ledger,
    phase_graph,
    phase_key,
    total,
)
from Numerical_Executor import execute
from packed_layout import bind
from phase_witness import signatures
from search import path, policies


def stage_model(stage, arch, builder):
    b = builder(arch)
    b.h = stage.Stage
    final = b.stage(stage, b.put(12))
    cost = ledger()
    if stage.Stage > 1:
        accumulate(cost, stage.Boundary.Cost, 256)
    for r in (stage.Native, stage.StoreA.Cost, stage.StoreB.Cost):
        accumulate(cost, r, 128)
    cost.Add += 128
    cost.Sub += 128
    return b.model(final, cost=cost), NS(Arch=NS(**arch), Contexts=b.contexts, Native=b.native)


def representatives(atlas):
    prefixes = {atlas["Initial"]: ()}
    phase_words = {}
    for edge in atlas["Transitions"]:
        word = prefixes[edge["From"]] + (edge["Token"],)
        prefixes.setdefault(edge["To"], word)
        phase_words.setdefault(edge["PhaseKey"], word + ("L",) * (7 - len(word)))
    return phase_words


def check_drained(events, summary):
    h = {e["Stage"] for e in events}
    assert len(h) == 1
    assert max(e["Finish"] for e in events) == summary["Cycles"]
    pools = [e for e in events if e["Kind"] in (1, 2, 3, 4, 5, 6, 7, 13)]
    assert all(
        e["Start"] + (e["Duration"] if e["Kind"] in (5, 6) else e["II"]) <= summary["Cycles"]
        for e in pools
    )
    for ac, rel, field in ((8, 9, "BFJob"), (10, 11, "NormJob")):
        starts = {e[field]: e for e in events if e["Kind"] == ac}
        ends = {e[field]: e for e in events if e["Kind"] == rel}
        assert starts.keys() == ends.keys()
        assert all(starts[j]["Resource"] == ends[j]["Resource"] for j in starts)


def qualify(e, loc, atlas, archived, timing, frozen_costs, read_trace, sha, record):
    traces = loc / "phase_traces"
    traces.mkdir()
    phase_words = representatives(atlas)
    costs, primitives, phase_data, receipts, cache, domains = {}, {}, {}, {}, {}, {}
    for k, (h, item) in atlas["Components"].items():
        if h in (0, 8):
            m = phase_graph(h, item, e.arch)
            assert identity(m) == timing[k]
            costs[k], primitives[k] = frozen_costs[k], 256 * total(item.Cost)
            phase_data[k] = dict(
                Phase=h,
                Cycles=costs[k],
                Primitives=primitives[k],
                Changed=False,
                TimingKey=timing[k],
                RetainedFrozen=True,
            )
            continue
        changed = copy(item)
        if h > 1:
            changed.Boundary = transform_descriptor(item.Boundary)
            if item.Boundary.UseV6 and item.Boundary.K:
                assert changed.Boundary is not item.Boundary, "Unqualified quotient domain"
                domain = tuple(map(int, item.Boundary.InputDomain))
                if domain not in domains:
                    domains[domain] = prove(item.Boundary)
        old, oc = stage_model(item, e.arch, Builder)
        before = {k2: v for k2, v in old.items() if k2 != "ledger"}
        assert identity(before) == timing[k]
        new, nc = stage_model(changed, e.arch, ConversionBuilder)
        updated, ids, jobs = bypass(new, nc, True)
        proof = check_conversion(old, new, nc, oc, updated, ids, jobs, True)
        t = identity(updated)
        old_t = timing[k]
        unchanged = updated == old
        image, regions, offsets, pattern, _, _ = e.layout(phase_words[k])
        packed = bind(updated, image, regions)
        assert verify_binding(updated, packed, offsets, pattern, standalone=True) == 128
        if t not in cache:
            if unchanged:
                r = archived[old_t]
                path = Path(r["EvidencePath"])
                assert sha(path) == r["EvidenceSHA256"] == e.pins[str(path)]
                om, ev, ss = read_trace(path)
                assert om == before
            else:
                ev, ss = schedule(updated, "FIFO_READY")
                path = traces / (t + ".json.gz")
                saved, ev, ss = e.save(path, updated, ev, ss)
                assert schedule(updated, "FIFO_READY") == (ev, ss)
                assert saved == updated
            audit = validate(updated, ev, ss["Cycles"])
            assert not audit["issues"], audit["issues"][:5]
            check_drained(ev, ss)
            witness = signatures(updated, ev, standalone=True)[h]
            assert witness["Cycles"] == ss["Cycles"]
            if unchanged:
                assert witness == archived[old_t]["Witness"]
            cache[t] = (ev, ss)
            receipts[t] = dict(
                Trace=str(path),
                SHA256=sha(path),
                Witness=witness,
                Checks=audit["checks"],
                FreshRepeat=not unchanged,
            )
        ev, ss = cache[t]
        # Offset-only binding does not change the frozen shared constant port.
        mapped = [
            dict(x, Address=packed["descriptors"][x["ID"]]["Address"]) if x["Kind"] == 4 else x
            for x in ev
        ]
        audit = validate(packed, mapped, ss["Cycles"])
        assert not audit["issues"], audit["issues"][:5]
        costs[k], primitives[k] = ss["Cycles"], total(updated["ledger"])
        phase_data[k] = dict(
            Phase=h,
            Cycles=costs[k],
            Primitives=primitives[k],
            Changed=not unchanged,
            TimingKey=t,
            Layout=pattern,
            Proof=proof,
            PackedBindingVerified=True,
        )
    assert len(domains) == 11
    record(
        loc / "Phase_Qualification.json",
        dict(
            PASS=True,
            PhaseClasses=phase_data,
            TimingReceipts=receipts,
            ExactConversionDomains=[domains[k] for k in sorted(domains)],
        ),
    )
    return costs, primitives, phase_data, receipts


def witness_panel(atlas, result, data):
    required = {t["TimingKey"] for t in data.values() if t["Changed"]}

    def covered(word):
        keys, _ = path(atlas, word)
        return {data[k]["TimingKey"] for k in keys if data[k]["Changed"]}

    panel = {c: tuple(v["Policy"].split("|")) for c, v in result["PolicyData"].items()}
    for w in panel.values():
        required -= covered(w)
    if required:
        candidates = [(c, w, covered(w) & required) for c, w in policies() if c not in panel]
        while required:
            c, w, gain = max(candidates, key=lambda r: len(r[2] & required))
            assert gain & required
            panel[c] = w
            required -= gain
    return panel


def verify_whole(
    e,
    loc,
    atlas,
    result,
    data,
    receipts,
    archived,
    original_timing,
    costs,
    record,
    sha,
    pilot_traces=None,
):
    import numpy as np

    folder = loc / "whole_traces"
    folder.mkdir()
    seen, qualified = set(), {}
    for c, word in sorted(witness_panel(atlas, result, data).items()):
        keys, _ = path(atlas, word)
        p, pcost, signed, scost, new, ncost = plans(word, e.banks)
        assert keys == [
            phase_key(h, d, e.arch)
            for h, d in enumerate([signed.Entry, *signed.Stages, signed.Exit])
        ]
        old, oc = graph(signed, e.arch, scost)
        mid, nc = converted_graph(new, e.arch, ncost)
        logical, ids, jobs = bypass(mid, nc, True)
        proof = check_conversion(old, mid, nc, oc, logical, ids, jobs, True)
        image, regions, offsets, pattern, words, bits = e.layout(word)
        packed = bind(logical, image, regions)
        assert verify_binding(logical, packed, offsets, pattern) == 896
        if pilot_traces is not None and all(t in ("P", "L") for t in word):
            src = pilot_traces / ("Combined_" + "".join(word)) / "Trace.json.gz"
        else:
            src = None
        pth = folder / (c + ".json.gz")
        if src and src.is_file():
            # This evidence was freshly reproduced byte-for-byte before search.
            from fullspace_extension import pilot

            m, ev, ss = pilot.load_trace(src)
            assert m == packed
            pth, calls = src, 0
        else:
            ev, ss = schedule(packed, "FIFO_READY")
            m, ev, ss = e.save(pth, packed, ev, ss)
            assert schedule(packed, "FIFO_READY") == (ev, ss)
            calls = 2
        check = validate(m, ev, ss["Cycles"])
        assert not check["issues"], check["issues"][:5]
        drains = event_reset_check(m, ev)
        actual = signatures(logical, ev)
        for h, k in enumerate(keys):
            t = data[k]["TimingKey"]
            expected = (
                receipts[t]["Witness"]
                if h not in (0, 8)
                else archived[original_timing[k]]["Witness"]
            )
            assert actual[h] == expected, (c, h, actual[h], expected)
            if data[k]["Changed"]:
                seen.add(t)
        assert ss["Cycles"] == sum(costs[k] for k in keys)
        final, states, numeric_ledger = execute(e.x, p, e.banks)
        assert numeric_ledger == vars(pcost) and np.array_equal(final, e.expected)
        assert all(np.array_equal(z % 3329, ref) for z, ref in zip(states, e.stages))
        num = replay(ev, nc, oc, e.x, words, states, e.expected)
        assert num["ExactReplacementBoundaryValues"] == 524 * sum(proof["ConvertedJobs"].values())
        assert num["ExactDirectStoreValues"] == 524 * sum(
            n for k, n in proof["IdentityBypasses"].items() if k.endswith(":Store")
        )
        if c in result["PolicyData"]:
            r = result["PolicyData"][c]
            assert (ss["Cycles"], e.base + bits, total(m["ledger"])) == (
                r["Cycles"],
                r["StageSliced"],
                r["ArithmeticPrimitives"],
            )
        qualified[c] = dict(
            Policy=word,
            Cycles=ss["Cycles"],
            PayloadBits=e.base + bits,
            Trace=str(pth),
            TraceSHA256=sha(pth),
            ExactRepeat=True,
            FreshCalls=calls,
            Numerical=num,
            IndependentChecks=check["checks"],
            Drains=drains,
            PhaseSignatures=actual,
            Proof=proof,
        )
    assert seen == {r["TimingKey"] for r in data.values() if r["Changed"]}
    record(loc / "Whole_Graph_Qualification.json", qualified)
    return qualified
