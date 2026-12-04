"""Recheck the same arithmetic target using two representations. Supply both proposal locations in advance."""
import argparse,hashlib,json,statistics,sys,time
from pathlib import Path
from flint import arb
from compare_target import base_masses,positive_brackets,spectral_moments,round_out,local_identity

def spectral(payload):
    rows=[]
    data=json.loads(payload)
    for ch in data['characters']:
        q,l=ch['q'],ch['label']
        W=base_masses(q,l)
        roots=positive_brackets(q,l,ch['brackets'])
        rows.append((ch['family'],q,l,W,roots))
    (lo,hi),_ = spectral_moments(rows)
    return round_out(lo,10,False),round_out(hi,10,True)

def local(payload):
    assert json.loads(payload)=={'Q':8,'D':7,'Y':16}
    v=local_identity()
    return round_out(v,16,False),round_out(v,16,True)

def main(folder,trials):
    records={}
    for name,fn in [('source',local),('spectral',spectral)]:
        payload=(folder/(name+'-inputs.json')).read_bytes()
        times=[]
        vals=set()
        for _ in range(trials):
            start=time.perf_counter_ns();vals.add(fn(payload));times.append(time.perf_counter_ns()-start)
        assert len(vals)==1
        lo,hi=vals.pop();assert float(lo)>1.9
        records[name]=dict(input_bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest(),
                           lower=lo,upper=hi,wall_times_ns=times,median_wall_s=statistics.median(times)/1e9)
    print(json.dumps({'trials':trials,'clock':'perf_counter_ns, single process, staged proposals; excludes interpreter and previous proposal search','target':'same arithmetic endpoint functional q(U)>1.9','records':records},indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--trials',type=int,default=7);args=p.parse_args()
    main(Path(__file__).resolve().parent,args.trials)
