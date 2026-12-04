"""Three finite extensions and the real-place correction. Requires python-flint 0.9."""
import argparse
import itertools
import json
import math
from fractions import Fraction as F
from pathlib import Path

from flint import acb, acb_series, arb, ctx, dirichlet_char
from rational_base import log, outward, prime

ctx.prec = 160


def order(p, q, real=False):
    for k in range(1, q+1):
        if pow(p,k,q)==1 or (real and pow(p,k,q)==q-1):
            return k
    raise ValueError((p,q))


def integral_log_derivative(s, q, label):
    series = acb_series([s,1],2)
    value = series.zeta() if q==1 else series.dirichlet_l(dirichlet_char(q,label))
    assert 0 not in value[0]
    return value[1]/value[0]


def logarithmic_sum(s, factors):
    return sum(c*integral_log_derivative(s,q,l) for q,l,c in factors)


def functional_checks(factors, disc, pairs):
    delta = arb(disc).log()
    checks=[]
    for re,im in [('0.37','1.17'),('-0.31','2.09'),('0.5','4.3')]:
        s=acb(arb(re),arb(im))
        residual=logarithmic_sum(s,factors)+logarithmic_sum(1-s,factors)+delta
        arch=pairs*arb.pi()/s.sin_pi()
        corrected=residual+arch
        assert 0 in corrected and abs(corrected)<arb('1e-41')
        if pairs:
            assert abs(residual)>arb('1e-6')
        checks.append({'s':[re,im],'corrected_abs_upper':'1e-41',
                       'uncorrected_abs':abs(residual).str(18)})
    return checks


def gauss7():
    # Compositum of Q(i), discriminant -4, and the cubic real subfield of Q(zeta_7).
    # The latter has defining polynomial X^3+X^2-2X-1 and discriminant 49.
    # Coprime discriminants give the full compositum and discriminant product.
    assert 1**2*(-2)**2-4*(-2)**3-4*1**3*(-1)-27*(-1)**2+18*1*(-2)*(-1)==49
    assert math.gcd(49,4)==1 and (4**3*49**2)//4**3==7**4
    assert order(2,7,real=True)==3  # (1+i) has residue field F_2
    r=F(5,3)
    def coeff(n,w):
        return 2*w*(r*r-n)/(n*(r+1)**2)
    # Structural part gives (4 log7 - 4 log(25/9))/4 = log(63/25).
    assert (r-1)/(r+1)==F(1,4) and coeff(2,3)==F(21,64)
    first, second=log(F(63,25)),log(2)
    result=(first[0]+F(21,64)*second[0],first[1]+F(21,64)*second[1])
    assert F('1.15169782014456399334')<result[0]<result[1]<F('1.15169782014456399335')
    return outward(result,36)


def local_controls():
    # K=Q(zeta_3), L=Q(zeta_9). The ramified prime lies over 3.
    # Independent routes: cycle lengths over rational primes; aggregate norms via the base field.
    cubic_terms=0
    for p in range(2,160):
        if not prime(p):
            continue
        for k in range(1,9):
            if p==3:
                base_weight=2
            else:
                f0=order(p,3); f1=order(p,9)
                base_weight=(6 if k%f0==0 else 0)-(6 if k%f1==0 else 0)
            direct=2 if p==3 else 6*int(pow(p,k,9) in (4,7))
            assert base_weight==direct and direct>=0
            cubic_terms+=1
    # At a ramified place sum e_i f_i=n, and a prime with a nontrivial unramified
    # residue part still has all its active residue degrees counted exactly once.
    profiles=0
    for n in range(2,8):
        choices=[(e,f) for e in range(1,n+1) for f in range(1,n+1) if e*f<=n]
        def extend(left,lo,profile):
            nonlocal profiles
            if left==0:
                for k in range(1,13):
                    b=n-sum(f for e,f in profile if k%f==0)
                    assert b==sum(e*f-(f if k%f==0 else 0) for e,f in profile)
                    assert 0<=b<=n
                profiles+=1
                return
            for i in range(lo,len(choices)):
                e,f=choices[i]
                if e*f<=left:
                    extend(left-e*f,i,profile+[(e,f)])
        extend(n,0,[])
    return {'cyclotomic_local_coefficients':cubic_terms,'ramification_profiles':profiles}


def arch_samples():
    result={}
    for y in (2,3,5,17):
        x=arb(y).log()/2
        X=x.cosh()
        bonus=2*X/(1+X)*(x*x.tanh()-X.log())
        direct=(2*x)*((x/2).tanh())-2*X/(1+X)*X.log()
        assert 0 in bonus-direct and bonus>0 and bonus<2*arb(2).log()
        result[str(y)]=bonus.str(24)
    return result


def run():
    q5=[(1,1,-3)]+[(5,label,1) for label in (2,3,4)]
    q9=[(1,1,-2),(3,2,-2)]+[(9,l,1) for l in (2,4,5,7)]
    for q,l,c in q5+q9:
        assert q==1 or dirichlet_char(q,l).is_primitive()
    # At y=2 no omitted term below the cutoff is needed for the quartic.
    x=arb(2).log()/2
    coarse=(3*arb(5).log()-6*arb(2).log())*(x/2).tanh()
    bonus=4*x.cosh()/(1+x.cosh())*(x*x.tanh()-x.cosh().log())
    assert coarse+bonus>arb('0.173') and bonus>0
    return {'schema':'relative-discriminant-independent-check-1','precision_bits':ctx.prec,
            'gaussian_integer_cubic_Y25_over_9':gauss7(),'cyclotomic9_over_3':
            functional_checks(q9,3**6,0),'cyclotomic5_over_Q':
            functional_checks(q5,5**3,2),'per_complex_pair_bonus':arch_samples(),
            'quartic_Y2':{'universal':coarse.str(28),'archimedean_gain':bonus.str(28),
                          'all_signature_bound':(coarse+bonus).str(28)},'local':local_controls()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',type=Path);args=parser.parse_args()
    record=run()
    if args.check:
        assert record==json.loads(args.check.read_text())
        print("PASS: cubic exact witness, quartic and cubic functional equations, archimedean corrections and local weights.")
    else:
        print(json.dumps(record,indent=2))
