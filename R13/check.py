"""Verify the existing native reducers against ordinary forward products."""

import collections
import csv
import hashlib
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
import scipy
from scipy.io import loadmat

pins = json.loads((evidence_dir / "before.json").read_text())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def path(s):
    (k,) = [key for key in pins if key.startswith("inputs/") and key.endswith(s)]
    p = (input_root / Path(k).relative_to("inputs")).resolve()
    assert p.is_relative_to(input_root)
    assert sha(p) == pins[k]
    return p


def read(s):
    return json.loads(path(s).read_text())


def table(n, rows):
    with (evidence_dir / n).open("x", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


exe = path("/Numerical_Executor.py")
sys.path.append(str(exe.parent))
import Numerical_Executor as ne

assert Path(ne.__file__).resolve() == exe
print(sys.version, np.__version__, scipy.__version__, exe, flush=True)
b = loadmat(
    str(path("/V3_Constant_Tables.mat")),
    variable_names=["banks"],
    squeeze_me=True,
    struct_as_record=False,
)["banks"]
q = 3329
M = 2**32
banks = {n: getattr(b, n) for n in ("plantard", "barrett", "kred")}
tw = []
for i in range(1, 128):
    t = pow(17, int(format(i, "07b")[::-1], 2), q)
    u = (-M * t) % q
    c = u * pow(q, -1, M) % M
    k = t * 256 % q
    assert all(int(banks[n][i - 1]) == x for n, x in [("plantard", c), ("barrett", t), ("kred", k)])
    tw.append(dict(index=i, stage=i.bit_length(), zeta=t, u=u, P=c, K=k))
table("twiddles.csv", tw)
print("banks", [(n, str(x.dtype), len(x), int(x[-1])) for n, x in banks.items()])
contracts = collections.defaultdict(set)
witness = []
for i in range(8):
    unit = "U" + str(i)
    reg = read("/" + unit + "/Phase_Registry.json")
    atlas = read("/" + unit + "/Transition_Atlas.json")
    local = collections.defaultdict(set)
    for e in atlas["Transitions"]:
        item = reg[e["PhaseKey"]]["Component"]
        token = e["Token"]
        stage = e["Phase"]
        lo, hi = map(int, item["Operand"]["OutputDomain"])
        assert item["Policy"] == token
        local[token, lo, hi].add(stage)
    if i == 0:
        contracts = local
    assert contracts == local
    data = read("/" + unit + "/Whole_Graph_Qualification.json")
    for key, x in data.items():
        n = x["Numerical"]
        assert (
            n["PASS"]
            and n["Polynomials"] == 524
            and n["StagePolynomialChecks"] == 3668
            and n["ExactStageStoreValues"] == 939008
        )
        witness.append(
            dict(
                unit=unit,
                id=key,
                policy=" ".join(x["Policy"]),
                vectors=n["Polynomials"],
                stores=n["ExactStageStoreValues"],
                digest=n["FinalSHA256"],
            )
        )
table("witnesses.csv", witness)
print(
    "witnesses",
    len(witness),
    len(set(x["policy"] for x in witness)),
    len(set(x["digest"] for x in witness)),
)
print("contracts", dict(contracts), flush=True)
methods = {"P": "plantard", "K": "kred", "C": "barrett", "L": "barrett", "B0": "barrett"}
rows = []
bounds = {}
domain = []
for name, bank in banks.items():
    keys = [k for k in contracts if methods[k[0]] == name]
    lo = min(k[1] for k in keys)
    hi = max(k[2] for k in keys)
    for j in tw:
        c = int(bank[j["index"] - 1])
        a = np.arange(lo, hi + 1, dtype=np.int64)
        y, ledger = ne.native(a, c, name, (lo, hi))
        expected = a * j["zeta"] % q
        assert np.array_equal(y % q, expected)
        x = a * c
        if name == "plantard":
            l = x % M
            s = (l + M // 2) % M - M // 2
            h = s // 65536
            n = (s * q - a * j["u"]) // M
            assert np.array_equal(y, n) and np.array_equal(y, (expected + 1664) % q - 1664)
            fields = dict(
                product=x, low=l, signed=s, high=h, biased=h + 8, scaled=(h + 8) * q, output=y
            )
        elif name == "kred":
            addr = (x // 262144) * 262144
            v = x - (addr // q) * q
            pre = v // 256 - 13 * (v % 256)
            assert (
                np.array_equal(y, expected)
                and np.array_equal(y, pre + q * (pre < 0))
                and ledger["Division"] == 1
            )
            fields = dict(
                product=x,
                top=x // 262144,
                low=x % 262144,
                address=addr,
                quotient=addr // q,
                reduced=v,
                pre=pre,
                output=y,
            )
        else:
            assert np.array_equal(y, expected)
            fields = dict(product=x, output=y)
        for f, v in fields.items():
            k = name + "." + f
            L, H = bounds.get(k, [10**20, -(10**20)])
            bounds[k] = [min(L, int(v.min())), max(H, int(v.max()))]
        rows.append(
            dict(
                kernel=name,
                index=j["index"],
                lo=lo,
                hi=hi,
                cases=len(a),
                minimum=int(y.min()),
                maximum=int(y.max()),
                sha256=hashlib.sha256(y.astype("<i8").tobytes()).hexdigest(),
            )
        )
    for k in sorted(keys):
        stages = sorted(contracts[k])
        count = sum(2 ** (s - 1) for s in stages)
        domain.append(
            dict(
                token=k[0],
                lo=k[1],
                hi=k[2],
                stages=" ".join(map(str, stages)),
                twiddles=count,
                cases=count * (k[2] - k[1] + 1),
            )
        )
table("checks.csv", rows)
table("contracts.csv", domain)
summary = dict(
    pass_all=True,
    inputs={n: sum(r["cases"] for r in rows if r["kernel"] == n) for n in banks},
    bounds=bounds,
    contracts=len(domain),
    records=len(witness),
    distinct_words=len(set(x["policy"] for x in witness)),
    vector_records=sum(x["vectors"] for x in witness),
    stored_values=sum(x["stores"] for x in witness),
)
print(summary)
(evidence_dir / "summary.json").write_text(json.dumps(summary, indent=2))
