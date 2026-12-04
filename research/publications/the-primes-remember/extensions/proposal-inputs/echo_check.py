"""The exact formula behind the count, and the echo statements.

python echo_check.py toy  <out.json>                      Q = 8, d = 7 analogue: zeros of its 8 L-functions against primes
python echo_check.py real <prime_count_1e13.npz> <out.json>  the paper's count Q = 18480, d = 9239

Claim under test.  With h = phi(Q), A(s) = sum_{n = 1 mod Q} lambda(n) n^-s, m = N - N_d the net multiplicity:
  (F)  A(s) + A(1 - s) = -log d                                     (the count's own functional equation)
  (E)  sqrt(y) R_d(y) = sum_rho m(rho) y^(rho - 1/2) / (h rho (1 - rho)) + (log d + c_d - log(y)/h) / sqrt(y),  y >= 1
so the zero sum AP(u) = G(u) - e^(-u/2) (log d + c_d - u/h), and AP(0) = -(log d + 2 c_d).
The toy case checks (F) with mpmath and (E) with zeros found here.  The real case evaluates what (E) implies.
"""
import json
import math
import sys

import numpy as np
from scipy.special import loggamma

B2K = [1 / 6, -1 / 30, 1 / 42, -1 / 30, 5 / 66, -691 / 2730, 7 / 6, -3617 / 510]


def hurwitz(s, a, K=8):
    """zeta(s, a) for a complex array s by Euler-Maclaurin; N is taken well above |s| / (2 pi)."""
    N = int(np.max(np.abs(s)) / 2) + 40
    n = np.arange(N)[:, None] + a
    S = np.sum(np.exp(-s[None, :] * np.log(n)), axis=0)
    x = N + a
    lx = math.log(x)
    S = S + np.exp((1 - s) * lx) / (s - 1) + 0.5 * np.exp(-s * lx)
    term = s * np.exp((-s - 1) * lx)
    fact = 2.0
    for k in range(1, K + 1):
        S = S + B2K[k - 1] / fact * term
        term = term * (s + 2 * k - 1) * (s + 2 * k) / x ** 2
        fact *= (2 * k + 1) * (2 * k + 2)
    return S


def lfun(s, chi):
    q = len(chi)
    out = np.zeros(s.shape, dtype=complex)
    for a in range(1, q + 1):
        if chi[a % q]:
            out += chi[a % q] * hurwitz(s, a / q)
    return out * np.exp(-s * math.log(q))


def hardy(t, chi):
    """Real-valued on the critical line for a real primitive character (root number +1)."""
    q = len(chi)
    par = 0 if (q == 1 or chi[q - 1] == 1) else 1
    s = 0.5 + 1j * t
    th = np.imag(loggamma((s + par) / 2)) + 0.5 * t * math.log(q / math.pi)
    return np.real(np.exp(1j * th) * lfun(s, chi))


def zeros_upto(chi, T, step=0.004):
    t = np.arange(step / 2, T, step)
    z = np.concatenate([hardy(t[i:i + 4000], chi) for i in range(0, t.size, 4000)])
    i = np.nonzero(np.sign(z[:-1]) * np.sign(z[1:]) < 0)[0]
    lo, hi, flo = t[i].copy(), t[i + 1].copy(), z[i].copy()
    for _ in range(46):
        mid = 0.5 * (lo + hi)
        fm = hardy(mid, chi)
        left = np.sign(fm) == np.sign(flo)
        lo = np.where(left, mid, lo)
        flo = np.where(left, fm, flo)
        hi = np.where(left, hi, mid)
    return 0.5 * (lo + hi)


def toy(out):
    import mpmath as mp
    Q, d, h = 8, 7, 4
    c4 = [0, 1, 0, -1]
    c8 = [0, 1, 0, -1, 0, -1, 0, 1]
    c8m = [0, 1, 0, 1, 0, -1, 0, -1]
    c7 = [0, 1, 1, -1, 1, -1, -1]
    tw = lambda c: [c[n % len(c)] * c7[n % 7] for n in range(len(c) * 7)]
    base = [[1], c4, c8, c8m]
    twist = [c7, tw(c4), tw(c8), tw(c8m)]

    # (F) with mpmath, independent of the Euler-Maclaurin code
    def logder(s, chi):
        if len(chi) == 1:
            return mp.zeta(s, derivative=1) / mp.zeta(s)
        return mp.dirichlet(s, chi, 1) / mp.dirichlet(s, chi)
    A = lambda s: sum(logder(s, c) for c in twist) / h - sum(logder(s, c) for c in base) / h
    fe = []
    for s in (mp.mpc(0.3, 2.7), mp.mpc(-0.8, 5.1), mp.mpc(0.5, 11.3)):
        fe.append(complex(A(s) + A(1 - s) + mp.log(d)))

    # the count from the primes
    Y = 40_000_000
    sv = np.ones(Y + 1, dtype=bool)
    sv[:2] = False
    for i in range(2, math.isqrt(Y) + 1):
        if sv[i]:
            sv[i * i::i] = False
    p = np.nonzero(sv)[0]
    p1 = p[(p % 8 == 1)]
    chi7 = np.array(c7)[p1 % 7]
    ns = [p1[chi7 == -1].astype(np.float64)]
    ws = [2 * np.log(ns[0])]
    k = 3                                    # odd powers of non-residue primes = 1 mod 8
    while 17.0 ** k <= Y:
        pp = p1[(chi7 == -1) & (p1.astype(np.float64) ** k <= Y)].astype(np.float64)
        ns.append(pp ** k)
        ws.append(2 * np.log(pp))
        k += 2
    k = 2                                    # even powers of 7
    while 7 ** k <= Y:
        ns.append(np.array([7.0 ** k]))
        ws.append(np.array([math.log(7)]))
        k += 2
    n = np.concatenate(ns)
    w = np.concatenate(ws)
    o = np.argsort(n)
    n, w = n[o], w[o]
    c0, c1 = np.cumsum(w), np.cumsum(w / n)

    def D(y):
        i = np.searchsorted(n, y, side="right")
        a0 = np.where(i > 0, c0[np.maximum(i - 1, 0)], 0.0)
        a1 = np.where(i > 0, c1[np.maximum(i - 1, 0)], 0.0)
        return a1 - a0 / y - np.log(y) / h

    ug = np.linspace(math.log(Y) - 3, math.log(Y), 200001)
    wt = np.exp(ug - ug[-1]) * np.sin(np.pi * (ug - ug[0]) / 3) ** 2
    c = float(np.sum(wt * D(np.exp(ug))) / np.sum(wt))

    T = 400.0
    zb = [zeros_upto(ch, T) for ch in base]
    zt = [zeros_upto(ch, T) for ch in twist]
    cond = lambda ch: len(ch)
    expect = lambda q: T / (2 * math.pi) * math.log(q * T / (2 * math.pi * math.e))
    counts = [[cond(ch), int(z.size), round(expect(cond(ch)), 1)] for ch, z in zip(base + twist, zb + zt)]
    gam = np.concatenate(zb + zt)
    sgn = np.concatenate([np.ones(sum(z.size for z in zb)), -np.ones(sum(z.size for z in zt))])
    coef = 2 * sgn / (h * (0.25 + gam ** 2))

    rows = []
    gg = np.linspace(T, 4000 * T, 4_000_001)
    for u in (0.0, 0.5, 1.0, 2.0, 2.8, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0):
        zsum = float(np.sum(coef * np.cos(gam * u)))
        tail = -math.log(d) / math.pi * float(np.trapz(np.cos(gg * u) / gg ** 2, gg))   # mean density of net zeros
        y = math.exp(u)
        prime = math.exp(u / 2) * (float(D(np.array([y]))[0]) - c) - math.exp(-u / 2) * (math.log(d) + c - u / h)
        rows.append({"u": u, "zeros": zsum, "tail_model": tail, "zeros_plus_tail": zsum + tail, "primes": prime,
                     "difference": zsum + tail - prime})
    res = {"Q": Q, "d": d, "h": h, "functional_equation_residuals": [abs(x) for x in fe], "c": c, "T": T,
           "zero_counts_conductor_found_expected": counts, "predicted_AP0": -(math.log(d) + 2 * c), "rows": rows,
           "max_abs_difference": max(abs(r["difference"]) for r in rows)}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps({k: res[k] for k in ("functional_equation_residuals", "c", "predicted_AP0", "max_abs_difference")}))
    for r in rows:
        print("u=%5.1f  zeros+tail %+.5f   primes %+.5f   diff %+.1e" % (r["u"], r["zeros_plus_tail"], r["primes"], r["difference"]))
    print(counts)


def real(npz, out):
    Q, d, h = 18480, 9239, 3840
    z = np.load(npz)
    u, Dy = z["u"], z["D"]
    Y = math.exp(u[-1])
    legendre = lambda a: pow(a % d, (d - 1) // 2, d)
    local_ok = all(legendre(p) == 1 for p in (2, 3, 5, 7, 11)) and legendre(d - 1) == d - 1
    first = float(np.exp(u[np.nonzero(np.abs(Dy + u / h) > 1e-15)[0][0]]))

    # sum over all zeros of all 7,680 functions of Re 1/(rho(1-rho)): the bound M on |AP|
    avg_logc = ((math.log(4) + 2 * math.log(8) + 4 * math.log(16)) / 8 + math.log(3) / 2 + 3 * math.log(5) / 4
                + 5 * math.log(7) / 6 + 9 * math.log(11) / 10)
    psi_half, psi_one = -1.9635100260214235, -0.5772156649015329
    # b0' = lim sum_{n = 1 mod Q, n <= x} Lambda(n)/n - log(x)/h, from the primes of the class below 1e11
    X = 10 ** 11
    R = math.isqrt(X) + 1
    sv = np.ones(R + 1, dtype=bool)
    sv[:2] = False
    for i in range(2, math.isqrt(R) + 1):
        if sv[i]:
            sv[i * i::i] = False
    sp = np.nonzero(sv)[0].astype(np.int64)
    sp = sp[(Q % sp) != 0]
    K = (X - 1) // Q
    fl = np.ones(K + 1, dtype=bool)
    fl[0] = False
    for p in sp.tolist():
        inv = pow(Q % p, -1, p)
        k0 = (-inv) % p
        fl[k0::p] = False
        if p % Q == 1:
            fl[(p - 1) // Q] = True
    pr = 1 + Q * np.nonzero(fl)[0].astype(np.float64)
    b0p = float(np.sum(np.log(pr) / pr)) - math.log(X) / h
    S_base = avg_logc - math.log(math.pi) + 0.5 * (psi_half + psi_one) + 2 * (-b0p + 1 / h)
    c_est = float(z["c"])
    M = 2 * S_base + math.log(d) + 2 * c_est
    r = lambda uu, c: np.exp(-uu / 2) * (math.log(d) + c - uu / h)
    D_top = float(Dy[-1])
    c_lo = D_top - (M + float(r(u[-1], c_est))) / math.sqrt(Y)
    c_hi = D_top + (M - float(r(u[-1], c_est))) / math.sqrt(Y)

    AP_lo = np.exp(u / 2) * (Dy - c_hi) - r(u, c_hi)       # lower bound for AP on the grid
    AP_est = np.exp(u / 2) * (Dy - c_est) - r(u, c_est)
    i = int(np.argmax(AP_lo))
    us = np.linspace(0, math.log(258721), 200001)           # the silent interval, in closed form
    sil = lambda c: -np.exp(us / 2) * (us / h + c) - np.exp(-us / 2) * (math.log(d) + c - us / h)
    j = int(np.argmax(sil(c_hi)))

    # Phi(1) = int_0^inf (D(e^u) - c_d) du, and the mean-square floor
    u0 = u[0]
    head = lambda c: -u0 ** 2 / (2 * h) - c * u0
    body = lambda c: float(np.trapz(Dy - c, u))
    tail = 2 * (M + 0.01) * math.exp(-u[-1] / 2)
    phi_est = head(c_est) + body(c_est)
    phi_hi = head(c_lo) + body(c_lo) + tail
    ms_floor_est = 2 / h * (math.log(d) + c_est - 1 / h - phi_est)
    ms_floor_lo = 2 / h * (math.log(d) + c_lo - 1 / h - phi_hi)
    res = {"Q": Q, "d": d, "h": h, "chi_d_is_1_on_primes_dividing_Q_and_odd": bool(local_ok),
           "first_contributing_cutoff": first, "primes_of_class_below_1e11": int(pr.size), "b0_prime": b0p,
           "avg_log_conductor_base": avg_logc, "S_base_over_h": S_base, "M_bound_on_AP": M,
           "D_at_1e13": D_top, "c_d_estimate": c_est, "c_d_interval": [c_lo, c_hi], "c_d_halfwidth": (c_hi - c_lo) / 2,
           "liminf_bound_estimate": -(math.log(d) + 2 * c_est), "liminf_bound_safe": -(math.log(d) + 2 * c_lo),
           "limsup_bound_safe": float(AP_lo[i]), "limsup_bound_at_y": float(np.exp(u[i])),
           "limsup_bound_estimate": float(AP_est[int(np.argmax(AP_est[u < math.log(1e8)]))]),
           "G_at_that_y": float(np.exp(u[i] / 2) * (Dy[i] - c_est)), "remainder_at_that_y": float(r(u[i], c_est)),
           "silent_peak_AP_safe": float(sil(c_hi)[j]), "silent_peak_y": float(np.exp(us[j])),
           "silent_peak_G": float(np.max(-np.exp(us / 2) * (us / h + c_est))),
           "Phi1_estimate": phi_est, "a1_estimate": phi_est + c_est,
           "mean_square_floor": [ms_floor_lo, ms_floor_est], "rms_floor": [math.sqrt(ms_floor_lo), math.sqrt(ms_floor_est)],
           "K_two_zero": 2.69533e-6}
    res["liminf_over_K"] = -res["liminf_bound_safe"] / res["K_two_zero"]
    res["limsup_over_K"] = res["limsup_bound_safe"] / res["K_two_zero"]
    json.dump(res, open(out, "w"), indent=1)
    for k, v in res.items():
        print("%-42s %s" % (k, v))


if __name__ == "__main__":
    if sys.argv[1] == "toy":
        toy(sys.argv[2])
    else:
        real(sys.argv[2], sys.argv[3])
