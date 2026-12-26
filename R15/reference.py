"""Independent cycle replay of FIFO_READY over a saved phase DAG.

Inputs are the graph and architecture alone. Node kinds and resource binding
follow the archived event schema. The implementation uses integer cycles and
snapshots of the ready set. A zero-duration completion starts another round
at the same cycle. A release returns the lane to the unowned frame pool.
Retain the entire ready snapshot so a release can enable later jobs in the same cycle.
"""

from collections import defaultdict
from heapq import heappop, heappush


def reference(model):
    """Return one timing and resource assignment per node, in integer ID order."""
    nodes = {int(i): row for i, row in model["descriptors"].items()}
    arch = model["arch"]
    children = defaultdict(list)
    degree = dict.fromkeys(nodes, 0)
    for key, parents in model["parents"].items():
        i = int(key)
        for parent in parents:
            children[int(parent)].append(i)
            degree[i] += 1

    # Shared pools use a priority queue ordered by next issue time, then ID.
    shared = {
        k: [(0, r + 1) for r in range(n)]
        for k, n in (
            (3, arch["Multipliers"]),
            (4, arch["ConstantPorts"]),
            (7, 2 * arch["Banks"]),
            (13, arch["Dividers"]),
        )
    }
    port_free = defaultdict(int)
    alu_free = defaultdict(int)
    job_field = {8: "BFJob", 10: "NormJob"}
    available = {
        8: list(range(1, arch["ButterflyUnits"] + 1)),
        10: list(range(1, arch["NormalizationUnits"] + 1)),
    }
    queue = {8: [], 10: []}
    owner = {}
    ready = set()
    finishes = defaultdict(list)
    output = {}

    def enqueue(i):
        kind = nodes[i]["Kind"]
        if kind in queue:
            heappush(queue[kind], i)
        else:
            ready.add(i)

    for i, count in degree.items():
        if not count:
            enqueue(i)

    cycle = 0
    while len(output) < len(nodes):
        for i in finishes.pop(cycle, ()):
            for j in children[i]:
                degree[j] -= 1
                if degree[j] == 0:
                    enqueue(j)
        # Snapshot all candidates if any lane is initially free. A low-ID
        # request may fail before a release while a higher ID succeeds after
        # it. Limiting the snapshot to free lanes + releases drops such IDs.
        for kind in queue:
            if available[kind]:
                ready.update(queue[kind])
                queue[kind].clear()
        for i in sorted(ready):
            row = nodes[i]
            kind = row["Kind"]
            end = cycle + row["Duration"]
            if kind == 12:
                lane = 0
            elif kind in queue:
                if not available[kind]:
                    ready.remove(i)
                    heappush(queue[kind], i)
                    continue
                lane = heappop(available[kind])
                owner[kind, row[job_field[kind]]] = lane
            elif kind in (9, 11):
                lock = kind - 1
                lane = owner.pop((lock, row[job_field[lock]]))
                heappush(available[lock], lane)
            elif kind in (1, 2):
                lane = row["Bank"] + 1
                if port_free[kind, lane] > cycle:
                    continue
                port_free[kind, lane] = cycle + row["II"]
            elif kind in (5, 6):
                lock = 8 if kind == 5 else 10
                lane = owner[lock, row[job_field[lock]]]
                if alu_free[kind, lane] > cycle:
                    continue
                alu_free[kind, lane] = end
            else:
                pool = shared[kind]
                if pool[0][0] > cycle:
                    continue
                _, lane = heappop(pool)
                heappush(pool, (cycle + row["II"], lane))
            output[i] = dict(ID=i, Start=cycle, Finish=end, Resource=lane)
            ready.remove(i)
            finishes[end].append(i)
        if cycle not in finishes:
            if not finishes and not ready and len(output) < len(nodes):
                raise ValueError("Cyclic dependencies or unreleased frame")
            cycle += 1
    return [output[i] for i in sorted(output)]
