"""R1.1 prefix, predecessor and budget checks for the seven-stage optimizer."""


def regress(graph, cost, base, cert, solve, u):
    barrett_prefix = "1|B0|0|3355|2;1,0,0;1"
    lazy_prefix = "1|L|0|3355|2;1,0,0;1"
    canonical_prefix = "1|C|0|3328|2;1,0,0;1"
    mixed_state = "2|L|0|3355|2;3,0,0;0"
    pure_state = "2|L|0|3355|2;3,0,0;1"
    root = "0|ENTRY|0|3328|0;0,0,0;1"
    predecessors = cert["OptimalPredecessors"]
    assert (
        not predecessors[root]
        and predecessors[barrett_prefix] == [[root, "B0"]]
        and predecessors[lazy_prefix] == [[root, "L"]]
    )
    assert predecessors[pure_state] == [[lazy_prefix, "L"]] and mixed_state in predecessors

    def project(s):
        h, last, *tail = s.split("|")
        return (h, last == "P", *tail)

    assert (
        project(barrett_prefix) == project(lazy_prefix)
        and mixed_state[:-1] == pure_state[:-1]
        and mixed_state[-1] != pure_state[-1]
    )
    evidence = {
        k: predecessors[k]
        for k in [root, barrett_prefix, lazy_prefix, canonical_prefix, mixed_state, pure_state]
    }
    if u == "U0":
        assert predecessors[mixed_state] == sorted([[barrett_prefix, "L"], [canonical_prefix, "L"]])
        assert {r["CandidateID"] for r in cert["Mixed"]["Joint"]["Tight"]["LatencyTies"]} == {
            "FS%05d" % (1 + t * 5**6 + sum(2 * 5**i for i in range(6))) for t in (1, 3)
        }
        caps = {"below": base + 2047, "exact": base + 2048, "none": 0}
        trial = solve(graph, cost, base, caps)
        for field in ("Budgets", "Mixed"):
            assert trial[field]["FullTable"]["exact"] == cert[field]["FullTable"]["Tight"]
            assert trial[field]["FullTable"]["below"]["Cycles"] is None
            assert all(not scope["none"]["LatencyTies"] for scope in trial[field].values())
        # Controlled stage-one cost changes in RAM only, never saved as scientific inputs.
        keys = {
            e["Token"]: e["PhaseKey"] for e in graph["Transitions"] if e["From"] == graph["Initial"]
        }
        assert keys["B0"] != keys["C"]
        for t, winner in [("B0", canonical_prefix), ("C", barrett_prefix)]:
            alt = cost.copy()
            alt[keys[t]] += 1
            test = solve(graph, alt, base, {"none": 0})
            assert test["OptimalPredecessors"][mixed_state] == [[winner, "L"]]
        evidence["controls"] = (
            "projection, tie, strict replacement, reverse order, exact, below, empty"
        )
    return evidence
