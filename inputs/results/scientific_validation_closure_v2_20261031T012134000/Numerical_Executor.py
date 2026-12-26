"""Independent exact-integer implementation of the documented frozen arithmetic.

No MATLAB calls, scheduling, ranking, file discovery or prospective inputs.
The reference, direct polynomial oracle, plan executor and memory replay are
separate paths. NumPy int64 is safe only within the checked frozen <=52-bit bounds.
"""

import hashlib

import numpy as np

Q = 3329
FIELDS = (
    "Add",
    "Sub",
    "Mul",
    "Shift",
    "AND",
    "XOR",
    "Compare",
    "BoolAND",
    "BoolOR",
    "Negate",
    "Cast",
    "Lookup",
    "Select",
    "Slots",
    "ModularMul",
    "NormalizationCalls",
    "Division",
)
ADDITIVE = (
    "Add",
    "Sub",
    "Mul",
    "Shift",
    "AND",
    "XOR",
    "Compare",
    "BoolAND",
    "BoolOR",
    "Negate",
    "Cast",
    "Lookup",
    "Division",
)


def digest_array(x):
    return hashlib.sha256(np.asarray(x, dtype="<i8").tobytes(order="F")).hexdigest()


def ledger(x):
    return {k: int(getattr(x, k)) if hasattr(x, k) else 0 for k in FIELDS}


def total(c):
    return sum(c[k] for k in ADDITIVE)


def zero():
    return {k: 0 for k in FIELDS}


def add(c, b, n=1):
    for k in c:
        c[k] += n * b.get(k, 0)


def bitrev7(i):
    return int(format(i, "07b")[::-1], 2)


def reference(x):
    """NIST FIPS203 Algorithm9, with independent modular-power twiddles."""
    y = np.asarray(x, dtype=np.int64).copy() % Q
    states = []
    index = 1
    assert y.ndim == 2 and y.shape[0] == 256
    for length in (128, 64, 32, 16, 8, 4, 2):
        for start in range(0, 256, 2 * length):
            zeta = pow(17, bitrev7(index), Q)
            index += 1
            a = y[start : start + length].copy()
            t = zeta * y[start + length : start + 2 * length] % Q
            y[start : start + length] = (a + t) % Q
            y[start + length : start + 2 * length] = (a - t) % Q
        states.append(y.copy())
    assert index == 128
    return y, states


def polynomial_oracle(x):
    """FIPS203 Eq4.12/4.13: direct residues modulo X^2-gamma, no butterflies."""
    powers = np.array(
        [[pow(pow(17, 2 * bitrev7(i) + 1, Q), j, Q) for j in range(128)] for i in range(128)],
        dtype=np.int64,
    )
    x = np.asarray(x, dtype=np.int64) % Q
    y = np.empty_like(x)
    y[::2] = powers @ x[::2] % Q
    y[1::2] = powers @ x[1::2] % Q
    return y


def check_interval(x, domain, label):
    if not np.all((x >= int(domain[0])) & (x <= int(domain[1]))):
        raise ValueError(label + " interval violation")


def normal(x, d, target=None):
    domain = np.asarray(d.InputDomain, dtype=np.int64)
    target = np.asarray(d.Target if target is None else target, dtype=np.int64)
    x = np.asarray(x, dtype=np.int64)
    check_interval(x, domain, "normalizer input")
    inside = domain[0] >= target[0] and domain[1] <= target[1]
    k = 0 if inside else max((max(0, -int(domain[0])) + Q - 1) // Q, max(0, int(domain[1])) // Q)
    lazy = str(d.Variant) == "LBN_TARGET_ONE_SLOT"
    if lazy:
        assert (
            not d.UseV6 and list(target) == [0, 3355] and domain[0] >= -3328 and domain[1] <= 6683
        )
        k = int(not inside)

    def signed_width(v):
        pos = max(0, max(int(z) for z in v))
        neg = max(1, -min(int(z) for z in v))
        return max(1, 1 + pos.bit_length(), 1 + (neg - 1).bit_length())

    width = signed_width(list(domain) + list(domain - Q) + list(domain + Q))
    if bool(d.UseV6) and str(d.Variant) == "FIXED_QUOTIENT" and k:
        width = max(width, signed_width([0, 852224 * 1290167]))
    if width != int(d.BoundWidth) or width > 52:
        raise ValueError("Normalizer width contract mismatch")
    c = zero()
    c.update(Compare=2, BoolOR=1, Cast=2, NormalizationCalls=1)
    z = x.copy()
    need = (z < target[0]) | (z > target[1])
    if bool(d.UseV6) and str(d.Variant) == "FIXED_QUOTIENT" and k:
        assert list(target) == [0, 3355] and domain[0] >= -426112 and domain[1] <= 426112
        u = z + 426112
        product = u * 1290167
        quotient = product >> 32
        r = u - quotient * Q
        candidate = r - Q
        cmask = -(r >= Q).astype(np.int64)
        canonical = r ^ ((r ^ candidate) & cmask)
        nmask = -need.astype(np.int64)
        z = z ^ ((z ^ canonical) & nmask)
        c.update(
            Add=1,
            Sub=2,
            Mul=2,
            Shift=1,
            Compare=3,
            Cast=4,
            Negate=2,
            AND=2,
            XOR=4,
            Select=2,
            Slots=1,
        )
    else:
        for _ in range(k):
            minus = z - Q
            plus = z + Q
            nm = -(need & (z < 0)).astype(np.int64)
            pm = -(need & (z >= Q)).astype(np.int64)
            first = z ^ ((z ^ plus) & nm)
            z = first ^ ((first ^ minus) & pm)
        if k:
            c.update(
                Add=k,
                Sub=k,
                Compare=2 + 2 * k,
                BoolAND=2 * k,
                Cast=2 + 2 * k,
                Negate=2 * k,
                AND=2 * k,
                XOR=4 * k,
                Select=2 * k,
                Slots=k,
            )
    if k != int(d.K) or c != ledger(d.Cost):
        raise ValueError("normalizer ledger/slot contract mismatch")
    check_interval(z, d.OutputDomain, "normalizer output")
    check_interval(z, target, "normalizer target")
    if not np.all((z - x) % Q == 0):
        raise ValueError("normalizer congruence failure")
    return z, c


def native(a, c, method, domain):
    a = np.asarray(a, dtype=np.int64)
    c = np.asarray(c, dtype=np.int64)
    check_interval(a, domain, "native operand")
    product = a * c
    if np.any(np.abs(product) > 2**52):
        raise ValueError("exact arithmetic width exceeded")
    cost = zero()
    cost.update(ModularMul=1, Lookup=1)
    if method == "plantard":
        low = product & 4294967295
        signed = low - 4294967296 * (low >= 2147483648).astype(np.int64)
        hi = signed >> 16
        r = ((hi + 8) * Q) >> 16
        cost.update(Mul=3, Add=1, Sub=1, Shift=2, AND=1, Compare=1, Cast=8)
        # b is the precomputed q-inverse operand's ordinary coefficient.
        b = (c * Q) & 4294967295
        if np.any(b > 3328):
            raise ValueError("Invalid Plantard constant encoding")
        expected = a * (b % Q) * (-pow(2**32, -1, Q)) % Q
        check_interval(r, [-1664, 1664], "Plantard output")
    elif method == "barrett":
        check_interval(product, [0, 11082240], "Barrett product")
        quotient = (product * 5039) >> 24
        pre = product - quotient * Q
        r = pre - Q * (pre >= Q).astype(np.int64)
        cost.update(Mul=4, Sub=2, Shift=1, Compare=1, Cast=4)
        expected = product % Q
        check_interval(r, [0, 3328], "Barrett output")
    elif method == "kred":
        check_interval(product, [0, 11075584], "K-RED product")
        top = product >> 18
        low = product & 262143
        address = top * 262144
        quotient = address // Q
        reduced = low + address - quotient * Q
        pre = (reduced >> 8) - 13 * (reduced & 255)
        r = pre + Q * (pre < 0).astype(np.int64)
        cost.update(Mul=5, Add=2, Sub=2, Shift=2, AND=2, Division=1, Compare=1, Cast=10)
        expected = product * pow(256, -1, Q) % Q
        check_interval(r, [0, 3328], "K-RED output")
    else:
        raise ValueError("Unknown native reducer")
    if not np.array_equal(r % Q, expected % Q):
        raise ValueError("Native congruence failure: " + method)
    return r, cost


def target_for(d, method, edge=False):
    if hasattr(d, "Target"):
        return np.asarray(d.Target, dtype=np.int64)
    if edge:
        return np.array([0, 3328], dtype=np.int64)
    return np.array(
        [-426112, 426112]
        if method == "plantard"
        else [0, 3355]
        if method == "barrett"
        else [0, 3328],
        dtype=np.int64,
    )


def execute(x, plan, banks):
    x = np.asarray(x, dtype=np.int64)
    assert x.ndim == 2 and x.shape[0] == 256
    check_interval(x, [-6658, 6657], "entry")
    actual = zero()
    states = []
    y, c = normal(x, plan.Entry, target_for(plan.Entry, "", True))
    add(actual, c, 256)
    for h, st in enumerate(plan.Stages, 1):
        if h > 1:
            y, c = normal(y, st.Boundary, target_for(st.Boundary, st.Method))
            add(actual, c, 256)
        a = np.asarray(st.AddressesA, dtype=np.int64)
        b = np.asarray(st.AddressesB, dtype=np.int64)
        # Existing banks omit AppendixA index0, so MATLAB TwiddleIndices are shifted by1.
        if hasattr(st, "TwiddleIndices"):
            indices = np.asarray(st.TwiddleIndices, dtype=np.int64) - 1
        else:
            indices = 2 ** (h - 1) + a // (2 * (2 ** (8 - h))) - 1
        cc = np.asarray(banks[st.Method], dtype=np.int64)[indices, None]
        r, nc = native(y[b], cc, str(st.Method), st.Operand.OutputDomain)
        if nc != ledger(st.Native):
            raise ValueError("Native ledger differs from plan")
        ya, ca = normal(y[a] + r, st.StoreA, target_for(st.StoreA, st.Method))
        yb, cb = normal(y[a] - r, st.StoreB, target_for(st.StoreB, st.Method))
        y[a] = ya
        y[b] = yb
        states.append(y.copy())
        add(actual, nc, 128)
        add(actual, ca, 128)
        add(actual, cb, 128)
        actual["Add"] += 128
        actual["Sub"] += 128
    y, c = normal(y, plan.Exit, target_for(plan.Exit, "", True))
    add(actual, c, 256)
    return y, states, actual


def replay(events, g, x, banks, expected_states, expected_final):
    """Completion-ordered physical bank/row memory replay; no scheduler calls."""
    count = int(g.Arch.Banks)
    x = np.asarray(x, dtype=np.int64)

    def loc(addr):
        row, bank = divmod(addr, count)
        h = row
        if g.Mapping == "XOR":
            while h:
                bank ^= h % count
                h //= count
        return bank + count * row

    locations = [loc(i) for i in range(256)]
    memory = np.empty_like(x)
    memory[locations] = x
    values = {}
    stage_checks = 0
    reads = writes = 0
    for e in sorted(events, key=lambda z: (z["Finish"], z["ID"])):
        sem = e["Semantic"]
        i = e["ID"]
        if not sem:
            continue
        if sem in (1, 2):
            location = e["Bank"] + count * e["PhysicalRow"]
            if location != loc(e["Address"]):
                raise ValueError("Physical bank/row alias")
        if sem == 1:
            values[i] = memory[location].copy()[None, :]
            reads += 1
        elif sem == 2:
            memory[location] = values[e["Source1"]][0]
            writes += 1
        elif sem == 3:
            a = values[e["Source1"]]
            b = values[e["Source2"]]
            values[i] = np.vstack((a + b, a - b))
        elif sem == 4:
            ctx = g.Contexts[e["Context"] - 1]
            v = values[e["Source1"]][e["SourceIndex"] - 1 : e["SourceIndex"]]
            values[i] = normal(v, ctx.Desc, ctx.Target)[0]
        elif sem == 5:
            ctx = g.Native[e["Context"] - 1]
            values[i] = native(
                values[e["Source1"]], values[e["Source2"]], str(ctx.Method), ctx.Domain
            )[0]
        elif sem == 6:
            method = ("barrett", "plantard", "kred")[e["Context"] - 1]
            values[i] = np.full((1, x.shape[1]), int(banks[method][e["Address"]]), dtype=np.int64)
        elif sem == 7:
            phase = e["Context"]
            if phase in range(1, 8):
                if not np.array_equal(memory[locations], expected_states[phase - 1]):
                    raise ValueError("Stage representative replay mismatch")
                stage_checks += x.shape[1]
        else:
            raise ValueError("Unknown semantic opcode")
    y = memory[locations]
    if not np.array_equal(y, expected_final):
        raise ValueError("Final memory replay mismatch")
    if reads != 2304 or writes != 2304 or stage_checks != 7 * x.shape[1]:
        raise ValueError("Memory replay coverage incomplete")
    return dict(
        PASS=True,
        Polynomials=x.shape[1],
        StagePolynomialChecks=stage_checks,
        ReadEvents=reads,
        WriteEvents=writes,
        CoefficientReads=reads * x.shape[1],
        CoefficientWrites=writes * x.shape[1],
        FinalSHA256=digest_array(y),
    )
