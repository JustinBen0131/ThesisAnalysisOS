"""The silence principle: certificates and tests (2 Dec 2026).   python silence_principle.py

Claim under test.  For the count behind the proof (Q = 18480, d = 9239, h = 3840) and 0 <= u <= log 258721,
    P(u) - P(0) cosh(u/2) = (log d - 2u/h) sinh(u/2),
so   sup|P| >= (log d - 2 log(Y)/h) (sqrt(Y) - 1)/(sqrt(Y) + 1)   for every 1 <= Y <= 258721,
with no knowledge of the constant c_d or of any zero.

Part 1  the silence, by integer arithmetic
Part 2  outward-rounded enclosures (mpmath interval arithmetic) of the bound, of its monotonicity on the silence,
        and of a centring-free bound for the peak-to-peak range
Part 3  tests against computed zeros, none of which uses a centring constant:
        (A) modulus 8, d = 7 (field Q(zeta_8), no real place): the identity on the silence [1, 17)
        (B) the same with the prime kicks added, beyond the silence
        (C) K = Q, L = Q(sqrt(-7)) (one real place ramifies): the modified elementary term
Parts 1 and 2 are certificates.  Part 3 is numerical evidence in double precision, not a proof.
"""
import json
import math
import os

import numpy as np
from mpmath import iv
from scipy.special import sici

HERE = os.path.dirname(os.path.abspath(__file__))
Q, DD, H, Y1 = 18480, 9239, 3840, 258721
out = {}

# ------------------------------------------------------------------ Part 1: the silence


def factor(n):
    f, p = {}, 2
    while p * p <= n:
        while n % p == 0:
            f[p] = f.get(p, 0) + 1
            n //= p
        p += 1
    if n > 1:
        f[n] = f.get(n, 0) + 1
    return f


def chi(n, d=DD):
    r = pow(n % d, (d - 1) // 2, d)
    return 0 if r == 0 else (1 if r == 1 else -1)


first = None
for k in range(1, 20):
    n = 1 + k * Q
    f = factor(n)
    if len(f) == 1 and chi(n) != 1:          # a prime power with lambda(n) != 0
        first = n
        break
assert first == Y1 and factor(Y1) == {Y1: 1} and chi(Y1) == -1
out["first_contributor"] = first

# ------------------------------------------------------------------ Part 2: enclosures
iv.dps = 30
L = iv.log(DD)


def lo(x):
    return float(x.a)


def tanh_iv(x):
    e = iv.exp(2 * x)
    return (e - 1) / (e + 1)


def bound(Y, h=H, logd=L):
    r = iv.sqrt(Y)
    return (logd - 2 * iv.log(Y) / h) * (r - 1) / (r + 1)


out["bound_at_250000_lower"] = lo(bound(250000))
out["bound_at_258721_lower"] = lo(bound(Y1))
U1 = iv.log(Y1)
# f(u) = (L - 2u/h) tanh(u/4) increases on [0, U1]:  f'(u) >= -(2/h) + (L - 2 U1/h) / (4 cosh^2(U1/4)) > 0
ch = (iv.exp(U1 / 4) + iv.exp(-U1 / 4)) / 2
out["derivative_lower_bound_on_silence"] = lo(-iv.mpf(2) / H + (L - 2 * U1 / H) / (4 * ch * ch))
assert out["derivative_lower_bound_on_silence"] > 0
# universal constants
out["tanh_quarter_log2_lower"] = lo(tanh_iv(iv.log(2) / 4))               # = 3 - 2 sqrt 2
out["family_factor_tanh_quarter_log_Qplus1_lower"] = lo(tanh_iv(iv.log(Q + 1) / 4))
out["family_shift_2log_Qplus1_over_h_upper"] = float((2 * iv.log(Q + 1) / H).b)


def S(u, h=H, logd=L):
    return (logd - 2 * u / h) * (iv.exp(u / 2) - iv.exp(-u / 2)) / 2


def cosh_iv(x):
    return (iv.exp(x) + iv.exp(-x)) / 2


def p2p(a):                                 # range >= S(a) - S(U1) (cosh(a/2)-1)/(cosh(U1/2)-1), any 0<a<U1
    a = iv.mpf(a)
    return S(a) - S(U1) * (cosh_iv(a / 2) - 1) / (cosh_iv(U1 / 2) - 1)


grid = [x / 100 for x in range(100, 1200)]
best = max(grid, key=lambda a: lo(p2p(str(a))))
out["peak_to_peak_centring_free"] = {"witness_u": best, "witness_y": round(math.exp(best), 1),
                                     "lower": lo(p2p(str(best)))}
# with the enclosed constant: sup >= 0.23666826876 and inf <= -9.12374535530 (second assistant, direct method)
out["peak_to_peak_with_constant_lower"] = 0.23666826876 + 9.12374535530
# kick of the first prime, and the optimum for a long silence
out["first_kick_lambda_over_sqrt_n"] = 2 * math.log(Y1) / math.sqrt(Y1)
Lam = H * math.log(DD)
out["optimal_Y_if_silence_were_longer"] = (Lam / 2) ** 2
# model only: Hoeffding bound for the log-density of {P <= -9}, if the ordinates were linearly independent
V_upper = 4.0 / H * 19.84                    # sum b^2 <= max|b| * sum|b| with simple zeros
out["model_LI_log10_density_below_minus_9"] = -(81.0 / (4 * V_upper)) / math.log(10)

# ------------------------------------------------------------------ Part 3: tests against computed zeros
z = np.load(os.path.join(HERE, "echo_toy_zeros.npz"))
gam = z["gam"]
cuts = [0] + [i + 1 for i in range(len(gam) - 1) if gam[i + 1] < gam[i]] + [len(gam)]
runs = [gam[cuts[i]:cuts[i + 1]] for i in range(len(cuts) - 1)]
assert len(runs) == 8 and abs(runs[0][0] - 14.134725) < 1e-4      # first run: the zeros of zeta
T = 400.0
c7 = [0, 1, 1, -1, 1, -1, -1]


def zsum(base, twist, u, h):
    """sum over zeros, base minus twisted, with the smooth tail beyond T (conductor ratio 7 in every pair)"""
    val = np.zeros_like(u)
    for g, s in [(g, 1.0) for g in base] + [(g, -1.0) for g in twist]:
        val += (2 * s / (h * (0.25 + g ** 2))) @ np.cos(np.outer(g, u))
    return val - math.log(7) / math.pi * (np.cos(T * u) / T - u * (math.pi / 2 - sici(T * u)[0]))


def kicks(u, terms):
    return np.array([sum(2 * w / math.sqrt(n) * math.sinh((x - math.log(n)) / 2) for n, w in terms
                         if n <= math.exp(x) * (1 + 1e-12)) for x in u])


def prime_power(n):
    f = factor(n)
    return next(iter(f)) if len(f) == 1 else None


# (A), (B): modulus 8, d = 7, h = 4
terms8 = [(n, math.log(prime_power(n)) * (1 - c7[n % 7])) for n in range(9, 3000, 8)
          if prime_power(n) and c7[n % 7] != 1]
assert terms8[0][0] == 17
u = np.linspace(0, math.log(2000), 400)
P = zsum(runs[:4], runs[4:], u, 4)
lhs = P - P[0] * np.cosh(u / 2)
free = (math.log(7) - 2 * u / 4) * np.sinh(u / 2)
sil = u <= math.log(17)
out["test_A_modulus8_silence_max_abs_dev"] = float(np.abs(lhs - free)[sil].max())
full = free + kicks(u, terms8)
out["test_B_modulus8_with_kicks_max_dev_over_cosh"] = float((np.abs(lhs - full) / np.cosh(u / 2)).max())
out["test_B_without_kicks_dev_at_end_over_cosh"] = float(abs(lhs[-1] - free[-1]) / math.cosh(u[-1] / 2))

# (C): K = Q, chi = chi_{-7} (a = 1), h = 1
termsQ = [(n, math.log(prime_power(n)) * (1 - c7[n % 7])) for n in range(2, 400)
          if prime_power(n) and c7[n % 7] != 1]
assert termsQ[0][0] == 3
u = np.linspace(0, math.log(300), 400)
P = zsum(runs[:1], runs[4:5], u, 1)
lhs = P - P[0] * np.cosh(u / 2)
y = np.exp(u)
elem = ((math.log(7) + 2 * math.log(2)) * np.cosh(u / 2) - u * np.exp(u / 2)
        - np.exp(-u / 2) * (math.log(7) + (y + 1) * np.log1p(1 / y)))
out["test_C_field_Q_a1_max_dev_over_cosh"] = float((np.abs(lhs - elem - kicks(u, termsQ)) / np.cosh(u / 2)).max())
wrong = (math.log(7) - 2 * u) * np.sinh(u / 2)      # the a = 0 form, which must fail here
out["test_C_a0_form_dev_over_cosh_must_be_large"] = float((np.abs(lhs - wrong - kicks(u, termsQ))
                                                           / np.cosh(u / 2)).max())
out["first_zero_of_L_chi_minus7"] = float(runs[4][0])
json.dump(out, open(os.path.join(HERE, "silence_principle.json"), "w"), indent=1)
print(json.dumps(out, indent=1))
