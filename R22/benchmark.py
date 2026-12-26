"""Use python -I -B benchmark.py NEW_DIRECTORY from R22. Requires adjacent R16/package."""

import csv
import gzip
import hashlib
import itertools
import json
import multiprocessing
import sys
from pathlib import Path
from types import SimpleNamespace as NS

root = Path(__file__).resolve().parent
package_dir = root.parent / "R16/package"
assert __debug__
for line in (package_dir / "SHA256SUMS.txt").read_text().splitlines():
    h, k = line.split("  ", 1)
    if k.startswith(("src/", "data/", "reference/controls", "reference/configs")):
        assert hashlib.sha256((package_dir / k).read_bytes()).hexdigest() == h
sys.path[:0] = [str(root), str(package_dir / "src")]
import boundary_model as bd
import model
import numpy as np
import simulator as sim
import store_baselines as sb
import vectors
from stage import Comparator

q = 3329
z = sim.banks()["barrett"]
table = z * 65536 % q
assert q * 3327 % 65536 == 65535
plan = model.plan(("L",) * 7, sim.banks())[0]
for st in plan.Stages:
    st.StoreA = sb.store_descriptor(st.StoreA, "A", "SIGN_SHIFT")
    st.StoreB = sb.store_descriptor(st.StoreB, "B", "SIGN_SHIFT")


def product(token, x):
    if token == "M":
        m = (x * 3327) & 65535
        y = x + m * q
        assert not (y & 65535).any()
        u = y >> 16
    else:
        d = 13 * (x & 255) - (x >> 8) - q
        assert d.max() <= -14 and d.min() >= -46944
        u = 13 * (d & 255) - (d >> 8)
    assert u.min() >= 0 and u.max() < 2 * q
    return u - q * (u >= q)


def arithmetic(out):
    a = np.arange(3356, dtype=np.int64)[:, None]
    for token in "DM":
        assert np.array_equal(product(token, a * table[:127]), a * z[:127] % q)
    data = vectors._load("input", vectors.INPUT)
    goal = vectors._load("expected", vectors.EXPECTED)
    current = data % q
    for st in plan.Stages:
        i, j = st.AddressesA, st.AddressesB
        a = current[i]
        x = current[j] * table[st.TwiddleIndices - 1, None]
        v = product("D", x)
        assert np.array_equal(v, product("M", x))
        current[i] = sb.correct(a + v, "A", "SIGN_SHIFT")
        current[j] = sb.correct(a - v, "B", "SIGN_SHIFT")
        assert current.min() >= 0 and current.max() <= 3355
    assert np.array_equal(current % q, goal)
    assert np.array_equal((current - q + (((current - q) >> 13) & q)), goal)
    sim.write(
        out / "arithmetic.json",
        dict(
            twiddles=127,
            operands=3356,
            cases_per_kernel=127 * 3356,
            corpus=524,
            stages=7,
            equal_products=896 * 524,
            output_sha256=vectors.EXPECTED,
            table=table.tolist(),
            numpy=np.__version__,
            python=sys.version,
        ),
    )


def build(st, t, a):
    b = Comparator(a)
    b.method = t
    b.h = int(st.Stage)
    last = b.stage(st, b.put(12))
    c = model.ledger()
    if b.h > 1:
        model.accumulate(c, st.Boundary.Cost, 256)
    for d in (st.StoreA, st.StoreB):
        model.accumulate(c, d.Cost, 128)
    c.Mul = 384
    c.Lookup = c.ModularMul = 128
    c.Add += 128
    c.Sub += 128
    for k, n in (
        dict(AND=1, Add=1, Shift=1, Compare=1, Sub=1)
        if t == "M"
        else dict(AND=2, Shift=2, Sub=4, Compare=1)
    ).items():
        setattr(c, k, getattr(c, k) + 128 * n)
    g = bd.bypass(b.model(last, cost=c), NS(Contexts=b.contexts), True)[0]
    assert g["norm_jobs"] == 256
    return g


def unit(job):
    u, a, d = job
    out = Path(d)
    model.reset_condition(a)
    res = []
    for st, t in itertools.product(plan.Stages, "DM"):
        g = build(st, t, a)
        events, info = sim.schedule(g, "FIFO_READY")
        n = info["Cycles"]
        checked = sim.validate_drained(g, events, n)
        key = u + "-" + t + str(st.Stage)
        with gzip.open(out / "traces" / (key + ".json.gz"), "xt", compresslevel=2) as f:
            json.dump(
                dict(graph=g, events=events, summary=info, checks=checked), f, separators=(",", ":")
            )
        res.append([u, t, int(st.Stage), n, len(events), model.identity(g)])
    print(u, "passed", flush=True)
    return res


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    out.mkdir()
    (out / "traces").mkdir()
    arithmetic(out)
    print("Arithmetic passed", flush=True)
    with multiprocessing.get_context("spawn").Pool(5) as pool:
        records = pool.map(
            unit,
            [
                (u, a, str(out))
                for u, a in sim.read(package_dir / "data/configurations.json").items()
            ],
        )
    with (out / "stages.csv").open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow("unit token stage cycles nodes sha256".split())
        for rows in records:
            w.writerows(rows)
