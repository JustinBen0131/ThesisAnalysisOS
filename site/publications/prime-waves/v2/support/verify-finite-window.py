"""Independently replay the finite-window certificate with standard Python.

Run: python3 verify_finite_window.py [finite_window.json]
No floating-point arithmetic, FLINT, linear algebra library or producer import.
"""
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
import json
from math import factorial, gcd, isqrt
from pathlib import Path
import sys


SCALE = 10**48
BUDGETS = (0, 1, 2, 3, 4, 8, 16, 32, 64)


def ceil_div(n, d):
    return -((-n) // d)


@dataclass(frozen=True)
class Box:
    """Closed interval [lo/SCALE, hi/SCALE] with integer outward rounding."""
    lo: int
    hi: int

    def __add__(self, other):
        other = box(other)
        return Box(self.lo + other.lo, self.hi + other.hi)

    __radd__ = __add__

    def __neg__(self):
        return Box(-self.hi, -self.lo)

    def __sub__(self, other):
        return self + (-box(other))

    def __rsub__(self, other):
        return box(other) + (-self)

    def __mul__(self, other):
        other = box(other)
        products = [x * y for x in (self.lo, self.hi) for y in (other.lo, other.hi)]
        return Box(min(products) // SCALE, ceil_div(max(products), SCALE))

    __rmul__ = __mul__

    def __truediv__(self, other):
        other = box(other)
        assert other.lo > 0 or other.hi < 0
        reciprocal = Box(SCALE**2 // other.hi, ceil_div(SCALE**2, other.lo))
        return self * reciprocal

    def __rtruediv__(self, other):
        return box(other) / self

    def sqrt(self):
        assert self.lo >= 0
        return Box(isqrt(self.lo * SCALE), isqrt(self.hi * SCALE) + 1)


def box(x):
    if isinstance(x, Box):
        return x
    f = Fraction(x)
    return Box(f.numerator * SCALE // f.denominator,
               ceil_div(f.numerator * SCALE, f.denominator))


def rational_hull(lo, hi):
    return Box(box(lo).lo, box(hi).hi)


@lru_cache(None)
def log_unit(x):
    """Twice the atanh series with a positive geometric tail, 1 <= x <= 2."""
    assert 1 <= x <= 2
    z = (x - 1) / (x + 1)
    terms = 60
    partial = 2 * sum(z**(2*j + 1) / (2*j + 1) for j in range(terms))
    tail = 2 * z**(2*terms + 1) / ((2*terms + 1) * (1 - z*z))
    return rational_hull(partial, partial + tail)


def log_integer(n):
    e = n.bit_length() - 1
    return e * log_unit(Fraction(2)) + log_unit(Fraction(n, 2**e))


def exp_small(x):
    """Taylor at zero on [-1,1], bounding both tails by 2/(N+1)!."""
    assert -SCALE <= x.lo <= x.hi <= SCALE
    terms = 55
    answer = term = box(1)
    for j in range(1, terms + 1):
        term = term * x / j
        answer += term
    radius = box(Fraction(2, factorial(terms + 1))).hi
    return answer + Box(-radius, radius)


def cosh_small(x):
    return (exp_small(x) + exp_small(-x)) / 2


@lru_cache(None)
def pi_interval():
    def arctan_reciprocal(n):
        x = Fraction(1, n)
        terms = 40
        partial = sum((-1)**j * x**(2*j + 1) / (2*j + 1) for j in range(terms))
        following = partial + (-1)**terms * x**(2*terms + 1) / (2*terms + 1)
        return rational_hull(min(partial, following), max(partial, following))
    return 16 * arctan_reciprocal(5) - 4 * arctan_reciprocal(239)


def cos_pi_ratio(j, denominator):
    """Reflect to [0,pi/2]. The Lagrange cosine remainder is <=2^(2N+2)/(2N+2)!."""
    if 2 * j > denominator:
        return -cos_pi_ratio(denominator - j, denominator)
    x = pi_interval() * j / denominator
    assert 0 <= x.lo <= x.hi <= 2 * SCALE
    neg_x_square = -(x*x)
    total = term = box(1)
    terms = 32
    for i in range(1, terms + 1):
        term = term * neg_x_square / ((2*i - 1) * (2*i))
        total += term
    radius = box(Fraction(2**(2*terms+2), factorial(2*terms+2))).hi
    return total + Box(-radius, radius)


def positive_prime_powers(q, d, limit):
    """Sieve all primes, enumerate all their powers, use a table of nonzero squares."""
    sieve = bytearray([1]) * (limit + 1)
    sieve[:2] = bytes(2)
    for prime in range(2, isqrt(limit) + 1):
        if sieve[prime]:
            sieve[prime*prime::prime] = bytes((limit - prime*prime)//prime + 1)
    assert sieve[d]
    squares = {n*n % d for n in range(1, d)}
    terms = []
    for prime in range(2, limit + 1):
        if not sieve[prime]:
            continue
        n = prime
        while n <= limit:
            if n % q == 1 and n % d not in squares:
                terms.append([n, prime, 1 if n % d == 0 else 2])
            n *= prime
    return sorted(terms)


def certify_floor(value, published):
    """Check the published decimal is the strict downward rounding to 12 places."""
    proposed = box(Fraction(published))
    assert proposed.lo == proposed.hi
    assert proposed.hi < value.lo <= value.hi < proposed.lo + SCALE // 10**12


def tridiagonal_checks(rows, L, A):
    assert tuple(row["k"] for row in rows) == BUDGETS
    for row in rows:
        k = row["k"]
        m = 3 * (k + 1)
        n = 2 * m + 1
        assert (row["m"], row["bins"]) == (m, n)
        delta = 2 * L / n
        a = delta / 4
        # Use the central second difference of the actual piecewise bin integral.
        side = 2 * A * (cosh_small(a) - 1) / delta
        bin_one = A * (exp_small(a) - exp_small(-a)) * (
                  exp_small(2*a) - exp_small(-2*a)) / delta
        center = bin_one - 2 * cosh_small(2*a) * side
        convolution_norm = 2 + 2 * cosh_small(delta / 2)
        denominator = box(m*n).sqrt() * convolution_norm
        rank = 2 * k + 2
        minimum = center - 2 * side
        assert minimum.lo > (A * delta / 4).hi
        crude = minimum * box(m-rank).sqrt() / denominator
        certify_floor(crude, row["diagonal_floor"])
        total = box(0)
        for j in range(rank + 1, m + 1):
            eigenvalue = center + 2 * side * cos_pi_ratio(j, m+1)
            assert eigenvalue.lo > 0
            total += eigenvalue * eigenvalue
        certify_floor(total.sqrt() / denominator, row["full_tail_floor"])


def projected_matrix_intervals(p, h, L, A, m):
    """Centered exp coordinates, kink primitive, and full two-column Gram inverse."""
    n = 2 * m - 1
    step = 2 * L / n
    sqrt_p = box(p).sqrt()
    log_p = log_integer(p)
    primitive = []
    for i in range(n + 1):
        x = L * (2*i - n) / n
        e = exp_small(x / 2)
        smooth = -2 * sqrt_p * (log_p + x - 2) * e / h
        if 2*i > n:
            smooth += 2 * A * ((e + 1 / e) / 2 - 1)
        primitive.append(smooth)
    means = [(right - left) / step for left, right in zip(primitive, primitive[1:])]
    v = [exp_small(i * step / 2) for i in range(m)]
    s1 = sum(v)
    s2 = sum(x*x for x in v)
    determinant = m * s2 - s1*s1
    assert determinant.lo > 0
    matrix = [[None] * m for _ in range(m)]
    for j in range(m):
        column = means[j:j+m]
        z0 = sum(column)
        z1 = sum(a*b for a, b in zip(v, column))
        a = (s2*z0 - s1*z1) / determinant
        b = (m*z1 - s1*z0) / determinant
        for i, val in enumerate(column):
            matrix[i][j] = val - a - b*v[i]
    return matrix


def positive_inertia(gram, threshold):
    """Fraction-free leading minors, then Jacobi's signature criterion."""
    n = len(gram)
    a = [row.copy() for row in gram]
    for i in range(n):
        a[i][i] -= threshold
    previous = 1
    positives = 0
    for j in range(n):
        pivot = a[j][j]
        assert pivot, "A zero leading minor requires a different inertia certificate"
        positives += (pivot > 0) == (previous > 0)
        for i in range(j+1, n):
            for l in range(i, n):
                value, remainder = divmod(a[i][l]*pivot - a[i][j]*a[j][l], previous)
                assert remainder == 0
                a[i][l] = a[l][i] = value
        previous = pivot
    return positives


def raw_checks(proof, p, h, L, A):
    m = proof["m"]
    n = 2*m-1
    scale = proof["scale"]
    grid = proof["singular_grid_denominator"]
    assert (m, proof["bins"], scale, grid) == (24, n, 10**14, 10**9)
    assert Fraction(proof["entry_error_strict_upper"]) == Fraction(1, scale)
    matrix = proof["matrix"]
    assert len(matrix) == m and all(len(row) == m for row in matrix)
    exact_intervals = projected_matrix_intervals(p, h, L, A, m)
    for integers, intervals in zip(matrix, exact_intervals):
        for integer, interval in zip(integers, intervals):
            assert isinstance(integer, int) and not isinstance(integer, bool)
            # Work in SCALE units; prove both sides of the entry-error inequality.
            assert (integer - 1)*SCALE < scale*interval.lo
            assert scale*interval.hi < (integer + 1)*SCALE
    gram = [[sum(a*b for a, b in zip(row, other)) for other in matrix] for row in matrix]
    floors = proof["singular_lower_numerators"]
    assert len(floors) == m and all(isinstance(s, int) and s >= 0 for s in floors)

    @lru_cache(None)
    def count_above(s):
        return positive_inertia(gram, (s * (scale // grid))**2)

    for j, proposed in enumerate(floors, 1):
        if proposed:
            assert count_above(proposed) >= j
        assert count_above(proposed + 1) < j
    rows = proof["frequency_budgets"]
    assert [row["k"] for row in rows] == [k for k in BUDGETS if 2*k < m-2]
    for row in rows:
        squared = sum(t*t for t in floors[2*row["k"]:])
        distance = box(squared).sqrt() / grid - box(m) / scale
        certify_floor(distance / box(m*n).sqrt(), row["rms_floor"])
    return count_above.cache_info().currsize


def main(path):
    if not __debug__:
        raise RuntimeError("Verification requires assertions. Remove -O.")
    record = json.loads(path.read_text())
    w = record["window"]
    q, d, h, p = (w[name] for name in ("Q", "d", "h", "p"))
    assert (q, d, h, p) == (18480, 9239, 3840, 258721)
    assert sum(gcd(j, q) == 1 for j in range(q)) == h
    assert Fraction(w["lower_y"]) == Fraction(p, 3) and w["upper_y"] == 3*p
    assert w["progression_candidates_through_upper"] == (3*p-1)//q == 42
    assert positive_prime_powers(q, d, 3*p) == w["positive_terms_through_upper"] == [[p, p, 2]]
    L = log_integer(3)
    A = 4 * log_integer(p) / box(p).sqrt()
    factor = box(Fraction(13, 2))
    uniform = A * L / (2 * box(3).sqrt() * (2 + 2*cosh_small(L / 13))
                       * factor * factor.sqrt())
    assert record["uniform_all_k_ge_one"]["power_of_k_plus_one"] == "-3/2"
    certify_floor(uniform, record["uniform_all_k_ge_one"]["coefficient_strict_floor"])
    tridiagonal_checks(record["filtered_hankel"], L, A)
    checks = raw_checks(record["projected_raw_hankel"], p, h, L, A)
    prefix = record["prefix_at_log_three_p"]
    factor = (2 * L / log_integer(3*p)).sqrt()
    certify_floor(factor, prefix["fraction_of_window_floor"])
    one = next(row["rms_floor"] for row in record["projected_raw_hankel"]["frequency_budgets"]
               if row["k"] == 1)
    certify_floor(factor * box(Fraction(one)), prefix["one_wave_strict_floor"])
    published_all_k = record["uniform_all_k_ge_one"]["coefficient_strict_floor"]
    certify_floor(factor * box(Fraction(published_all_k)), prefix["uniform_coefficient_strict_floor"])
    asymptotic = record["asymptotic_on_fixed_window"]
    lower = A * L / (8 * box(3).sqrt() * 6 * box(6).sqrt())
    upper = A * L / (2 * box(6).sqrt() * pi_interval() * pi_interval())
    certify_floor(lower, asymptotic["liminf_k_to_three_halves_times_error_lower"])
    certify_floor(-upper, str(-Fraction(asymptotic["limsup_k_to_three_halves_times_error_upper"])))
    print("Prime-power census and analytic uniform coefficient verified.")
    print(f"All {len(BUDGETS)} filtered Hankel rows verified by rational intervals.")
    print(f"All 576 projected moments and {checks} exact Gram inertia counts verified.")
    print("Every tabulated strict RMS floor passed independent 12-place downward-rounding checks.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("finite_window.json"))
