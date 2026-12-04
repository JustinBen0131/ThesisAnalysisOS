"""Cross-check the portable decimal readback by directly summing its signed atoms."""

import argparse
import json
from fractions import Fraction
from pathlib import Path
from time import perf_counter

from flint import arb, ctx, fmpq


def exact(text):
    value = Fraction(text)
    return arb(fmpq(value.numerator, value.denominator))


def interval(pair):
    lower, upper = pair
    if Fraction(lower) > Fraction(upper):
        raise ValueError("Inverted decimal interval")
    ball = exact(lower).union(exact(upper))
    if not ball.is_finite():
        raise ValueError("Nonfinite input interval")
    return ball


def check(predicate, detail):
    if not predicate:
        raise ValueError(detail)


def audit(path):
    ctx.prec = 192
    data = json.loads(path.read_bytes())
    times = (1, 4, 16)
    total = sum((interval(c["W_chi"]) for c in data["characters"]), arb(0))
    check(total.is_finite() and total > 0 and total.overlaps(interval(data["total_raw_mass"])),
          "Inconsistent total mass")
    atoms = []
    for row in data["characters"]:
        prev = Fraction(0)
        for occurrence in row["occurrences"]:
            lo, hi = map(Fraction, occurrence["positive"])
            check(prev < lo < hi, "Overlapping brackets within one character")
            prev = hi
            check(tuple(map(Fraction, occurrence["negative"])) == (-hi, -lo), "Missing conjugate")
            for sign in ("negative", "positive"):
                left, right = (interval(v) for v in occurrence[f"Z_at_{sign}_endpoints"])
                check((left < 0 and right > 0) or (right < 0 and left > 0), "Uncertified sign")
                g = interval(occurrence[sign])
                # Derive each weight anew from its signed frequency and the full mass.
                w = 1 / ((arb(1) / 4 + g * g) * total)
                check(w.is_finite() and w > 0 and w.overlaps(interval(occurrence["normalized_weight_each_sign"])),
                      "Invalid normalized weight")
                atoms.append((g, w))
    check(len(atoms) == data["signed_count"] == 498, "Wrong occurrence count")
    fraction = sum((w for _, w in atoms), arb(0))
    eta = 1 - fraction
    check(eta.is_finite() and eta > 0 and eta < 1 and eta.overlaps(interval(data["omitted_probability"])),
          "Invalid omitted probability")
    # The only optimization here is the exact symmetry of an ordered pair (i,j).
    # Signs were expanded above. No folding or character aggregation enters this sum.
    diagonal = sum((w * w for _, w in atoms), arb(0))
    partial = {t: diagonal for t in times}
    for i, (g, w) in enumerate(atoms):
        for j in range(i):
            h, v = atoms[j]
            d = g - h
            half_square = (d * d).nonnegative_part() / 2
            pair = 2 * v * w
            for t in times:
                kernel = (-t * t * half_square).exp()
                check(kernel.is_finite(), "Nonfinite Gaussian kernel")
                partial[t] += pair * kernel
    # These public decimals are rounded out beyond each readback, including its
    # propagated interval uncertainty. Verify each lower and upper bound separately.
    public = {1: ("0.14248729", "0.17149328"), 4: ("0.09328595", "0.11701193"),
              16: ("0.06644603", "0.08667953")}
    for t, k in partial.items():
        check(k.is_finite() and k.overlaps(interval(data["windows"][str(t)]["K_retained"])),
              f"Retained sum mismatch for T={t}")
        rkhs_upper = eta.upper() + k.sqrt()
        rkhs_upper = rkhs_upper * rkhs_upper
        direct_upper = k + eta.upper() * (2 - eta.upper())
        lo, hi = map(exact, public[t])
        check(rkhs_upper.is_finite() and direct_upper.is_finite() and k > lo and rkhs_upper < hi
              and rkhs_upper < direct_upper, f"Readback misses the claimed interval at T={t}")
        print(f"T={t:2d}  K in [{public[t][0]}, {public[t][1]}]")
    print(f"{len(atoms)} signed occurrences, {len(atoms) * (len(atoms) - 1) // 2} unordered distinct pairs per window")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("certificate", nargs="?", type=Path, default=Path(__file__).with_name("certificate.json"))
    args = parser.parse_args()
    start = perf_counter()
    audit(args.certificate)
    print(f"PASS ({perf_counter() - start:.3f} seconds at 192 bits)")
