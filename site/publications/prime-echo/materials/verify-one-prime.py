"""Independently enclose the relaxed optimum and a single-prime improvement, using only rational arithmetic."""
import argparse,json,math
from fractions import Fraction as F
from pathlib import Path

def log_atanh(x,n=70):
    z=(x-1)/(x+1);z2=z*z;term=z;s=F(0)
    for k in range(n):
        s+=term/(2*k+1);term*=z2
    return 2*s,2*s+2*term/((2*n+1)*(1-z2))
LOG2=log_atanh(F(2))
def log(x):
    x=F(x);k=0
    while x>=2:x/=2;k+=1
    assert 1<=x<2
    a,b=log_atanh(x);return a+k*LOG2[0],b+k*LOG2[1]
def prime(n):return n>=2 and all(n%d for d in range(2,math.isqrt(n)+1))
def outward(i,n=36):
    scale=10**n
    def digits(a,upper):
        z=(-((-a.numerator*scale)//a.denominator) if upper else (a.numerator*scale)//a.denominator)
        return f'{z//scale}.{z%scale:0{n}d}'
    return [digits(i[0],False),digits(i[1],True)]
def verify():
    h=3840;d=9239;p=258721;root=17500;y=root**2;C=log(d)
    assert prime(p) and prime(d) and p%18480==1 and pow(p,(d-1)//2,d)==d-1
    LY=log(y);a=F(root-1,root+1)
    empty=(a*(C[0]-2*LY[1]/h),a*(C[1]-2*LY[0]/h))
    multiplier=F(4*(y-p),p*(root+1)**2);lp=log(p)
    retained=(empty[0]+multiplier*lp[0],empty[1]+multiplier*lp[1])
    def sign(x):
        lo,hi=log(x);k=(x-1/x)/2
        if hi+k<h*C[0]/4:return -1
        if lo+k>h*C[1]/4:return 1
        raise ArithmeticError('Increase logarithmic precision to resolve this midpoint.')
    # x=e^t, with unique stationary solution log(x)+(x-1/x)/2=h log(d)/4.
    left,right=F(17500),F(17525)
    assert sign(left)==-1 and sign(right)==1
    for _ in range(66):
        mid=(left+right)/2
        if sign(mid)<0:left=mid
        else:right=mid
    maximum=lambda x:F(2,h)*(x+1/x-2)
    opt=(maximum(left),maximum(right))
    assert empty[0]>F('9.11996955') and opt[1]<F('9.119969555') and retained[0]>F('9.12016206')>opt[1]
    # A second independent interval for max uses a weaker dyadic precision than the root bracket.
    assert F('9.11996')<opt[0]<opt[1]<F('9.12')
    return dict(schema='WSH-one-verified-prime-1',Q=18480,D=d,h=h,p=p,Y=y,trial_divisor_maxima=[math.isqrt(d),math.isqrt(p)],residue=p%18480,euler_criterion_residue=pow(p,(d-1)//2,d),empty_at_cutoff=outward(empty),relaxed_optimum=outward(opt),one_prime_at_same_cutoff=outward(retained),excess_above_relaxed_optimum=outward((retained[0]-opt[1],retained[1]-opt[0])),arithmetic='Fraction, positive atanh series with geometric upper tail; monotone bisection in exp(t).')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check',type=Path);args=parser.parse_args()
    result=verify()
    if args.check:
        assert json.loads(args.check.read_text())==result
        print('PASS. Both prime tests, the character weight, the relaxed optimum and the strict one-prime improvement agree.')
    else:print(json.dumps(result,indent=2))
