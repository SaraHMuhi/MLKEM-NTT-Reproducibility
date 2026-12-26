"""Derive frontiers from the verified generic package and its reference tables."""

import csv
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Assertions required")
package, out = map(Path, sys.argv[1:3])
manifest_path = package / "SHA256SUMS.txt"
digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
assert digest == "feec90e69a2f753bb341470a2cccd90bf7e111499419272fd2f99d08b524ff5e"
manifest = manifest_path.read_text(encoding="utf-8").splitlines()
for line in manifest:
    expected, name = line.split("  ", 1)
    assert hashlib.sha256((package / name).read_bytes()).hexdigest() == expected, name


def ref(name):
    return (package / "reference" / name).read_bytes()


configs = json.loads(ref("configs.json"))
frontier_rows = []
members = []
plot = []
prior = []
for unit in sorted(configs):
    base = configs[unit]["base"]
    best = {}
    ids = set()
    words = set()
    for row in csv.DictReader(io.StringIO(gzip.decompress(ref(unit + ".csv.gz")).decode())):
        candidate_id = row["id"]
        word = row["policy"].replace("|", "")
        cycles = int(row["cycles"])
        ids.add(candidate_id)
        words.add(word)
        for key, layout in [("full", "FullTable"), ("sliced", "StageSliced")]:
            payload_bits = int(row[key])
            if payload_bits not in best or best[payload_bits][0] > cycles:
                best[payload_bits] = (cycles, [])
            if best[payload_bits][0] == cycles:
                best[payload_bits][1].append((candidate_id, layout, word))
    assert len(ids) == len(words) == 78125
    points = []
    low = float("inf")
    for payload_bits, (cycles, group) in sorted(best.items()):
        if cycles >= low:
            continue
        low = cycles
        group.sort()
        candidate_id, layout, word = group[0]
        points.append(
            [
                unit,
                payload_bits,
                cycles,
                payload_bits - base,
                word,
                layout,
                candidate_id,
                len({x[2] for x in group}),
                len(group),
            ]
        )
        for j, (c, l, w) in enumerate(group):
            members.append([unit, payload_bits, cycles, c, w, l, int(j == 0)])
        plot.append([unit, word, str(payload_bits), str(cycles), layout])
        prior.append([unit, "Joint", word, candidate_id, str(cycles), layout, str(payload_bits)])
    for j, p in enumerate(points):
        frontier_rows.append(
            p + ["left" if j == 0 else "fastest" if j == len(points) - 1 else "intermediate"]
        )
assert plot == list(csv.reader(io.StringIO(ref("Figure1.csv").decode())))[1:]
result = dict(
    package_manifest_sha256=digest,
    verified_files=len(manifest),
    points=len(frontier_rows),
    pairs=len(members),
    intermediate=sum(p[-1] == "intermediate" for p in frontier_rows),
    figure_csv=True,
)
if len(sys.argv) > 3:
    f = Path(sys.argv[3])
    assert prior == [r for r in csv.reader(f.open(encoding="utf-8-sig")) if r[1] == "Joint"]
    result["joint_R11_sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()
out.mkdir()
for name, header, rows in [
    (
        "coordinates",
        "unit bits cycles additional_bits word layout id words pairs role",
        frontier_rows,
    ),
    ("members", "unit bits cycles id word layout representative", members),
]:
    with (out / (name + ".csv")).open("w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(header.split())
        w.writerows(rows)
(out / "audit.json").write_text(json.dumps(result, indent=2))
print(result)
