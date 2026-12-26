"""Compute the matched comparisons from staged upstream results."""

import csv
import gzip
import hashlib
import json
from pathlib import Path

assert __debug__
out = Path("R21")
pins = {}


def file(root, k):
    p = Path(root) / k
    expected = {
        y: x
        for x, y in (
            s.split("  ", 1) for s in (Path(root) / "SHA256SUMS.txt").read_text().splitlines()
        )
    }
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    assert h == expected[k]
    pins[p.as_posix()] = h
    return p


def rows(n, name):
    return list(
        csv.DictReader(file("R" + n, "evidence/" + name + ".csv").open(encoding="utf-8-sig"))
    )


def save(name, header, lines):
    with (out / (name + ".csv")).open("x", newline="") as f:
        w = csv.writer(f)
        w.writerow(header.split())
        w.writerows(lines)


def pct(t, m):
    return round(100 * (t - m) / t, 6)


controls = {
    (v["unit"], v["policy"]): v
    for v in csv.DictReader(file("R16/package", "reference/controls.csv").open())
}
ablation = {
    (v["unit"], v["exit"]): v for v in rows("14", "results") if v["converter"] == v["bypass"] == "1"
}
ties = rows("14", "ties")
exits = rows("14", "exits")
selections = rows("15", "selections")
assert len(selections) == 232
for v in selections:
    assert v["winner"] == (
        "LLLLLLL" if v["allowance"] == "2048" else "PPPPPPP" if v["exit"] == "1" else v["mixed"]
    )
fixed = {(v["test"], v["exit"], v["word"]): int(v["cycles"]) for v in rows("15", "fixed")}
detail = []
summary = []
held = []
for i in range(8):
    u = "U" + str(i)
    g, s = [ablation[u, e] for e in "01"]
    for e, v in zip("01", [g, s]):
        (other,) = [
            x
            for x in selections
            if x["test"] == u + "_base" and x["exit"] == e and x["allowance"] == "6144"
        ]
        for key in ["mixed", "pure", "pure_cycles", "mixed_cycles", "cap", "pairs", "words"]:
            assert v[key] == other[key]
        assert v["pure"] == ("LLLLLLL" if e == "0" else "PPPPPPP")
        assert v["words"] == "78125" and v["pairs"] == "108832"
    assert s["mixed"] == "LPPPPPP"
    needed = {
        x["policy"].replace("|", "")
        for x in ties
        if x["unit"] == u
        and x["scope"] == "mixed"
        and x["converter"] == x["bypass"] == "1"
        and x["exit"] == "0"
    }
    assert len(needed) == int(g["mixed_words"])
    for w in sorted(needed):
        a, b = [fixed[u + "_base", e, w] for e in "01"]
        assert a == int(g["mixed_cycles"])
        held.append([u, w, int(w == g["mixed"]), a, b, int(s["L"]) - b, int(s["P"]) - b])
    pure = {}
    with gzip.open(file("R14", "evidence/" + u + "-costs.csv.gz"), "rt") as fp:
        for x in csv.DictReader(fp):
            t = x["policy"].split("|")
            if len(set(t)) != 1:
                continue
            k = t[0]
            c = controls[u, k]
            o = int(c["original"])
            a = int(c["optimized"])
            assert a == sum(int(x[z]) for z in ["all_off", "converter_delta", "bypass_delta"])
            assert max(int(x["full_bits"]), int(x["sliced_bits"])) <= int(s["cap"])
            b = a + int(x["exit_delta"])
            eg = int(x["generic_exit"])
            es = eg + b - a
            assert eg == int(c["optimized_p8"])
            assert any(
                y["unit"] == u
                and y["state"].split("|")[1] == k
                and int(y["generic"]) == eg
                and int(y["specialized"]) == es
                for y in exits
            )
            if k in "LP":
                assert (
                    [a, b]
                    == [int(v[k]) for v in (g, s)]
                    == [fixed[u + "_base", e, k * 7] for e in "01"]
                )
            pure[k] = (a, b)
            mg, ms = int(g["mixed_cycles"]), int(s["mixed_cycles"])
            detail.append(
                [
                    u,
                    k,
                    o,
                    a,
                    b,
                    eg,
                    es,
                    o - a,
                    a - b,
                    a - mg,
                    b - ms,
                    pct(a, mg),
                    pct(b, ms),
                    pct(o - a + a - mg, a - mg) if o != mg else "",
                ]
            )
    assert len(pure) == 5
    assert [min(y[j] for y in pure.values()) for j in (0, 1)] == [int(g["L"]), int(s["P"])]
    l, p = pure["L"], pure["P"]
    summary.append(
        [
            u,
            g["mixed"],
            mg,
            l[0],
            l[0] - mg,
            pct(l[0], mg),
            p[0],
            pct(p[0], mg),
            s["mixed"],
            ms,
            l[1],
            l[1] - ms,
            pct(l[1], ms),
            p[1],
            p[1] - ms,
            pct(p[1], ms),
            max(0, p[1] - ms),
        ]
    )
save(
    "controls",
    "unit token original generic specialized exit_g exit_s stage_saving exit_saving g_minus_mixed s_minus_mixed pct_g pct_s stage_share_generic_total_pct",
    detail,
)
save(
    "matched",
    "unit generic_word mixed_g L_g gain_L_g pct_L_g P_g pct_P_g specialized_word mixed_s L_s gain_L_s pct_L_s P_s gain_P_s pct_P_s unrestricted_saving_s",
    summary,
)
save(
    "fixed",
    "unit generic_word representative generic specialized L_s_minus_fixed P_s_minus_fixed",
    held,
)
(out / "verified_inputs.json").write_text(json.dumps(pins, indent=2))
print(len(pins), len(detail), len(held))
for x in summary:
    print(x)
for k in ["L", "P"]:
    print(
        k,
        [
            (min(z[j] for z in detail if z[1] == k), max(z[j] for z in detail if z[1] == k))
            for j in [7, 8, 13]
        ],
    )
