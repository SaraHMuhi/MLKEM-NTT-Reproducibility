"""Classify saved whole-graph traces by actual constant fetch offsets. No execution replay."""

import csv
import gzip
import hashlib
import json
import re
from pathlib import Path

assert __debug__


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


R = Path("../../copy")
pins = read(Path("R11A/inputs.json"))


def frozen(p):
    assert sha(p) == pins[(Path("inputs") / p.relative_to(R)).as_posix()]
    return p


S = next(R.glob("results/paper1_stage_sliced_fullspace*"))
F = next(R.glob("results/paper1_boundary_certified_fullspace*"))
catalogue = read(frozen(S / "Layout_Catalog.json"))
images = frozen(S / "Images.bin").read_bytes()
words = {
    (v["Family"], int(v["FIPSIndex"])): int(v["FrozenUnsignedWord"])
    for v in csv.DictReader(frozen(S / "Frozen_Encoded_Words.csv").open())
}
out = Path("R24/layout_evidence.csv")
with out.open("x", newline="") as fp:
    wr = csv.writer(fp)
    wr.writerow("unit id word pattern payload_bits checked_fetches trace_sha256 source".split())
    for unit in sorted(F.glob("U[0-7]")):
        records = read(frozen(unit / "Whole_Graph_Qualification.json"))
        base = read(frozen(unit / "COMPLETE.json"))["Caps"]["Tight"] - 2048
        for cid, x in records.items():
            p = R / Path(x["Trace"]).relative_to("inputs")
            assert p.resolve().is_relative_to(R.resolve())
            source = "pilot" if "boundary_conversion_pilot" in str(p) else "fullspace"
            assert sha(p) == x["TraceSHA256"]
            pattern = "".join(k if k in ("P", "K") else "B" for k in x["Policy"])
            item = catalogue[pattern]
            start = item["OffsetBytes"]
            image = images[start : start + item["SizeBytes"]]
            assert hashlib.sha256(image).hexdigest() == item["SHA256"]
            assert x["PayloadBits"] == base + item["ImageBits"]
            assert item["ImageBits"] != sum(4096 if k == "P" else 2048 for k in set(pattern))
            # Select lookup events only from the serialized Events array, excluding the Model.
            with gzip.open(p) as f:
                raw = f.read().split(b'],"Model":', 1)[0]
            assert raw.startswith(b'{"Events":[')
            events = [json.loads(s) for s in re.findall(rb"\{[^{}]*\}", raw) if b'"Kind":4,' in s]
            assert sorted(e["BFJob"] for e in events) == list(range(1, 897))
            for e in events:
                h, j = divmod(e["BFJob"] - 1, 128)
                k = pattern[h]
                reg = item["Regions"][k]
                width = reg["Width"]
                assert e["Stage"] == h + 1 and e["Context"] == "BPK".index(k) + 1
                group = j // (128 >> h)
                index = (1 << h) + group
                prior = sum(1 << i for i in range(h) if pattern[i] == k)
                pos = reg["ByteBase"] + width * (prior + group)
                assert e["Address"] == pos and pos % width == 0
                assert (
                    int.from_bytes(image[pos : pos + width], "little")
                    == words[{"P": "plantard", "K": "kred", "B": "barrett"}[k], index]
                )
            wr.writerow(
                [
                    unit.name,
                    cid,
                    "".join(x["Policy"]),
                    pattern,
                    x["PayloadBits"],
                    len(events),
                    x["TraceSHA256"],
                    source,
                ]
            )
        fp.flush()
        print(unit.name, len(records), flush=True)
print("PASS")
