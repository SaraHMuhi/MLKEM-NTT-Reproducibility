"""Arithmetic checks for the generic-exit tables. No event-level replay."""

import csv
import hashlib
import json
from pathlib import Path

import boundary_model as boundary
import model
import Numerical_Executor as ne
import numpy as np
import store_baselines
from identity_graph import bypassable

DATA = Path(__file__).resolve().parents[1] / "data"
INPUT = "bab08bfe9db9fc5a822194dd5a5b6c62d84b0ccf66f7f608b02090d85189bb55"
EXPECTED = "cec754b9101731f68456a5f28f66241ce87d98aa19f3f1a2ddfdfe6cf5c9ad89"


def _load(name, digest):
    raw = (DATA / ("vectors_" + name + ".bin")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Corpus checksum mismatch: " + name)
    return np.frombuffer(raw, dtype="<i8").reshape((256, 524), order="F")


def _equal(actual, expected, label):
    if not np.array_equal(actual, expected):
        raise ValueError("Arithmetic mismatch: " + label)


def _optimized(x, plan, banks, reference_stages):
    """Apply public rewrites to the unmodified plan's mathematical operations."""
    y = ne.normal(x, plan.Entry)[0].copy()
    for h, stage in enumerate(plan.Stages):
        if h:
            d = stage.Boundary
            if not bypassable(d, 20):
                transformed = boundary.transform_descriptor(d)
                if transformed is d:
                    y = ne.normal(y, d)[0]
                else:
                    ne.check_interval(y, d.InputDomain, "converted boundary")
                    y = boundary.boundary_kernel(y, transformed.Variant)
                    ne.check_interval(y, d.OutputDomain, "conversion result")
        a, b = stage.AddressesA, stage.AddressesB
        words = banks[stage.Method][stage.TwiddleIndices - 1, None]
        product = ne.native(y[b], words, stage.Method, stage.Operand.OutputDomain)[0]
        left = y[a]
        for role, dest, z, desc in (
            ("A", a, left + product, stage.StoreA),
            ("B", b, left - product, stage.StoreB),
        ):
            ne.check_interval(z, desc.InputDomain, "raw store")
            if stage.Policy == "L":
                stored = store_baselines.correct(z, role, "SIGN_SHIFT")
            elif bypassable(desc, 20):
                stored = z
            else:
                stored = ne.normal(z, desc)[0]
            ne.check_interval(stored, desc.OutputDomain, "optimized store")
            y[dest] = stored
        _equal(y, reference_stages[h], "exact stage " + str(h + 1))
    return ne.normal(y, plan.Exit)[0]


def check(out: Path, banks: dict):
    """Check every archived distinct word, including all five pure controls."""
    if not __debug__:
        raise RuntimeError("Enable Python assertions")
    x, expected = _load("input", INPUT), _load("expected", EXPECTED)
    words = json.loads((DATA / "vectors_words.json").read_text(encoding="utf8"))
    unique = set(map(tuple, words))
    assert len(words) == len(unique) == 28
    assert all((t,) * 7 in unique for t in model.TOKENS)
    ref, stages = ne.reference(x)
    _equal(ref, expected, "canonical forward transform")
    _equal(ne.polynomial_oracle(x), expected, "direct polynomial oracle")
    rows = []
    for tokens in words:
        label = "|".join(tokens)
        plan, cost = model.plan(tuple(tokens), banks)
        actual, states, ledger = ne.execute(x, plan, banks)
        assert ledger == vars(cost)
        _equal(actual, expected, label)
        for h, state in enumerate(states):
            _equal(state % ne.Q, stages[h], label + " residue stage " + str(h + 1))
        result = _optimized(x, plan, banks, states)
        _equal(result, expected, label + " optimized")
        rows.append(
            [
                label,
                len(set(tokens)) == 1,
                x.shape[1],
                len(states),
                ne.digest_array(actual),
                ne.digest_array(result),
            ]
        )
    with (out / "vector_checks.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "policy",
                "homogeneous",
                "vectors",
                "exact_stages",
                "reference_sha256",
                "optimized_sha256",
            ]
        )
        writer.writerows(rows)
    return {"words": len(words), "vectors": x.shape[1], "canonical_sha256": EXPECTED}
