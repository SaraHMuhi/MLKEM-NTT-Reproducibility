"""Generic-exit Tables 4–6 and Figure 1 from simulated policy and control rows."""

import csv
import gzip
import json
from pathlib import Path
from xml.etree import ElementTree as ET

UNITS = ["U" + str(i) for i in range(8)]
BUDGETS = (2048, 4096, 6144, 8192)


def write(path, header, rows):
    with path.open("w", newline="", encoding="utf8") as fp:
        wr = csv.writer(fp, lineterminator="\n")
        wr.writerow(header)
        wr.writerows(rows)


def plot(path, front, bases):
    blue = "#0072ae"
    axis = "#20242a"
    grey = "#666b71"
    root = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        width="2000",
        height="1140",
        viewBox="0 0 2000 1140",
    )
    ET.SubElement(root, "title").text = "Figure 1. Generic-exit frontiers across both layouts"
    ET.SubElement(root, "rect", width="2000", height="1140", fill="white")

    def node(tag, **kw):
        return ET.SubElement(root, tag, {k.replace("_", "-"): str(v) for k, v in kw.items()})

    def label(x, y, s, size=26, col=axis, anchor="middle", bold=False, rotate=False):
        el = node(
            "text",
            x=x,
            y=y,
            fill=col,
            font_size=size,
            text_anchor=anchor,
            font_family="Times New Roman,serif",
            font_weight="bold" if bold else "normal",
        )
        if rotate:
            el.set("transform", f"rotate(-90 {x} {y})")
        el.text = s

    def seg(x, y, a, b, col=axis, width=3, dash="none"):
        node("line", x1=x, y1=y, x2=a, y2=b, stroke=col, stroke_width=width, stroke_dasharray=dash)

    for x, dash, s in [
        (70, "4 7", "Tight cap (base + 2,048 bits)"),
        (640, "14 8", "Intermediate cap (base + 6,144 bits)"),
    ]:
        seg(x, 37, x + 74, 37, grey, 4, dash)
        label(x + 90, 47, s, 31, anchor="start")
    seg(1330, 37, 1404, 37, blue, 5)
    node("circle", cx=1367, cy=37, r=9, stroke=blue, stroke_width=5, fill="white")
    label(1420, 47, "Non-dominated policy", 31, anchor="start")
    for i, u in enumerate(UNITS):
        left = 133 + (i % 4) * 491
        top = 145 + (i // 4) * 513
        width, height = 366, 342
        bottom = top + height
        pts = [v for v in front if v[0] == u]
        lo, hi = pts[-1][3], pts[0][3]
        span = max(1, hi - lo)
        y = lambda t: round(top + 70 + 202 * (hi - t) / span, 3)
        x = lambda p: round(left + width * (p - bases[u] - 1632) / 5056, 3)
        label(left + width / 2, top - 21, u, 39, bold=True)
        if i % 4 == 0:
            label(left - 98, top + height / 2, "Modeled cycles", 29, rotate=True)
        if i >= 4:
            label(left + width / 2, bottom + 82, "Payload (bits)", 29)
        for p in range(10000, 18000, 2000):
            if left + 10 < x(p) < left + width - 16:
                seg(x(p), top, x(p), bottom, "#dbdfe2", 1.5)
                seg(x(p), bottom, x(p), bottom + 8)
                label(x(p), bottom + 39, f"{p:,}")
        step = next(
            v for v in [25, 40, 50, 60, 75, 100, 125, 150, 200, 250, 500, 1000] if v >= span / 2.7
        )
        for t in range((lo - span) // step * step, hi + span + step, step):
            if top + 4 < y(t) < bottom - 5:
                seg(left, y(t), left + width, y(t), "#dbdfe2", 1.5)
                seg(left - 9, y(t), left, y(t))
                label(left - 14, y(t) + 8, f"{t:,}", anchor="end")
        for cap, dash in [(2048, "4 7"), (6144, "14 8")]:
            xx = x(bases[u] + cap)
            seg(xx, top, xx, bottom, grey, 3.5, dash)
        seg(left, top, left, bottom)
        seg(left, bottom, left + width, bottom)
        coords = [(x(p), y(t)) for _, _, p, t, _ in pts]
        cmd = "M %s %s" % coords[0] + "".join(" H %s V %s" % a for a in coords[1:])
        node("path", d=cmd, fill="none", stroke=blue, stroke_width=4)
        for (xx, yy), (_, word, p, t, layout) in zip(coords, pts):
            dot = node(
                "circle",
                cx=xx,
                cy=yy,
                r=8,
                fill="white",
                stroke=blue,
                stroke_width=4,
                data_unit=u,
                data_bits=p,
                data_cycles=t,
                data_word=word,
                data_layout=layout,
            )
            ET.SubElement(dot, "title").text = f"{u} {word} | {layout} | {p:,} bits | {t:,} cycles"
        label(coords[0][0] + 10, y(hi) - 20, pts[0][1], 27, grey, "start", True)
        label(max(left + 114, coords[-1][0]), y(lo) + 45, pts[-1][1], 27, blue, bold=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def generate(out):
    out = Path(out)
    configs = json.loads((out / "configs.json").read_text(encoding="utf8"))
    base = {u: int(configs[u]["base"]) for u in UNITS}
    with (out / "controls.csv").open(encoding="utf-8-sig", newline="") as fp:
        controls = {
            (r["unit"], r["policy"]): (int(r["original"]), int(r["optimized"]))
            for r in csv.DictReader(fp)
        }
    t4 = []
    t5 = []
    t6 = []
    front = []
    for u in UNITS:
        minimum = {}
        pure = {}
        mixed = {}
        count = 0
        with gzip.open(out / (u + ".csv.gz"), "rt", encoding="utf-8-sig", newline="") as fp:
            for r in csv.DictReader(fp):
                count += 1
                a = r["policy"].split("|")
                word = "".join(a)
                homogeneous = len(set(a)) == 1
                t = int(r["cycles"])
                if homogeneous and (u, a[0]) in controls and controls[u, a[0]][1] != t:
                    raise ValueError((u, word, "optimized control mismatch"))
                for k, layout in [("full", "FullTable"), ("sliced", "StageSliced")]:
                    b = int(r[k])
                    item = (t, b, r["id"], layout, word)
                    for bucket in (minimum, pure if homogeneous else mixed):
                        if b not in bucket or item < bucket[b]:
                            bucket[b] = item
        if count != 78125:
            raise ValueError((u, count))
        best = float("inf")
        for b, (t, _, _, layout, word) in sorted(minimum.items()):
            if t < best:
                front.append([u, word, b, t, layout])
                best = t
        row = [u]
        for budget in BUDGETS:

            def choose(bucket):
                return min(v for b, v in bucket.items() if b <= base[u] + budget)

            t, b, _, _, word = choose(minimum)
            pct = lambda ref: 100 * (ref - t) / ref
            row.append(f"{word}, {t:,} ({pct(choose(pure)[0]):.2f})")
            if budget == 6144:
                m = choose(mixed)[0]
                ol, l = controls[u, "L"]
                op, p = controls[u, "P"]
                t4.append(
                    [
                        u,
                        word,
                        f"{t:,}",
                        f"{b:,}",
                        f"{l:,}",
                        f"{p:,}",
                        f"{pct(l):.3f}",
                        f"{pct(p):.3f}",
                        f"{ol:,}",
                        f"{op:,}",
                        f"{pct(ol):.3f}",
                        f"{pct(op):.3f}",
                    ]
                )
                t5.append([u] + [f"{v:,}" for v in (m, ol, l, ol - l, l - m, op, p, op - p, p - m)])
        t6.append(row)
    write(
        out / "Table4.csv",
        [
            "Config.",
            "Optimal word",
            "Cycles",
            "Payload (bits)",
            "Opt. L",
            "Opt. P",
            "Gain vs Opt. L (%)",
            "Gain vs Opt. P (%)",
            "Orig. L",
            "Orig. P",
            "Gain vs Orig. L (%)",
            "Gain vs Orig. P (%)",
        ],
        t4,
    )
    write(
        out / "Table5.csv",
        [
            "Config.",
            "Best mixed",
            "Orig. L",
            "Final L",
            "Same-word saving L",
            "Word-choice saving L",
            "Orig. P",
            "Final P",
            "Same-word saving P",
            "Word-choice saving P",
        ],
        t5,
    )
    write(out / "Table6.csv", ["Config."] + [f"+{x} bits" for x in BUDGETS], t6)
    write(out / "Figure1.csv", ["unit", "policy", "payload_bits", "cycles", "layout"], front)
    plot(out / "Figure1.svg", front, base)
    # Read comparison data only after generating all scientific outputs.
    ref = json.loads(
        (Path(__file__).resolve().parents[1] / "data/expected_report.json").read_text(
            encoding="utf8"
        )
    )
    markers = [
        [
            e.get("data-unit"),
            e.get("data-word"),
            int(e.get("data-bits")),
            int(e.get("data-cycles")),
            e.get("data-layout"),
        ]
        for e in ET.parse(out / "Figure1.svg").iter()
        if e.get("data-unit")
    ]
    actual = dict(table4=t4[:5], table5=t5[:5], table6=t6, figure1=front)
    checks = {k: v == ref[k] for k, v in actual.items()}
    checks["svg_markers"] = markers == front
    result = dict(
        checks=checks, matched=all(checks.values()), displayed_cells=150, frontier_points=len(front)
    )
    (out / "report_check.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    if not result["matched"]:
        raise ValueError(("Report mismatch", checks))
    return result
