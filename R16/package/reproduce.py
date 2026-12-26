"""Entry point for a fresh generic-exit simulation. Run with Python assertions enabled."""

import argparse
import csv
import hashlib
import multiprocessing
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
import Independent_Validator
import numpy as np
import report
import vectors
from simulator import DATA, banks, read, run_unit, write


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if not __debug__:
        raise SystemExit("Do not use python -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New result directory")
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    parser.add_argument(
        "--traces", action="store_true", help="Save all scheduled phase graphs and events"
    )
    args = parser.parse_args()
    for line in (ROOT / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        h, p = line.split("  ", 1)
        if digest(ROOT / p) != h:
            raise ValueError("Source or data mismatch: " + p)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    if args.traces:
        (out / "traces").mkdir()
    configurations = read(DATA / "configurations.json")
    allow = read(DATA / "allowances.json")
    assert allow == [2048, 4096, 6144, 8192]
    checks = dict(version="1.1.0-rc.2", python=platform.python_version(), numpy=np.__version__)
    checks["validator_tests"] = len(Independent_Validator.self_tests(out))
    checks["arithmetic"] = vectors.check(out, banks())
    print("Vector and validator checks passed", flush=True)
    jobs = [(u, a, str(out), args.traces, allow) for u, a in configurations.items()]
    with multiprocessing.get_context("spawn").Pool(args.jobs) as pool:
        results = pool.map(run_unit, jobs)
    stats = {u: x for u, _, x in results}
    write(
        out / "configs.json", {u: dict(configurations[u], base=x["base"]) for u, x in stats.items()}
    )
    write(out / "simulation.json", stats)
    with (out / "controls.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["unit", "policy", "original", "optimized"]
            + [k + str(i) for k in ["original_p", "optimized_p"] for i in range(9)]
        )
        for _, rows, _ in results:
            w.writerows(rows)
    # Only compare expected charges AFTER all schedules, searches and policy rows exist.
    expected = read(DATA / "baseline_phases.json")
    disagreements = []
    for u in configurations:
        with (out / (u + "-phases.csv")).open(encoding="utf-8") as stream:
            got = {
                r["key"]: int(r["cycles"])
                for r in csv.DictReader(stream)
                if r["scope"] == "optimized"
            }
        disagreements.extend(
            [u, k, got.get(k), expected[u].get(k)]
            for k in sorted(set(got) | set(expected[u]))
            if got.get(k) != expected[u].get(k)
        )
    write(out / "phase_disagreements.json", disagreements)
    checks["report"] = report.generate(out)
    if disagreements:
        raise ValueError("See phase_disagreements.json")
    checks.update(
        architectures=len(stats),
        optimized_phase_classes=sum(x["classes"] for x in stats.values()),
        unique_schedules=sum(x["graphs"] for x in stats.values()),
        word_layout_configurations=sum(x["search"]["pairs"] for x in stats.values()),
        latency_ties=sum(x["search"]["latency_ties"] for x in stats.values()),
        phase_disagreements=0,
    )
    write(out / "PASS.json", checks)
    print("PASS", checks, flush=True)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
