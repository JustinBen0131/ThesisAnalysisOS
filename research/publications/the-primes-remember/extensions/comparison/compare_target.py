"""Same local measurement in the Q=8, d=7 arithmetic control, using two certified representations."""
import argparse
import json
from pathlib import Path
from flint import acb_series, arb, ctx, dirichlet_char

ctx.prec = 128
HERE = Path(__file__).resolve().parent


def base_masses(q, label):
    if q==1:
        return 2+arb.const_euler()-(4*arb.pi()).log()
    ch=dirichlet_char(q,label)
    assert ch.is_real() and ch.is_primitive()
    t=acb_series([1,1],2).dirichlet_l(ch)
    return (arb(q)/arb.pi()).log()+((arb(1)+ch.parity())/2).digamma()+2*(t[1]/t[0]).real


def positive_brackets(q, label, pairs):
    ch=dirichlet_char(q,label)
    previous=arb(0)
    found=[]
    for left,right in pairs:
        lo,hi=arb(left),arb(right)
        assert 0<lo<hi and previous<lo
        zl,zr=ch.hardy_z(lo),ch.hardy_z(hi)
        assert 0 in zl.imag and 0 in zr.imag and zl.real*zr.real<0
        previous=hi
        found.append(lo.union(hi))
    return found


def round_out(z, places, upper):
    scale=10**places
    bound=z.upper() if upper else z.lower()
    k=(bound*scale).ceil() if upper else (bound*scale).floor()
    num=int(k.unique_fmpz())
    return f'{num//scale}.{num%scale:0{places}d}'


def spectral_moments(rows):
    # Divide by the known h=4 only after combining both signed families.
    u=arb(16).log()
    X=arb(17)/8
    S=arb(15)/8
    range_lo,range_hi=arb(3)/5,arb(5)/3
    lower,upper=0,0
    details=[]
    for family,q,label,ws,brackets in rows:
        mass=arb(ws)
        retained=arb(0)
        measured=arb(0)
        for b in brackets:
            w=2/(arb(1)/4+b*b) # conjugate pair; both weights and endpoint test even
            retained+=w
            normalized=(X-(b*u).cos())/S
            measured+=w*normalized
        tail=mass-retained
        assert tail>0
        lo,hi=measured+range_lo*tail,measured+range_hi*tail
        if family=='base':
            lower-=hi
            upper-=lo
        else:
            lower+=lo
            upper+=hi
        details.append({'family':family,'conductor':q,'label':label,'positive_roots':len(brackets),
                        'omitted_raw_mass':tail.str(15)})
    lower=lower/4+u/2
    upper=upper/4+u/2
    return (lower,upper),details


def local_identity():
    # At integer norms 1..16 only prime powers 9=3^2 and 1 lie in 1 mod 8.
    # Lambda(1)=0; the character at 9 is (2/7)=+1.
    assert [n for n in range(2,17) if n%8==1]==[9] and pow(9,3,7)==1
    return arb(7).log()


def run(twists):
    base=json.loads((HERE/'base-candidates.json').read_text())
    rows=[]
    for row in base['characters']:
        q,label=row['q'],row['label']
        rows.append(('base',q,label,base_masses(q,label),positive_brackets(q,label,row['brackets'])))
    for item in json.loads(twists.read_text())['characters']:
        q,l=item['conductor'],item['conrey']
        # These were certified by the named Gaussian checker (including two endpoints).
        # Identical exact frequencies across characters keep their additive weight.
        # The portable replay rechecks the input and those intervals.
        lo,hi=item['W_chi']
        mass=arb(lo).union(arb(hi))
        brackets=[arb(z['positive'][0]).union(arb(z['positive'][1])) for z in item['occurrences']]
        rows.append(('twist',q,l,mass,brackets))
    assert len(rows)==8 and sorted(q for family,q,l,ws,rts in rows if family=='twist')==[7,28,56,56]
    structural=local_identity()
    table=[]
    maximal=min(len(rts) for family,q,l,w,rts in rows)
    first_pass=None
    milestones={0,4,12,maximal}
    for count in range(maximal+1):
        limited=[(family,q,l,w,rts[:count]) for family,q,l,w,rts in rows]
        bounds,details=spectral_moments(limited);lo,hi=bounds
        assert lo<structural<hi
        passed=bool(lo>arb('1.9'))
        if passed and first_pass is None:
            first_pass=count
            if count>0 and table[-1]['positive_roots_per_character']!=count-1:
                table.append(previous)
            milestones.add(count)
        current={'positive_roots_per_character':count,'verified_signed_occurrences':16*count,
                      'lower':round_out(lo,10,False),'upper':round_out(hi,10,True),
                      'certifies_above_1_9':passed}
        if count in milestones:
            table.append(current)
        previous=current
    return {'schema':'same-arithmetic-measurement-1','Q':8,'D':7,'Y':16,'target':'q_U > 1.9',
            'source_identity_bound':[round_out(structural,16,False),round_out(structural,16,True)],
            'source_identity_sha_scope':'local smoothed endpoint functional, normalized by sinh(U/2)',
            'spectral_rows':table,'first_success_in_tested_balanced_prefixes':first_pass,'largest_sample_tail_by_character':details,
            'assumptions':'The local method uses the exact formula and the silent interval. The spectral enclosure uses individual primitive critical-line zeros, positive total masses, disjoint within-character sign changes, and rigorous bounds for every omitted pair.',
            'scope':'Same arithmetic observable. Known spectrum proposals and analytic identities supplied to both methods. This measures enclosure and input coverage, not time to independent discovery or an OS advantage.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('twists',type=Path)
    parser.add_argument('--check',type=Path)
    args=parser.parse_args()
    data=run(args.twists)
    if args.check:
        assert json.loads(args.check.read_text())==data
        print('PASS: complete-normalization spectral certificate and exact identity for the same arithmetic observable.')
    else:
        print(json.dumps(data,indent=2))
