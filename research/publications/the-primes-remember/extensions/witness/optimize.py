"""Enclose the best cutoff for one retained prime. Run with standard Python 3."""
import argparse
import json
from fractions import Fraction as F
from pathlib import Path

from rational_base import log, outward, prime

P = 258721
H = 3840
A = F(4, H)


def enclose_log(x):
    # Compress each independently proved rational enclosure outward before reuse.
    scale = 10**48
    lo, hi = log(x)
    return F(lo.numerator*scale//lo.denominator, scale), F(-((-hi.numerator*scale)//hi.denominator), scale)


C = enclose_log(9239)
LP = enclose_log(P)


def certificate(left, right):
    """Enclose the model on a short interval r=sqrt(Y) lying above sqrt(p)."""
    assert left*left >= P and right >= left
    def base_factor(r):
        return (r-1)/(r+1)
    def prime_factor(r):
        return 4*(r*r-P)/(P*(r+1)**2)
    # Both rational factors are increasing. The log prefactor decreases and stays positive here.
    lo = C[0] - A*enclose_log(right)[1]
    hi = C[1] - A*enclose_log(left)[0]
    assert lo > 0
    return (lo*base_factor(left)+LP[0]*prime_factor(left),
            hi*base_factor(right)+LP[1]*prime_factor(right))


def derivative(r):
    lr = enclose_log(r)
    geometric = (r-1/r)/2
    coeff = 4*(r/P+1)/(r+1)
    return (C[0]-A*(lr[1]+geometric)+coeff*LP[0],
            C[1]-A*(lr[0]+geometric)+coeff*LP[1])


def positive(r):
    lo, hi = derivative(r)
    if lo > 0:
        return True
    if hi < 0:
        return False
    raise ArithmeticError("Derivative enclosure contains zero; increase precision.")


def difference(x, y):
    return x[0]-y[1], x[1]-y[0]


def verify():
    assert prime(P) and prime(9239) and P%18480 == 1 and pow(P,4619,9239) == 9238
    left, right = F(17518), F(17519)
    assert positive(left) and not positive(right)
    for _ in range(68):
        mid = (left+right)/2
        if positive(mid):
            left = mid
        else:
            right = mid
    at = {r:certificate(F(r),F(r)) for r in (17500,17517,17518,17519)}
    best = certificate(left,right)
    assert at[17518][0] > max(at[17517][1],at[17519][1])
    assert F("9.12016206412") < at[17518][0] <= at[17518][1] < F("9.12016206413")
    gain = difference(best,at[17518])
    assert 0 < gain[0] < gain[1] < F("0.000000000000053")
    return dict(Q=18480,d=9239,h=H,prime=P,square_cutoff=17518**2,
                root_bracket=outward((left,right),22),continuous_Y=outward((left**2,right**2),17),
                value_at_integer_root={str(r):outward(b,32) for r,b in at.items()},
                continuous_maximum=outward(best,32),continuous_gain_over_best_integer_root=outward(gain,32),
                improvement_over_17500=outward(difference(at[17518],at[17500]),32),
                integer_sqrt_optimum=17518,bisection_steps=68,log_enclosure_digits=48)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",type=Path)
    args = parser.parse_args()
    record = verify()
    if args.check:
        if record != json.loads(args.check.read_text()):
            raise SystemExit("Recorded certificate differs.")
        print("PASS: primality, character, derivative brackets, integer neighbors and continuous gap.")
    else:
        print(json.dumps(record,indent=2))
