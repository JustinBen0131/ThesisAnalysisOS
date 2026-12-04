"""Exactly optimize the number of genuine prime-power entries used by the two-endpoint witness."""
import argparse,json,math
from fractions import Fraction as F
from pathlib import Path
from optimize import A as SLOPE,C,enclose_log
from rational_base import outward,prime

def prime_power(n):
    for d in range(2,math.isqrt(n)+1):
        if n%d==0:
            k=0
            while n%d==0:
                n//=d
                k+=1
            return (d,k) if n==1 else None
    return n,1

def beginning(length):
    entries=[];k=0
    while len(entries)<length:
        k+=1
        n=1+k*18480
        fac=prime_power(n)
        if fac:
            p,e=fac
            chi=pow(n,4619,9239)
            if chi!=1:
                assert e==1 and p==n and chi==9238
                entries.append(n)
    assert prime(9239)
    return entries,k

def optimized(entries):
    sums_a=[F(0),F(0)];sums_b=[F(0),F(0)]
    for p in entries:
        logs=enclose_log(p)
        for i in (0,1):
            sums_a[i]+=2*logs[i]/p
            sums_b[i]+=2*logs[i]
    def sign(r):
        lr=enclose_log(r)
        geom=(r-1/r)/2
        low=C[0]-SLOPE*(lr[1]+geom)+2*(sums_a[0]*r+sums_b[0])/(r+1)
        high=C[1]-SLOPE*(lr[0]+geom)+2*(sums_a[1]*r+sums_b[1])/(r+1)
        if low>0:return 1
        if high<0:return -1
        raise ArithmeticError("Root sign unresolved.")
    def at(lo,hi):
        # Each positive kick grows monotonically past its entrance. This avoids large interval cancellation.
        wlo=sum(4*enclose_log(p)[0]*(lo*lo-p)/(p*(lo+1)**2) for p in entries)
        whi=sum(4*enclose_log(p)[1]*(hi*hi-p)/(p*(hi+1)**2) for p in entries)
        lc=C[0]-SLOPE*enclose_log(hi)[1]
        hc=C[1]-SLOPE*enclose_log(lo)[0]
        assert lc>0
        return lc*(lo-1)/(lo+1)+wlo,hc*(hi-1)/(hi+1)+whi
    left,right=F(10000),F(100000)
    assert not entries or left*left>max(entries)
    # On r<10000 the unforced part is increasing, as are all activated kicks.
    lr=enclose_log(left)
    assert C[0]-SLOPE*(lr[1]+(left-1/left)/2)>0
    assert sign(left)>0>sign(right)
    for _ in range(76):
        mid=(left+right)/2
        if sign(mid)>0:left=mid
        else:right=mid
    floor=left.numerator//left.denominator
    assert floor==right.numerator//right.denominator
    around={i:at(F(i),F(i)) for i in (floor,floor+1)}
    winner=max(around,key=lambda k:around[k][0])
    assert around[winner][0]>around[2*floor+1-winner][1]
    return {'k':len(entries),'best_integer_sqrt':winner,'certified_at_integer':outward(around[winner],24),
            'optimal_sqrt':outward((left,right),16),'global_best_two_endpoint':outward(at(left,right),24)}

def run():
    terms,k=beginning(16)
    rows=[optimized(terms[:n]) for n in range(17)]
    minimum={}
    for threshold in ['9.12','9.1202','9.1204','9.1206','9.1208','9.121']:
        winners=[x for x in rows if F(x['global_best_two_endpoint'][0])>F(threshold)]
        if winners:
            i=winners[0]['k']
            assert i==0 or F(rows[i-1]['global_best_two_endpoint'][1])<F(threshold)
            minimum[threshold]=i
        else:
            assert F(rows[-1]['global_best_two_endpoint'][1])<F(threshold)
            minimum[threshold]='more than 16'
    return {'first_full_weight_entries':terms,'progression_candidates_exhausted':k,'curves':rows,'minimum_number_for_strict_threshold_in_this_witness_family':minimum}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',type=Path);args=p.parse_args()
    data=run()
    if args.check:
        assert json.loads(args.check.read_text())==data
        print('PASS: full initial census, all 17 optimal cutoffs and certified minimum evidence counts.')
    else:print(json.dumps(data,indent=2))
