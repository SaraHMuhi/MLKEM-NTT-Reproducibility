"""R1.5 fixed one-factor panel. Run with isolated Python from the working root."""

import csv
import gzip
import hashlib
import json
import sys
import time
from pathlib import Path

assert __debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.no_site
evidence_dir = Path(__file__).resolve().parent / "evidence"
input_root = Path("../../copy").resolve()
pins = json.loads((evidence_dir / "before.json").read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def checked(k):
    k = Path(k).as_posix()
    if k.startswith("inputs/"):
        p = input_root / Path(k).relative_to("inputs")
        assert p.resolve().is_relative_to(input_root)
    else:
        p = Path(k)
        assert p.resolve().is_relative_to(Path("R14/evidence").resolve())
    assert sha(p) == pins[k], k
    return p


def path(s):
    (k,) = [k for k in pins if k.endswith(s)]
    return checked(k)


def read(s):
    return json.loads(path(s).read_text())


def table(n, r):
    with (evidence_dir / n).open("x", newline="") as f:
        w = csv.DictWriter(f, list(r[0]))
        w.writeheader()
        w.writerows(r)


for n in ["Independent_Python_Scheduler", "Independent_Validator"]:
    sys.path.append(str(path("/" + n + ".py").parent))
from Independent_Python_Scheduler import schedule
from Independent_Validator import validate

F = "paper1_boundary_certified_fullspace_v1_20261108T071200333739Z/"
S = "paper1_signed_shift_fullspace_v1_20261107T135641654729Z/"


def load(u):
    j = read(F + u + "/Phase_Qualification.json")["PhaseClasses"]
    lookup = json.loads((evidence_dir / (u + "-map.json")).read_text())
    for k in ("lazy", "reciprocal"):
        lookup[k] = str(Path("R14/evidence") / (u + "-" + k + ".json.gz"))
    for t, p in lookup.items():
        with gzip.open(checked(p)) as fp:
            o = json.load(fp)
        if "Model" in o:
            g, ev, s = o["Model"], o["Events"], o["Summary"]
        else:
            g, ev, s = o["graph"], o["events"], o["summary"]
        for n in ("descriptors", "parents"):
            g[n] = {int(k): v for k, v in g[n].items()}
        g["edges"] = [tuple(e) for e in g["edges"]]
        vs = [x for x in j.values() if x["TimingKey"] == t]
        assert all(x["Cycles"] == s["Cycles"] for x in vs)
        conv = {bool(x.get("Proof", {}).get("ConvertedJobs")) for x in vs}
        assert len(conv) <= 1
        yield t, g, ev, s, True in conv


def perturb(g, mode, converted):
    a = dict(g["arch"])
    nodes = {i: dict(r) for i, r in g["descriptors"].items()}
    field = {
        "read": "MemoryReadLatency",
        "address": "AddressLatency",
        "mul1": "MulLatency",
        "mul3": "MulLatency",
    }
    if mode in field:
        a[field[mode]] = {"mul1": 1, "mul3": 3}.get(mode, 2)
    if mode == "serial":
        a.update(Multipliers=1, MulII=2, ConstantPorts=1, ButterflyUnits=3, NormalizationUnits=2)
    if mode == "wide":
        a.update(Multipliers=4, ConstantPorts=4, ButterflyUnits=8, NormalizationUnits=8)
    delta = 0
    targets = set()
    if mode == "conv1" and converted:
        targets = {
            r["NormJob"]
            for r in nodes.values()
            if r["Kind"] == 11 and r["Semantic"] == 4 and nodes[r["Source1"]]["Kind"] == 1
        }
        assert len(targets) == 256
    for r in nodes.values():
        k = r["Kind"]
        if k == 1:
            r["Duration"] = a["MemoryReadLatency"]
        if k == 7:
            r["Duration"] = a["AddressLatency"]
        if k == 3:
            r.update(Duration=a["MulLatency"], II=a["MulII"])
        if k == 6 and mode == "correction":
            delta += r["Duration"]
            r["Duration"] *= 2
        if k == 6 and r["NormJob"] in targets:
            targets.remove(r["NormJob"])
            r["Duration"] += 1
            delta += 1
    assert not targets
    m = dict(g, arch=a, descriptors=nodes)
    # The archived aggregate ledger assumes identical butterfly/correction ALU costs.
    # Independently check the exact service increment for the split-rate probes.
    if delta:
        assert (
            sum(r["Duration"] - g["descriptors"][i]["Duration"] for i, r in nodes.items()) == delta
        )
        m.pop("ledger", None)
    return m, delta


def work(job):
    u, t, g, base, converted, modes = job
    out = []
    for mode in modes:
        m, delta = perturb(g, mode, converted)
        if m["descriptors"] == g["descriptors"] and m["arch"] == g["arch"]:
            continue
        ev, s = schedule(m)
        cycles = s["Cycles"]
        v = validate(m, ev, cycles)
        assert not v["issues"], (u, t, mode, v["issues"][:3])
        assert all(
            e["Start"] + (e["Duration"] if e["Kind"] in (5, 6) else e["II"]) <= cycles
            for e in ev
            if e["Kind"] in (1, 2, 3, 4, 5, 6, 7, 13)
        )
        rows = [[e["Start"], e["Finish"], e["Resource"]] for e in ev]
        blob = json.dumps(rows, separators=(",", ":")).encode()
        target = evidence_dir / "events" / (u + "-" + mode + "-" + t + ".gz")
        with gzip.open(target, "xb", compresslevel=2) as f:
            f.write(blob)
        out.append(
            dict(
                unit=u,
                key=t,
                mode=mode,
                original=base,
                cycles=cycles,
                nodes=len(ev),
                extra_service=delta,
                event_sha256=hashlib.sha256(blob).hexdigest(),
                issues=0,
            )
        )
    return out


def jobs():
    for u in ["U0", "U1"]:
        for t, g, e, s, conv in load(u):
            modes = ["read", "address", "correction", "mul1", "conv1"]
            if u == "U1":
                modes += ["mul3"]
            else:
                modes += ["serial", "wide"]
            yield u, t, g, s["Cycles"], conv, modes


if __name__ == "__main__":
    import multiprocessing as mp

    print(sys.version, time.ctime(), flush=True)
    (evidence_dir / "events").mkdir(exist_ok=True)
    with mp.Pool(5) as pool:
        with (evidence_dir / "timings.csv").open("x", newline="") as f:
            w = None
            for i, items in enumerate(pool.imap(work, jobs()), 1):
                if not items:
                    continue
                if w is None:
                    w = csv.DictWriter(f, list(items[0]))
                    w.writeheader()
                w.writerows(items)
                f.flush()
                if i % 10 == 0:
                    print("graphs", i, time.ctime(), flush=True)
    print("PASS", time.ctime())
