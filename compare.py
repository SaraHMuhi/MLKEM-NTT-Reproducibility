"""Check a completed supplement run against its reference output inventory."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

INVENTORY = Path(__file__).with_name("outputs.csv")


def output_digest(path: Path, method: str) -> str:
    if method == "json":
        # S1 produced the same records with different indentation.
        value = json.loads(path.read_bytes())
        data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(data).hexdigest()
    if method != "bytes":
        raise ValueError(f"Unknown comparison method: {method}")
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def compare(section: int, work: Path) -> int:
    with INVENTORY.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if int(row["section"]) == section]
    expected = (8, 6, 5, 29, 1010, 941, 2, 3, 117, 124, 11, 9)[section - 1]
    if len(rows) != expected or len({row["output"] for row in rows}) != expected:
        raise ValueError(f"Incomplete or duplicate inventory for S{section}")

    for row in rows:
        path = work / row["output"]
        if output_digest(path, row["method"]) != row["sha256"]:
            raise ValueError(f"Output differs from the reference: {path}")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("section", type=int, choices=range(1, 13))
    parser.add_argument("work", type=Path, help="The staged study/work directory")
    args = parser.parse_args()
    count = compare(args.section, args.work)
    print(f"S{args.section}: {count} expected outputs matched.")


if __name__ == "__main__":
    main()
