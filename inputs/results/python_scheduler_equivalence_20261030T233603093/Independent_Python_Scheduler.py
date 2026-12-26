"""Independent event scheduler, v1. Input is a public graph, never observed events.

Source specification: frozen rhn_schedule.m. Standard-library scheduling core.
No MATLAB calls, graph generation, numerical reducers, predictions or labels.
"""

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
POOLS = (1, 2, 3, 4, 5, 6, 7, 13)


def schedule(model, policy="FIFO_READY"):
    if policy not in ("FIFO_READY", "CRITICAL_READY"):
        raise ValueError("Unsupported policy")
    desc = model["descriptors"]
    n = len(desc)
    a = model["arch"]
    if not n or set(desc) != set(range(1, n + 1)):
        raise ValueError("Graph IDs must be complete 1..N")
    capacities = {
        1: a["Banks"],
        2: a["Banks"],
        3: a["Multipliers"],
        4: a["ConstantPorts"],
        5: a["ButterflyUnits"],
        6: a["NormalizationUnits"],
        7: 2 * a["Banks"],
        13: a["Dividers"],
    }
    if any(not isinstance(c, int) or c < 1 for c in capacities.values()):
        raise ValueError("Resource capacities must be positive integers")
    rows = [None] + [desc[i] for i in range(1, n + 1)]
    parents = model["parents"]
    children = [[] for _ in range(n + 1)]
    degree = [0] * (n + 1)
    for i in range(1, n + 1):
        r = rows[i]
        pp = parents[i]
        if any(not isinstance(r[k], int) for k in FIELDS):
            raise ValueError("Noninteger descriptor")
        if r["Kind"] not in range(1, 14) or r["Duration"] < 0 or r["II"] < 1:
            raise ValueError("Invalid kind/duration/II")
        if len(set(pp)) != len(pp) or any(p < 1 or p >= i for p in pp):
            raise ValueError("Requires frozen topologically numbered DAG")
        degree[i] = len(pp)
        for p in pp:
            children[p].append(i)
    if "edges" in model and set(model["edges"]) != {(p, i) for i in parents for p in parents[i]}:
        raise ValueError("Edges and Parents differ")
    height = [0] * (n + 1)
    for i in range(n, 0, -1):
        height[i] = rows[i]["Duration"] + max((height[c] for c in children[i]), default=0)
    state = [0] * (n + 1)
    start = [0] * (n + 1)
    finish = [0] * (n + 1)
    resource = [0] * (n + 1)
    bf_assign = [0] * (model["bf_jobs"] + 1)
    corr_assign = [0] * (model["norm_jobs"] + 1)
    bf_owner = [0] * a["ButterflyUnits"]
    corr_owner = [0] * a["NormalizationUnits"]
    free = {k: [0] * c for k, c in capacities.items()}
    reads = [[] for _ in bf_assign]
    demand = [[0] * a["Banks"] for _ in bf_assign]
    for i in range(1, n + 1):
        r = rows[i]
        if r["Kind"] == 1 and r["BFJob"] > 0:
            reads[r["BFJob"]].append(i)
            demand[r["BFJob"]][r["Bank"]] += 1
    ready = [i for i in range(1, n + 1) if degree[i] == 0]
    running = []
    done = 0
    time = 0
    issue_order = []

    def complete(i):
        nonlocal done
        state[i] = 2
        done += 1
        k = rows[i]["Kind"]
        if k == 9:
            bf_owner[resource[i] - 1] = 0
        elif k == 11:
            corr_owner[resource[i] - 1] = 0
        for c in children[i]:
            degree[c] -= 1
            if degree[c] == 0:
                ready.append(c)

    def choose(i):
        r = rows[i]
        k = r["Kind"]
        if k in (8, 10):
            owner = bf_owner if k == 8 else corr_owner
            return next((j + 1 for j, v in enumerate(owner) if v == 0), 0)
        if k in (9, 5):
            unit = bf_assign[r["BFJob"]]
        elif k in (11, 6):
            unit = corr_assign[r["NormJob"]]
        elif k in (1, 2):
            unit = r["Bank"] + 1
        elif k in POOLS:
            # Smallest free timestamp, then smallest unit number; not first idle unit.
            unit = min(range(len(free[k])), key=free[k].__getitem__) + 1
        else:
            return 0  # kind12 marker
        if not unit:
            raise ValueError("Operation before required frame acquisition: " + str(i))
        return unit

    while done < n:
        completed = [i for i in running if finish[i] <= time]
        running = [i for i in running if finish[i] > time]
        for i in completed:
            complete(i)
        progressed = True
        while progressed:
            progressed = False
            if not ready:
                break
            candidates = []
            for i in ready:
                k = rows[i]["Kind"]
                if k == 8 and all(bf_owner):
                    continue
                if k == 10 and all(corr_owner):
                    continue
                if k in POOLS and free[k][choose(i) - 1] > time:
                    continue
                candidates.append(i)
            if not candidates:
                break
            if policy == "CRITICAL_READY":
                pressure = [0] * a["Banks"]
                for job in bf_owner:
                    if job:
                        for i in reads[job]:
                            if state[i] != 2:
                                pressure[rows[i]["Bank"]] += 1

                def priority(i):
                    score = (
                        sum(x * y for x, y in zip(demand[rows[i]["BFJob"]], pressure))
                        if rows[i]["Kind"] == 8
                        else 0
                    )
                    return (-height[i], score, i)

                candidates.sort(key=priority)
            else:
                candidates.sort()
            # Snapshot rounds are essential: zero-time children enter the next round.
            for i in candidates:
                if state[i] != 0:
                    continue
                r = rows[i]
                k = r["Kind"]
                unit = choose(i)
                if k in (8, 10) and not unit:
                    continue
                if k in POOLS and free[k][unit - 1] > time:
                    continue
                start[i] = time
                finish[i] = time + r["Duration"]
                resource[i] = unit
                state[i] = 1
                issue_order.append(i)
                if k == 8:
                    bf_owner[unit - 1] = r["BFJob"]
                    bf_assign[r["BFJob"]] = unit
                elif k == 10:
                    corr_owner[unit - 1] = r["NormJob"]
                    corr_assign[r["NormJob"]] = unit
                elif k in POOLS:
                    interval = r["Duration"] if k in (5, 6) else r["II"]
                    free[k][unit - 1] = time + interval
                progressed = True
                if finish[i] == time:
                    complete(i)
                else:
                    running.append(i)
                if k == 8 and policy == "CRITICAL_READY":
                    break
            ready = [i for i in ready if state[i] == 0]
        if done == n:
            break
        ticks = [finish[i] for i in running if finish[i] > time]
        ticks.extend(t for pool in free.values() for t in pool if t > time)
        if not ticks:
            raise ValueError("Deadlock: no pending completion/resource event")
        time = min(ticks)
    events = []
    for i in range(1, n + 1):
        r = dict(ID=i, **rows[i])
        rt = max((finish[p] for p in parents[i]), default=0)
        r.update(
            Start=start[i],
            Finish=finish[i],
            Resource=resource[i],
            Ready=rt,
            ReadyWait=start[i] - rt,
        )
        events.append(r)
    return events, dict(Cycles=max(finish), IssueOrder=issue_order, Policy=policy)
