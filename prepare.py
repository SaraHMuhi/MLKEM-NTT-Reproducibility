"""Stage one independent reproduction from the read-only release. No scientific code is executed."""

import hashlib
import shutil
import sys
from pathlib import Path

root = Path(__file__).resolve().parent


def verify():
    entries = (root / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines()
    names = [line.split("  ", 1)[1] for line in entries]
    actual = {file.relative_to(root).as_posix() for file in root.rglob("*") if file.is_file()}
    if len(set(names)) != len(names) or actual != set(names) | {"SHA256SUMS.txt"}:
        raise ValueError("Release inventory mismatch. Extract into a fresh directory.")
    for line in entries:
        h, key = line.split("  ", 1)
        p = (root / key).resolve()
        if not p.is_relative_to(root) or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            raise ValueError(key)
    print("SHA-256 verified", len(entries))


def stage(s, target):
    if target.exists() or target.is_relative_to(root):
        raise ValueError("Give a new directory outside the release")
    target.mkdir(parents=True)
    w = target / "study" / "work"
    w.mkdir(parents=True)

    def take(name, new=None):
        src = root / name
        dst = w / (new or name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copyfile(src, dst)

    def scripts(name):
        for p in (root / name).glob("*.py"):
            take(p.relative_to(root))

    if s in (1, 6, 7, 8, 9, 10, 11, 12):
        take("R16/package")
    if s in (2, 3, 4, 5, 11):
        shutil.copytree(root / "inputs", target / "copy")
    if s == 1:
        take("R11A/tests/regression.py")
        take("prefix.py")
    if s == 2:
        take("R12/tests/domains.py")
        take("R12/pins.json")
    if s in (3, 4, 5):
        tag = "R1" + str(s)
        scripts(tag)
        take(tag + "/evidence/before.json")
    if s == 5:
        take("R14")
        for u in ["U0", "U1"]:
            take("R15/evidence/" + u + "-map.json")
        (w / "R15/evidence/traces").mkdir()
    if s == 7:
        scripts("R17")

    if s in (8, 9, 10):
        take("R14")
        take("R15")
    if s == 8:
        scripts("R21")
    if s == 9:
        take("R21/verified_inputs.json")
        scripts("R22")
    if s == 10:
        take("R16/regenerated/traces")
        take("R22/run")
        take("R22/Final_R22/run")
        scripts("R23")
    if s == 11:
        take("R16/regenerated/traces")
        for name in ["R12", "R13", "R14", "R11A/inputs.json"]:
            take(name)
        scripts("R24")
    if s == 12:
        take("R15")
        scripts("R25")
        for folder in ("R17", "R22/Final_R22", "R23/Final_R23"):
            take(folder)
    print("Working directory", w)


if __name__ == "__main__":
    if len(sys.argv) not in [1, 3]:
        raise SystemExit("prepare.py [1..12 NEW_OUTSIDE_DIRECTORY]")
    verify()
    if len(sys.argv) == 3:
        s = int(sys.argv[1])
        if not 1 <= s <= 12:
            raise ValueError(s)
        stage(s, Path(sys.argv[2]).resolve())
