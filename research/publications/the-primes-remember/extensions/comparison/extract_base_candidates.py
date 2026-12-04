"""Copy a short prefix of each original base search as proposals. This never establishes zeros."""
import hashlib,json,sys
from pathlib import Path
import numpy as np
path=Path(sys.argv[1])
grid=np.load(path)
data=grid['gam'];sign=grid['sgn']
rows=[];start=0
for q,label,length in [(1,1,202),(4,3,289),(8,5,333),(8,3,333)]:
    assert np.all(sign[start:start+length]==1)
    proposals=[]
    for x in data[start:start+min(100,length)]:
        mid=int(round(x*10**9))
        proposals.append([f'{(mid-16)//10**9}.{(mid-16)%10**9:09d}',f'{(mid+16)//10**9}.{(mid+16)%10**9:09d}'])
    rows.append(dict(q=q,label=label,brackets=proposals))
    start+=length
print(json.dumps(dict(source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),characters=rows),indent=2))
