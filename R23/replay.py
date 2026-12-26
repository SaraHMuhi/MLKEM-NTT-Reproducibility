"""Clocked, batched datapath replay at the read, arithmetic group and write interfaces."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csv
import gzip
import hashlib
import json
from collections import defaultdict

import numpy as np
from select_u1 import path
from timing import load, read, result, write

# The timing module checks the generic package and registers its source directory.
import packed_layout
import simulator
import vectors

q = 3329
banks = simulator.banks()
X = vectors._load("input", vectors.INPUT)
Y = vectors._load("expected", vectors.EXPECTED)


def bank(i):
    return (i ^ (i >> 2) ^ (i >> 4) ^ (i >> 6)) & 3


def phase(trace, ram, token, special, fetch):
    events = trace["events"]
    duration = trace["clocks"]
    issue = defaultdict(list)
    pending = defaultdict(list)
    vals = {}
    live = {}
    taken = set()
    h = events[0]["Stage"]
    assert all(e["Stage"] == h for e in events)
    for e in events:
        issue[e["Start"]].append(e)

    def get(i, j=1):
        v = vals[i]
        return v[j - 1] if isinstance(v, tuple) else v

    def commit(e, y):
        if e["Kind"] == 2:
            assert y.min() >= -524288 and y.max() <= 524287
            ram[e["Bank"], e["PhysicalRow"]] = y
        else:
            vals[e["ID"]] = y

    for tick in range(duration + 1):
        for e, y in pending.pop(tick, ()):
            commit(e, y)
        for e in issue[tick]:
            i = e["ID"]
            k = e["Kind"]
            s = e["Semantic"]
            a = e["Source1"]
            b = e["Source2"]
            j = e["SourceIndex"]
            job = e["BFJob"]
            if k in (1, 2, 3, 4):
                port = (tick, k, e["Resource"])
                assert port not in taken
                taken.add(port)
            if k in (1, 2):
                assert bank(e["Address"]) == e["Bank"] and e["PhysicalRow"] == e["Address"] // 4
                y = ram[e["Bank"], e["PhysicalRow"]].copy() if k == 1 else get(a, j)
            elif k == 4:
                y = fetch(e["Address"])
                if token == "P":
                    assert e["Resource"] == 1
                    assert (tick, k, 2) not in taken
                    taken.add((tick, k, 2))
            elif k == 3 and b:
                lhs, rhs = get(a), get(b)
                if token == "P":
                    if job in live:
                        rhs >>= 16
                    else:
                        rhs &= 65535
                        live[job] = i
                y = lhs * rhs
                if token != "P":
                    live[job] = i
            elif k == 5 and b and s == 0:
                y = get(a) + (get(b) << 16)
                live[job] = i
            elif s == 5:
                operand, constant = get(a), get(b)
                x = vals[live[job]]
                assert np.array_equal(x, operand * constant)
                if token == "P":
                    low = x & 4294967295
                    y = ((((low - 4294967296 * (low >= 2147483648)) >> 16) + 8) * q) >> 16
                elif token == "M":
                    raw = (x + ((x * 3327) & 65535) * q) >> 16
                    y = raw - q * (raw >= q)
                elif token == "D":
                    d = 13 * (x & 255) - (x >> 8) - q
                    raw = 13 * (d & 255) - (d >> 8)
                    y = raw - q * (raw >= q)
                elif token in ("L", "C", "B0"):
                    raw = x - ((x * 5039) >> 24) * q
                    y = raw - q * (raw >= q)
                else:
                    raise ValueError(token)
            elif s == 3:
                y = (get(a) + get(b), get(a) - get(b))
            elif s == 4:
                z = get(a, j)
                if h in (0, 8):
                    if h == 8 and special and token == "P":
                        y = z - q * ((20159 * z + 1788) >> 26)
                    elif h == 8 and special and token in ("L", "D", "M", "B0"):
                        y = z - q + (((z - q) >> 13) & q)
                    else:
                        y = z % q
                elif events[a - 1]["Semantic"] == 3:
                    if token in ("L", "M", "D"):
                        y = z - (q & ((3355 - z) >> 13)) if j == 1 else z + (q & (z >> 13))
                    else:
                        y = np.where((z >= 0) & (z <= 3355), z, z % q) if token == "B0" else z % q
                else:
                    assert token in ("L", "C", "B0")
                    if token == "C":
                        y = z % q
                    elif events[i - 2]["Duration"] == 7:
                        y = z + (q & (z >> 13)) - (q & ((3355 - z) >> 13))
                    else:
                        y = z - q * (((20159 * z + 1343) >> 26) * ((z < 0) | (z > 3355)))
            else:
                continue
            if e["Finish"] == tick:
                commit(e, y)
            else:
                pending[e["Finish"]].append((e, y))
    assert not pending and sum(e["Kind"] == 2 for e in events) == 256
    return duration


def execute(word, layout, special):
    ram = np.empty((4, 64, 524), dtype=np.int64)
    for i, x in enumerate(X):
        ram[bank(i), i // 4] = x
    stage_ref = X % q
    packed = layout == "StageSliced"
    if packed:
        image, regions = packed_layout.compile_image([packed_layout.FAMILY[k] for k in word], banks)
    times = []
    hashes = []
    for h, key in enumerate(path(word, special)):
        token = word[min(6, h - 1)]
        trace = load(result / "traces" / (key + ".json.gz"))
        delay = 0
        if 1 <= h <= 7:
            n = 1 << (h - 1)
            fam = {"P": "plantard", "L": "barrett", "B0": "barrett", "C": "barrett"}
            data = banks[fam[token]] if token in fam else (banks["barrett"] * 65536) % q
            width = 4 if token == "P" else 2
            if packed:
                delay = 2
                tag = int.from_bytes(image[2 * h - 2 : 2 * h], "little")
                assert ((tag >> 8) & 127) == n
                region = regions["P" if tag & 128 else "B"]
                start = region["ByteBase"] + width * ((tag & 127) - n + 1)
            else:
                image = b"".join(int(v).to_bytes(width, "little") for v in data)
                start = 0

            def fetch(i):
                off = start + i * width
                assert off % width == 0 and 0 <= off <= len(image) - width
                value = int.from_bytes(image[off : off + width], "little")
                assert value == int(data[i])
                return value

            half = 128 // n
            z = stage_ref.reshape(n, 2, half, -1)
            a = z[:, 0].copy()
            p = z[:, 1] * banks["barrett"][n - 1 : 2 * n - 1, None, None]
            z[:, 0] = (a + p) % q
            z[:, 1] = (a - p) % q
        else:
            fetch = None
        times.append(phase(trace, ram, token, special, fetch) + delay)
        got = np.stack([ram[bank(i), i // 4] for i in range(256)])
        assert np.array_equal(got % q, stage_ref), (word, h)
        hashes.append(hashlib.sha256(got.astype("<i8").tobytes(order="F")).hexdigest())
    assert np.array_equal(got, Y) and hashes[-1] == vectors.EXPECTED
    return [word, layout, int(special), sum(times), *times, *hashes]


if __name__ == "__main__":
    grid = {
        (x["word"], x["layout"]): x for x in csv.DictReader(gzip.open(result / "grid.csv.gz", "rt"))
    }
    pairs = [
        ("LLLLLLL", "FullTable"),
        ("PPLLLLL", "StageSliced"),
        ("PPPPPPL", "StageSliced"),
        ("PPPPPLP", "StageSliced"),
        ("LLLLLLP", "StageSliced"),
        ("LLLLLLP", "FullTable"),
        ("PPPPPPP", "FullTable"),
        ("MMMMMMM", "FullTable"),
        ("DDDDDDD", "FullTable"),
    ]
    for w, l in pairs:
        for flag in (0, 1):
            out = result / (w + "-" + l + "-" + str(flag) + ".json")
            if out.exists():
                continue
            row = execute(w, l, flag)
            assert row[3] == int(grid[w, l]["registered_special" if flag else "registered_generic"])
            out.write_text(json.dumps(row))
            print(row[:4], flush=True)
    write(
        result / "replay.csv",
        "word layout special clocks "
        + " ".join(f"p{i}" for i in range(9))
        + " "
        + " ".join(f"hash{i}" for i in range(9)),
        [
            read(result / (w + "-" + l + "-" + str(flag) + ".json"))
            for w, l in pairs
            for flag in (0, 1)
        ],
    )
