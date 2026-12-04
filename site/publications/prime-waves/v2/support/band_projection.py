"""Reproduce the explicit-formula projection floors for a chosen wave budget.

Interval arithmetic is exact rational arithmetic rounded outward. A small exact
polynomial example checks the dimension, deleted modes and quadrature constants.
"""
from fractions import Fraction
from math import gcd, isqrt
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "finite"))
from verify_finite_window import SCALE, box, log_integer, positive_prime_powers

Q, D, H, P = 18480, 9239, 3840, 258721
X = 9110641
BUDGETS = (0, 1, 2, 3, 4, 5, 8, 10, 20, 50, 100, 392, 1000, 1715, 1716, 1860, 1861, 2000, 2007, 2008, 5000)


def dot(left, right):
    return sum(x * y for x, y in zip(left, right))


def project(cols, row):
    values = list(row)
    for v in cols:
        multiple = dot(values, v) / dot(v, v)
        values = [a - multiple * b for a, b in zip(values, v)]
    return values


def powers(x, y, size):
    real, imag = Fraction(1), Fraction(0)
    out = []
    for _ in range(size):
        out.append((real, imag))
        real, imag = x*real-y*imag, x*imag+y*real
    return [a for a,b in out], [b for a,b in out]


def example():
    size = 10
    rows = [[Fraction(1)]*size, [Fraction(3,4)**j for j in range(size)]]
    for x, y in [(3,4),(5,12)]:
        h = {3:5,5:13}[x]
        rows.extend(powers(Fraction(x,h),Fraction(y,h),size))
    orthogonal = []
    for row in rows:
        v = project(orthogonal, row)
        assert dot(v,v)
        orthogonal.append(v)
    unit = [[Fraction(int(i == j)) for i in range(size)] for j in range(size)]
    projection = [project(orthogonal, row) for row in unit]
    assert all(dot(row, constraint) == 0 for row in projection for constraint in rows)
    for i in range(size):
        for j in range(size):
            assert projection[i][j] == projection[j][i] == dot(projection[i],projection[j])
    trace = sum(projection[i][i] for i in range(size))
    assert trace == size-len(rows) == 4
    # The pointwise sum for this free, unmuted direction cannot exceed size.
    real, imag = powers(Fraction(8,17),Fraction(15,17),size)
    leverage = sum(dot(row,real)**2+dot(row,imag)**2 for row in projection)
    assert 0 < leverage < size
    return {"M":size, "constraints":len(rows), "trace":int(trace),
            "free_direction_leverage":[leverage.numerator,leverage.denominator],
            "checked":"exact symmetric projector, idempotence, offset, two real frequencies, one imaginary argument and the Bessel bound at a free direction"}


def interval(value):
    def dec(n):
        return f"{n//SCALE}.{n%SCALE:048d}"
    return [dec(value.lo), dec(value.hi)]


def budget(k, width, conductor_margin):
    M = (8*(k+1)+2)//3
    rank = M-2*k-2
    assert rank > 0
    a = width/(4*M)
    result = (a*a*a*rank*conductor_margin/(3*H*M)).sqrt()/(1+a*a/4)
    return {"k":k,"M":M,"dimension_at_least":rank,"lower_bound_constant_interval":interval(result)}


def progression_census(limit):
    terms = []
    for n in range(Q+1, limit+1, Q):
        first = next((v for v in range(2, isqrt(n)+1) if n % v == 0), n)
        rest = n
        while rest % first == 0:
            rest //= first
        residue = pow(n, (D-1)//2, D)
        if rest == 1 and residue != 1:
            terms.append([n, first, 1 if residue == 0 else 2])
    return terms


def answer():
    assert sum(gcd(i,Q)==1 for i in range(Q))==H
    bad = [q for q in (2,3,5,7,11) if pow(q,(D-1)//2,D)!=1]
    assert not bad and Q == 2**4*3*5*7*11
    contributions = positive_prime_powers(Q,D,10**7)
    assert contributions == progression_census(10**7)
    assert contributions[0] == [P,P,2]
    log_d=log_integer(D)
    penalty=box(0)
    candidates={}
    for n, prime, weight in contributions:
        candidates[n] = log_d-penalty
        penalty += 2*weight*log_integer(prime)/box(n).sqrt()
    candidates[10**7] = log_d-penalty
    before = [row for row in contributions if row[0]<X]
    assert len(before)==68 and X in candidates
    # Selecting a valid test width only strengthens a lower bound. Include the
    # examined search range and keep the final interval bound independently usable.
    scores = {n: budget(2000,log_integer(n),margin)["lower_bound_constant_interval"]
              for n,margin in candidates.items()}
    assert all(scores[X][0] > hi for n,(lo,hi) in scores.items() if n!=X)
    rows=[budget(k,log_integer(X),candidates[X]) for k in BUDGETS]
    first=[budget(k,log_integer(P),log_d) for k in (1715,1716)]
    by_k={row["k"]:row for row in rows}
    target=Fraction(1,4000000)
    assert Fraction(first[0]["lower_bound_constant_interval"][0])>target
    assert Fraction(first[1]["lower_bound_constant_interval"][1])<target
    assert Fraction(by_k[2007]["lower_bound_constant_interval"][0])>target
    assert Fraction(by_k[2008]["lower_bound_constant_interval"][1])<target
    return {"Q":Q,"d":D,"h":H,"first_positive_prime_power":P,
            "prime_divisors_of_Q_with_twist_one":[2,3,5,7,11],
            "X":X,"normalized_width":"natural log of X","M_rule":"ceil(8(k+1)/3)",
            "conductor_margin_interval":interval(candidates[X]),"contributing_prime_powers_below_X":before,
            "first_prime_only_rows":first,"first_prime_only_minimum_required":1716,
            "width_search":{"budget":2000,"tested_endpoints":sorted(candidates),"upper_cutoff":10**7},
            "test_case":example(),"rows":rows,"target":"0.00000025",
            "minimum_required_waves":2008,
            "scope":"Necessary for long-run accuracy of a fixed fit. The upper interval endpoint bounds the displayed formula, not the attainable error."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write",type=Path);group.add_argument("--check",type=Path)
    args=parser.parse_args()
    content=json.dumps(answer(),indent=2)+"\n"
    if args.write:
        args.write.write_text(content)
    elif args.check.read_text()!=content:
        raise ValueError("Archived band-projection certificate differs from the exact check.")
    print("Two prime-power censuses, exact projection, interval floors and the 2008-wave necessity passed.")


if __name__=="__main__":
    main()
