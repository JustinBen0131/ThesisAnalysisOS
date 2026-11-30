"""Independent determinant-based reference and synthetic interventions for examples/check_span.

python3 -B challenge_span.py /path/to/examples/check_span > results.json
"""

import argparse
import hashlib
import itertools
import json
import random
import sys
import tempfile
from fractions import Fraction as F
from pathlib import Path


def det(square):
    if not square:
        return 1
    return sum((-1)**j * a * det([row[:j]+row[j+1:] for row in square[1:]])
               for j,a in enumerate(square[0]) if a)


def rank(rows):
    if not rows:
        return 0
    for k in range(min(len(rows),len(rows[0])),0,-1):
        for inds in itertools.combinations(range(len(rows[0])),k):
            for subset in itertools.combinations(rows,k):
                if det([[r[j] for j in inds] for r in subset]):
                    return k
    return 0


def reference(rows, y, target, choices):
    if rank([r+[b] for r,b in zip(rows,y)]) > rank(rows):
        return "inconsistent",None
    if rank(rows+[target]) == rank(rows):
        return "identified", (0,0,())
    winners=[]
    for size in range(1,len(choices)+1):
        for group in itertools.combinations(sorted(choices),size):
            combined=rows+[choices[k][0] for k in group]
            if rank(combined+[target])==rank(combined):
                winners.append((sum(choices[k][1] for k in group),size,group))
    return "underdetermined", min(winners) if winners else None


def dot(a,b):
    return sum(F(x)*F(y) for x,y in zip(a,b))


def model_file(folder, target, checks):
    model={"format":"linear-checks-v1","question":"Determine the declared contrast, in instrument units.",
           "parameters":[f"x{j} (instrument units)" for j in range(len(target))],"target":target,
           "basis_files":["epoch.txt"],"checks":[]}
    (folder/"epoch.txt").write_text("Synthetic stable acquisition epoch; deterministic exact response.\n")
    for k,(row,cost) in checks.items():
        (folder/(k+".basis")).write_text("Synthetic calibrated linear response v1\n")
        model["checks"].append({"id":k,"row":row,"cost":cost,"basis_files":[k+".basis"]})
    dest=folder/"model.json"
    dest.write_text(json.dumps(model))
    return dest


def validate(readout, checks, target, records):
    current={r["id"]:(checks[r["check"]][0],F(r["value"])) for r in readout["active"]}
    filed={(v["check"],F(v["value"])) for v in records}
    if {(v["check"],F(v["value"])) for v in readout["active"]} != filed:
        return False
    if readout["status"]=="underdetermined":
        points=[[F(v) for v in p] for p in readout["worlds"]]
        return (len(points)==2 and all(dot(row,p)==y for row,y in current.values() for p in points)
                and dot(target,points[0])!=dot(target,points[1]))
    weights=readout["weights"] if readout["status"]=="identified" else readout["contradiction"]
    if not set(weights)<=set(current):
        return False
    row=[sum(F(w)*current[k][0][j] for k,w in weights.items()) for j in range(len(target))]
    value=sum(F(w)*current[k][1] for k,w in weights.items())
    if readout["status"]=="identified":
        point=readout["feasible_world"]
        return (row==target and value==F(readout["value"]) and len(point)==len(target)
                and all(dot(r,point)==y for r,y in current.values()))
    return row==[0]*len(target) and value!=0


def experiment(api, key, target, checks, acquired, hidden):
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        path=model_file(folder,target,checks)
        m=api.load_model(path)
        obs=[api.bind(m,k,str(dot(checks[k][0],hidden))) for k in acquired]
        first=api.assess(m,obs)
        rows=[checks[k][0] for k in acquired]
        values=[F(r["value"]) for r in obs]
        expected,best=reference(rows,values,target,{k:v for k,v in checks.items() if k not in acquired})
        desired=None if best is None else list(best[2])
        selected=first.get("follow_up",{}).get("checks",[] if expected=="identified" else None)
        cost=first.get("follow_up",{}).get("cost", "0" if expected=="identified" else None)
        correct=(first["status"]==expected and desired==selected and
                 (F(cost) if cost is not None else None)==(best[0] if best else None) and
                 validate(first,checks,target,obs))
        # Reveal only the chosen readings; the hidden state never enters the checker.
        acquired_again=obs+[api.bind(m,k,str(dot(checks[k][0],hidden))) for k in (selected or [])]
        result=api.assess(m,acquired_again)
        correct=correct and validate(result,checks,target,acquired_again)
        if selected is not None:
            correct=correct and result["status"]=="identified" and F(result["value"])==dot(target,hidden)
        if expected=="identified":
            correct=correct and F(first["value"])==dot(target,hidden)
        return {"case":key,"target":target,"checks":checks,"initial":acquired,"hidden_for_scoring":hidden,
                "oracle":expected,"optimal":desired,"optimal_cost":None if best is None else str(best[0]),
                "expected_value":str(dot(target,hidden)),"initial_readout":first,"final_readout":result,"correct":correct}


def family(api):
    rows=[]
    for seed in range(4101,4149):
        rng=random.Random(seed)
        n=rng.randint(2,4)
        target=[rng.randint(-2,2) for _ in range(n)]
        checks={}
        count=rng.randint(1,5)
        for i in range(count):
            row=checks["r0"][0][:] if i and rng.random()<.25 else [rng.randint(-2,2) for _ in range(n)]
            checks["r"+str(i)]=(row,rng.randint(1,6))
        observed=rng.sample(sorted(checks),rng.randint(0,count))
        world=[rng.randint(-4,4) for _ in range(n)]
        rows.append(experiment(api,seed,target,checks,observed,world))
    return rows


def chain_family(api):
    all_rows=[]
    for n in range(2,6):
        # Coordinates are signal, b1,...,bn. The signed differences telescope.
        target=[1]+[0]*n
        checks={"direct":(target,2*n+7)}
        first=[0]*(n+1); first[1]=1
        checks["edge0"]=(first,1)
        for i in range(1,n):
            row=[0]*(n+1); row[i]=-1;row[i+1]=1
            checks["edge"+str(i)]=(row,1)
        row=target[:];row[-1]=-1
        checks["edge"+str(n)]=(row,1)
        hidden=[7]+[(-1)**i*(i+1) for i in range(n)]
        # Every proper subset is checked directly by the independent planner.
        trial=experiment(api,"chain-"+str(n),target,checks,[],hidden)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); path=model_file(folder,target,checks); model=api.load_model(path)
            edges=[k for k in checks if k!="direct"]
            obs=[api.bind(model,k,str(dot(checks[k][0],hidden))) for k in edges]
            proof=api.assess(model,obs)
            (folder/"direct.basis").write_text("Irrelevant calibration changed.\n")
            kept=api.assess(api.load_model(path),obs,proof)
            (folder/"edge0.basis").write_text("New epoch for this bridge reading.\n")
            remaining=api.assess(api.load_model(path),obs,proof)
            spec=json.loads(path.read_text()); spec["target"]=list(checks["edge1"][0]);spec["question"]="Endpoint difference of edge1"
            path.write_text(json.dumps(spec))
            narrower=api.assess(api.load_model(path),obs,proof)
            trial["maintenance"]={"unrelated":kept,"expired_bridge":remaining,"changed_target":narrower}
            trial["correct"] &= (kept["prior_point_witness"]=="applies" and remaining["status"]=="underdetermined"
                                  and remaining["follow_up"]["checks"]==["edge0"]
                                  and remaining["prior_point_witness"]!="applies" and narrower["status"]=="identified"
                                  and F(narrower["value"])==dot(spec["target"],hidden))
        all_rows.append(trial)
    return all_rows


def calibration(api, path):
    m=api.load_model(path/"model.json"); have=json.loads((path/"channels.json").read_text())
    ref="offset_reference"; readings=api.assess(m,have)
    worlds=[]
    for signal,offset in [(1,0),(0,1)]:
        filed=have+[api.bind(m,ref,offset)]
        out=api.assess(m,filed)
        worlds.append({"signal":signal,"offset":offset,"channels":[signal+offset]*2,
                       "reference":offset,"value":out["value"],"identified":out["status"]})
    complete=json.loads((path/"with_reference.json").read_text())
    proof=api.assess(m,complete)
    contradiction=api.assess(m,complete+[api.bind(m,"channel_B",2)],proof)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name in ["model.json","reference.txt","calibration.txt"]:
            (root/name).write_bytes((path/name).read_bytes())
        (root/"reference.txt").write_text("Recalibrated response is signal plus offset.\n")
        raw=json.loads((root/"model.json").read_text())
        raw["checks"][-1]["row"]=[1,1]
        (root/"model.json").write_text(json.dumps(raw))
        after=api.load_model(root/"model.json")
        stale=api.assess(after,complete,proof)
        new=api.assess(after,complete+[api.bind(after,ref,1)],proof)
        raw["question"]="What is signal plus offset?";raw["target"]=[1,1]
        (root/"model.json").write_text(json.dumps(raw)); m2=api.load_model(root/"model.json")
        retarget=api.assess(m2,complete,proof)
        raw["checks"].append({"id":"unused","row":[1,-1],"cost":7,"basis_files":[]})
        raw["question"]=m["question"];raw["target"]=[1,0];raw["checks"][2]["row"]=[0,1]
        (root/"reference.txt").write_bytes((path/"reference.txt").read_bytes())
        (root/"model.json").write_text(json.dumps(raw))
        unrelated=api.assess(api.load_model(root/"model.json"),complete,proof)
    # Compare the same incidence pattern with coefficients (1,1),(1,1) vs (1,1),(1,-1).
    graph=[experiment(api,"equal-support-"+str(k),[1,0],{"A":([1,1],1),"B":([1,k],1)},["A","B"],[1,0]) for k in [1,-1]]
    # Unmodeled hidden bias: data look exactly like signal 1/offset 0, true signal is 0.
    adverse={"actual_signal":0,"extra_unmodeled_channel_bias":1,"declared_model_value":proof["value"]}
    ok=(readings["status"]=="underdetermined" and readings["follow_up"]["checks"]==[ref]
        and all(F(w["value"])==w["signal"] for w in worlds) and contradiction["status"]=="inconsistent"
        and validate(contradiction,m["checks"],m["target"],complete+[api.bind(m,"channel_B",2)]) and contradiction["prior_point_witness"]!="applies"
        and stale["expired"]==[ref] and stale["status"]==new["status"]=="underdetermined"
        and "checks" not in new["follow_up"] and retarget["status"]=="identified"
        and retarget["prior_point_witness"]!="applies" and unrelated["prior_point_witness"]=="applies"
        and all(g["correct"] for g in graph) and graph[0]["oracle"]!=graph[1]["oracle"]
        and F(adverse["declared_model_value"])!=adverse["actual_signal"])
    return {"worlds":worlds,"model_before":{k:list(map(str,v[0])) for k,v in m["checks"].items()},
            "model_revised":{k:list(map(str,v[0])) for k,v in after["checks"].items()},
            "before":readings,"resolved":proof,"contradictory":contradiction,
            "reference_revised":stale,"after_remeasure":new,"different_question":retarget,
            "unrelated_edit":unrelated,"same_incidence":graph,"out_of_model":adverse,"correct":ok}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example",type=Path)
    args=parser.parse_args(); folder=args.example.resolve()
    sys.path.insert(0,str(folder))
    import check_span as api
    seeds=family(api); chains=chain_family(api); demo=calibration(api,folder)
    ok=all(r["correct"] for r in seeds+chains) and demo["correct"]
    print(json.dumps({"checker_sha256":hashlib.sha256((folder/"check_span.py").read_bytes()).hexdigest(),
                      "experiment_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      "seeds":seeds,"chains":chains,"calibration":demo,"pass":ok},indent=2))
    sys.exit(0 if ok else 1)
