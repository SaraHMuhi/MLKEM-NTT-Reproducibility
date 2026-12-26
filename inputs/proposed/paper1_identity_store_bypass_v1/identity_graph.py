"""Elide only statically proven stage-7 store identity jobs."""


def bypassable(desc, memory_bits):
    lo, hi = map(int, desc.InputDomain)
    tl, th = map(int, desc.Target)
    sign = 1 << (memory_bits - 1)
    return (
        desc.K == 0
        and list(desc.OutputDomain) == [lo, hi]
        and -sign <= lo <= hi < sign
        and tl <= lo <= hi <= th
    )


def rewrite(frozen, contexts):
    nodes = frozen["descriptors"]
    parents = frozen["parents"]
    ledger = frozen["ledger"].copy()
    removed, jobs, direct = set(), set(), {}
    for write, w in nodes.items():
        if (w["Stage"], w["Kind"]) != (7, 2):
            continue
        release = w["Source1"]
        r = nodes[release]
        source = r["Source1"]
        assert (r["Kind"], r["Semantic"], nodes[source]["Semantic"]) == (11, 4, 3)
        desc = contexts[r["Context"] - 1].Desc
        if not bypassable(desc, frozen["arch"]["MemoryWordBits"]):
            continue
        (address,) = parents[write]
        (alu,) = parents[release]
        (lock,) = set(parents[alu]) - {source}
        assert parents[address] == [release] and parents[lock] == [source]
        assert (nodes[lock]["Kind"], nodes[alu]["Kind"]) == (10, 6)
        removed.update((lock, alu, release))
        jobs.add(r["NormJob"])
        direct[write] = (source, r["SourceIndex"])
        for key, value in vars(desc.Cost).items():
            ledger[key] -= value

    if not direct:
        return frozen
    assert len(removed) == 3 * len(direct) == 3 * len(jobs)
    ids = {old: new for new, old in enumerate((i for i in nodes if i not in removed), 1)}
    norm_ids = {
        old: new
        for new, old in enumerate(
            (j for j in range(1, frozen["norm_jobs"] + 1) if j not in jobs), 1
        )
    }
    norm_ids[0] = 0
    replacements = {nodes[w]["Source1"]: s for w, (s, _) in direct.items()}
    new_nodes, new_parents = {}, {}
    for old, new in ids.items():
        row = nodes[old].copy()
        if old in direct:
            row["Source1"], row["SourceIndex"] = direct[old]
        for field in ("Source1", "Source2"):
            if row[field]:
                row[field] = ids[row[field]]
        row["NormJob"] = norm_ids[row["NormJob"]]
        new_nodes[new] = row
        new_parents[new] = sorted(ids[replacements.get(p, p)] for p in parents[old])
    return dict(
        frozen,
        descriptors=new_nodes,
        parents=new_parents,
        edges=[(p, i) for i, pp in new_parents.items() for p in pp],
        final=ids[frozen["final"]],
        norm_jobs=frozen["norm_jobs"] - len(jobs),
        ledger=ledger,
    )
