"""Replay the Q=8, d=7 Gaussian coherence bounds from rational proposals and FLINT."""

import argparse
import hashlib
import json
from fractions import Fraction
from math import gcd
from pathlib import Path
from time import perf_counter

import flint
from flint import acb_series, arb, ctx, dirichlet_char, fmpq


HERE = Path(__file__).resolve().parent
BASE = (
    (1, [1]),
    (-4, [0, 1, 0, -1]),
    (8, [0, 1, 0, -1, 0, -1, 0, 1]),
    (-8, [0, 1, 0, 1, 0, -1, 0, -1]),
)
XI = [0, 1, 1, -1, 1, -1, -1]
TIMES = (1, 4, 16)


def require(test, message):
    if not test:
        raise ValueError(message)


def finite(value):
    require(value.is_finite(), "Nonfinite interval")
    return value


def fixed(number, digits):
    sign = "-" if number < 0 else ""
    whole, frac = divmod(abs(number), 10**digits)
    return f"{sign}{whole}.{frac:0{digits}d}"


def endpoints(value, digits=20):
    """Round the whole ball outwards to a pair of exact fixed-point decimals."""
    scaled = finite(value) * 10**digits
    lower = int(scaled.lower().floor().fmpz())
    upper = int(scaled.upper().ceil().fmpz())
    return [fixed(lower, digits), fixed(upper, digits)]


def rational(text):
    x = Fraction(text)
    return arb(fmpq(x.numerator, x.denominator))


def match_twist(base):
    q = 7 * len(base)
    expected = [base[n % len(base)] * XI[n % 7] for n in range(q)]
    matches = []
    for label in range(1, q):
        if gcd(label, q) != 1:
            continue
        chi = dirichlet_char(q, label)
        if chi.conductor() == q and chi.is_primitive() and chi.is_real() and not chi.is_principal():
            if all(chi(n) == expected[n] for n in range(q)):
                matches.append(chi)
    require(len(matches) == 1, f"Could not uniquely identify character modulo {q}")
    return matches[0]


def full_mass(chi):
    series = acb_series([1, 1], prec=2).dirichlet_l(chi)
    L, derivative = series[0], series[1]
    require(L.is_finite() and derivative.is_finite() and L.real > 0, "Invalid L(1) jet")
    require(L.imag.is_zero() and derivative.imag.is_zero(), "Unexpected imaginary L(1) jet")
    gamma_factor = ((arb(1) + chi.parity()) / 2).digamma()
    W = finite((arb(chi.modulus()) / arb.pi()).log() + gamma_factor + 2 * (derivative / L).real)
    require(W > 0, "Nonpositive total mass")
    return W, endpoints(L.real), endpoints(derivative.real)


def sign_witness(chi, left, right):
    values = [chi.hardy_z(x) for x in (left, right)]
    for v in values:
        require(v.is_finite() and v.imag.is_zero(), "Invalid Hardy Z enclosure")
    a, b = (v.real for v in values)
    require((a < 0 and b > 0) or (a > 0 and b < 0), "No certified change of sign")
    return [endpoints(a), endpoints(b)]


def occurrences(chi, proposals, cut, W):
    records, atoms = [], []
    last = Fraction(0)
    for left_text, right_text in proposals:
        a, b = Fraction(left_text), Fraction(right_text)
        require(last < a < b < cut, "Overlapping, unsorted, or out-of-range brackets")
        last = b
        left, right = rational(left_text), rational(right_text)
        positive = sign_witness(chi, left, right)
        negative = sign_witness(chi, -right, -left)
        frequency = finite(left.union(right))
        raw_weight = finite(1 / (arb(1) / 4 + frequency * frequency))
        probability = finite(raw_weight / W)
        require(probability > 0, "Nonpositive occurrence weight")
        records.append({
            "positive": [left_text, right_text], "negative": ["-" + right_text, "-" + left_text],
            "Z_at_positive_endpoints": positive, "Z_at_negative_endpoints": negative,
            "raw_weight_each_sign": endpoints(raw_weight),
            "normalized_weight_each_sign": endpoints(probability),
        })
        atoms.append((frequency, probability, raw_weight))
    return records, atoms


def retained_coherence(atoms):
    # Treat each bracket and its conjugate as two unit occurrences. All cross terms
    # survive, including coincidences across characters and multiple occurrences.
    sums = {t: arb(0) for t in TIMES}
    for i, (g, p, _) in enumerate(atoms):
        two_p2 = 2 * p * p
        for t in TIMES:
            opposite = finite((-2 * t * t * g * g).exp())
            sums[t] += two_p2 * (1 + opposite)
        for j in range(i):
            other, weight, _ = atoms[j]
            diff, plus = g - other, g + other
            # Multiplication handles a ball straddling zero. Both exact differences
            # have nonnegative square. Clipping a negative lower endpoint is safe.
            a = finite(diff * diff).nonnegative_part() / 2
            b = finite(plus * plus).nonnegative_part() / 2
            four_pq = 4 * p * weight
            for t in TIMES:
                same = finite((-t * t * a).exp())
                opposite = finite((-t * t * b).exp())
                sums[t] += four_pq * (same + opposite)
    return {t: finite(k) for t, k in sums.items()}


def calculate(path, bits):
    ctx.prec = bits
    payload = path.read_bytes()
    data = json.loads(payload)
    require([data[k] for k in ("Q", "d", "h", "cut")] == [8, 7, 4, 80], "Wrong control")
    require(data["source_row_sizes"] == [202, 289, 333, 333, 325, 413, 457, 457], "Wrong layout")
    require([r["source_row"] for r in data["twists"]] == [5, 6, 7, 8], "Wrong row order")
    chars = [match_twist(base) for _, base in BASE]
    masses = [full_mass(chi) for chi in chars]
    total = finite(sum((row[0] for row in masses), arb(0)))
    character_rows, atoms = [], []
    for (D, _), chi, (Wchi, L, Lprime), row in zip(BASE, chars, masses, data["twists"]):
        records, these = occurrences(chi, row["positive"], data["cut"], total)
        retained_raw = finite(2 * sum((a[2] for a in these), arb(0)))
        require(0 < retained_raw and retained_raw < Wchi, "Invalid character mass accounting")
        character_rows.append({
            "source_row": row["source_row"], "base_discriminant": D, "twist_discriminant": -7 * D,
            "conductor": int(chi.modulus()), "conrey": int(chi.number()), "parity": int(chi.parity()),
            "L_at_1": L, "Lprime_at_1": Lprime, "W_chi": endpoints(Wchi),
            "retained_raw_mass_both_signs": endpoints(retained_raw), "positive_count": len(records),
            "occurrences": records,
        })
        atoms.extend(these)
    require([c["positive_count"] for c in character_rows] == [45, 62, 71, 71], "Unexpected selection")
    retained_raw = finite(2 * sum((a[2] for a in atoms), arb(0)))
    fraction = finite(retained_raw / total)
    eta = finite(1 - fraction)
    require(eta > 0 and eta < 1, "Invalid omitted mass")
    # x(2-x) increases for x in [0,1]. A rigorous upper endpoint is enough.
    eta_hi = eta.upper()
    omitted_pairs = finite(eta_hi * (2 - eta_hi))
    window, verified = {}, {}
    for t, ks in retained_coherence(atoms).items():
        require(ks > 0 and ks < 1, "Invalid partial coherence")
        direct_hi = finite(ks + omitted_pairs)
        norm_hi = finite(ks.sqrt() + eta_hi)
        sharper_hi = finite(norm_hi * norm_hi)
        lower = endpoints(ks)[0]
        upper = min(direct_hi.upper(), sharper_hi.upper(), arb(1))
        verified[t] = (ks.lower(), upper)
        window[str(t)] = {
            "K_retained": endpoints(ks), "K_universal": [lower, endpoints(direct_hi)[1]],
            "K_full": [lower, endpoints(upper)[1]],
        }
    require(verified[1][0] > verified[4][1] and verified[4][0] > verified[16][1],
            "The reported window enclosures do not separate")
    return {
        "schema": "Q8d7TwistGaussianCoherenceV1", "Q": 8, "d": 7, "h": 4,
        "conditional_input": "Every nontrivial zero of the four indicated primitive Dirichlet L-functions lies on Re(s)=1/2.",
        "python_flint": flint.__version__, "FLINT": flint.__FLINT_VERSION__, "precision_bits": bits,
        "candidate_sha256": hashlib.sha256(payload).hexdigest(), "source_sha256": data["source_sha256"],
        "maximum_proposal_ordinate": data["cut"], "positive_count": len(atoms),
        "signed_count": 2 * len(atoms), "total_raw_mass": endpoints(total),
        "B_d": endpoints(total / data["h"]), "retained_raw_mass": endpoints(retained_raw),
        "retained_probability": endpoints(fraction), "omitted_probability": endpoints(eta),
        "universal_omitted_pair_mass_upper": endpoints(omitted_pairs)[1],
        "characters": character_rows, "windows": window,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, default=HERE / "candidates.json")
    parser.add_argument("--bits", type=int, default=128)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--out", type=Path, help="write the portable certificate")
    choice.add_argument("--verify", type=Path, help="recalculate and compare the complete saved certificate")
    args = parser.parse_args()
    start = perf_counter()
    result = calculate(args.candidates, args.bits)
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n")
    if args.verify:
        require(result == json.loads(args.verify.read_bytes()), "Saved certificate differs from replay")
    summary = {k: result[k] for k in ("precision_bits", "signed_count", "retained_probability", "windows")}
    print(json.dumps(summary, indent=2))
    print(f"PASS ({perf_counter() - start:.3f} seconds)")
