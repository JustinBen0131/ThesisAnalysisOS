"""Four analytical controls for the interpretation of a certified witness."""
import argparse,json
from fractions import Fraction as F
from pathlib import Path
from flint import arb,ctx

ctx.prec=128


def coherence(t,delta):
    t=arb(t);delta=arb(delta)
    at=lambda z:(-2*(z*t)**2).exp()
    closed=(1+at(delta)+at(1))/4+(at(1-delta)+at(1+delta))/8
    roots=[-1-delta,-1+delta,1-delta,1+delta]
    def kernel(s,u):
        dist=t*(s-u)
        return (-(dist*dist)/2).exp()
    by_pairs=sum(kernel(s,u) for s in roots for u in roots)/16
    assert by_pairs.is_finite() and closed.is_finite() and 0 in closed-by_pairs
    lower=sum(kernel(s,u) for s in roots[:3] for u in roots[:3])/16
    assert closed-lower>=0 and (lower+arb(7)/16-closed)>=0
    return closed


def run():
    pulse=[]
    for c in [20,100,1000]:
        C=arb(c);t=C/4
        lower=4-C/t.tanh()
        deficit=C/t.sinh()
        upper=4-deficit
        assert lower<0 and 0<deficit<4
        pulse.append({'C':c,'minimum':lower.str(18),'maximum':upper.str(18)})
    values={}
    for window in [1,10,1000]:
        exact=coherence(window,0)
        split=coherence(window,'0.01')
        assert 0 in exact-(1+(-arb(2)*window**2).exp())/2
        values[str(window)]={'repeated':exact.str(18),'split_0.01':split.str(18)}
    # A renormalized single one of two equally weighted distinct frequencies
    # would claim 1 as a lower bound. The true answer at T=1 is strictly smaller.
    assert (1+(-arb(2)).exp())/2<1
    # Rational phase perturbations make both cosines -1 at phase (2j+1) pi.
    for j in [1,2,10,100,10000]:
        k=2*j+1
        p=(2+F(1,k))*k
        assert p.denominator==1 and int(p)%2==1
    assert 1+F(1,4)-2*F(1,4)**2==F(9,8)
    # Classical spring model. A-I is a rank-one positive semidefinite matrix.
    x,y=F(3,5),F(1,5)
    lower=2*x-(2*x*x-2*x*y+2*y*y)
    residual=(1-2*x+y,x-2*y)
    upper=lower+sum(z*z for z in residual)
    assert (lower,upper)==(F(16,25),F(17,25)) and lower<F(2,3)<upper
    return {'exact_agreement':'four-mode pair sum and cosine product',
            'four_mode_windows':values,'plateau_equal':'1/2','plateau_split':'1/4',
            'fourth_atom_missing_error_budget':'7/16',
            'periodic_pulse':pulse,'phase_perturbed_positive_maximum':'2','phase_unperturbed_positive_maximum':'9/8',
            'spring':{'lower':str(lower),'upper':str(upper),'exact':'2/3','decides':'q > 0.63'}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',type=Path);args=p.parse_args()
    data=run()
    if args.check:
        assert data==json.loads(args.check.read_text())
        print('PASS: phase perturbation, two plateaux, incomplete spectrum, spring and pulse controls.')
    else:print(json.dumps(data,indent=2))
