"""Determine an exact linear contrast from version-bound readings. Uses the Python standard library."""

import argparse
import hashlib
import itertools
import json
import os
import sys
from fractions import Fraction
from pathlib import Path


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError("Use integers or quoted rational numbers for exact arithmetic")
    return Fraction(value)


def vector(values, size):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError("A coefficient vector must match the ordered parameters")
    return [number(value) for value in values]


def names(values, description):
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(description + " must be a list of nonempty names")
    if len(set(values)) != len(values):
        raise ValueError("Duplicate names in " + description)
    return values


def dot(u, v):
    return sum((x*y for x, y in zip(u, v)), Fraction(0))


def solve(rows, rhs, width):
    """Return a rational particular solution and a null-space basis, or None for inconsistency."""
    matrix = [list(map(Fraction, row)) + [Fraction(value)] for row, value in zip(rows, rhs)]
    pivots = []
    for j in range(width):
        n = len(pivots)
        k = next((i for i in range(n, len(matrix)) if matrix[i][j]), None)
        if k is None:
            continue
        matrix[n], matrix[k] = matrix[k], matrix[n]
        pivot = matrix[n][j]
        matrix[n] = [v / pivot for v in matrix[n]]
        for i, row in enumerate(matrix):
            if i != n and row[j]:
                matrix[i] = [a - row[j]*b for a, b in zip(row, matrix[n])]
        pivots.append(j)
    if any(row[-1] for row in matrix[len(pivots):]):
        return None
    point = [Fraction(0)] * width
    for i, j in enumerate(pivots):
        point[j] = matrix[i][-1]
    null = []
    for free in sorted(set(range(width)) - set(pivots)):
        direction = [Fraction(0)] * width
        direction[free] = Fraction(1)
        for i, j in enumerate(pivots):
            direction[j] = -matrix[i][free]
        null.append(direction)
    return point, null


def coefficients(rows, target):
    transpose = [[row[j] for row in rows] for j in range(len(target))]
    solution = solve(transpose, target, len(rows))
    return None if solution is None else solution[0]


def load_model(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw["format"] != "linear-checks-v1":
        raise ValueError("Unsupported model format")
    params = names(raw["parameters"], "parameters")
    if not 1 <= len(params) <= 12:
        raise ValueError("Use 1 to 12 parameters")
    target = vector(raw["target"], len(params))
    question = raw["question"]
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Name the scientific question")
    root = path.resolve().parent
    cache = {}

    def bindings(files):
        result = {}
        for name in names(files, "basis_files"):
            child = (root / name).resolve()
            if Path(name).is_absolute() or root not in child.parents:
                raise ValueError("Basis files must be inside the model directory")
            if child not in cache:
                cache[child] = hashlib.sha256(child.read_bytes()).hexdigest()
            result[name] = cache[child]
        return result

    common = bindings(raw["basis_files"])
    if not common:
        raise ValueError("Name the model and data basis in at least one file")
    checks = {}
    for item in raw["checks"]:
        name = item["id"]
        if not isinstance(name, str) or not name.strip() or name in checks:
            raise ValueError("Every check needs a distinct name")
        row = vector(item["row"], len(params))
        cost = number(item["cost"])
        if cost <= 0:
            raise ValueError("Acquisition cost must be positive")
        basis = digest(["reading-v1", params, common, name, list(map(str,row)), bindings(item["basis_files"])])
        checks[name] = (row, cost, basis)
    if len(checks) > 12:
        raise ValueError("The exhaustive planner supports at most 12 checks")
    query = digest(["query-v1", params, question, list(map(str,target))])
    return {"parameters":params, "target":target, "question":question, "query":query, "checks":checks}


def bind(model, name, raw_value):
    if name not in model["checks"]:
        raise ValueError("No such check: " + str(name))
    return {"check":name, "basis":model["checks"][name][2], "value":str(number(raw_value))}


def plan(rows, target, choices):
    best = None
    examined = 0
    for size in range(1, len(choices)+1):
        for group in itertools.combinations(sorted(choices), size):
            cost = sum(choices[k][1] for k in group)
            rank = (cost, len(group), group)
            if best is not None and rank >= best:
                continue
            examined += 1
            if coefficients(rows + [choices[k][0] for k in group], target) is not None:
                best = rank
    if best is None:
        return {"status":"no resolving batch", "tested_designs":examined}
    return {"status":"resolving batch", "checks":list(best[2]), "cost":str(best[0]), "tested_designs":examined}


def assess(model, records, prior=None):
    if not isinstance(records, list):
        raise ValueError("Readings must be a JSON array")
    target, checks = model["target"], model["checks"]
    active, expired = {}, []
    for record in records:
        name, value, basis = record["check"], number(record["value"]), record["basis"]
        if not isinstance(name,str) or not isinstance(basis,str):
            raise ValueError("Each reading needs a check name and a basis digest")
        if name not in checks or basis != checks[name][2]:
            expired.append(name)
            continue
        key = digest([name, basis, str(value)])
        active[key] = (name, checks[name][0], value)
    keys = sorted(active)
    rows = [active[key][1] for key in keys]
    values = [active[key][2] for key in keys]
    out = {"format":"check-span-assessment-v1", "question":model["question"], "query":model["query"],
           "active":[{"id":key,"check":active[key][0],"value":str(active[key][2])} for key in keys],
           "expired":sorted(set(expired))}
    feasible = solve(rows, values, len(target))
    if feasible is None:
        transpose = [[r[j] for r in rows] for j in range(len(target))]
        witness = solve(transpose+[values], [0]*len(target)+[1], len(rows))[0]
        out.update(status="inconsistent", contradiction={k:str(q) for k,q in zip(keys,witness) if q},
                   next="Reconcile the readings or revise the measurement model.")
    else:
        weights = coefficients(rows, target)
        if weights is not None:
            out.update(status="identified", value=str(dot(weights,values)),
                       feasible_world=list(map(str, feasible[0])),
                       weights={k:str(w) for k,w in zip(keys,weights) if w},
                       next="Use the contrast under the declared model and review policy.")
        else:
            point, null = feasible
            direction = next(v for v in null if dot(v,target))
            other = [a+b for a,b in zip(point,direction)]
            have = {v[0] for v in active.values()}
            batch = plan(rows,target,{k:v for k,v in checks.items() if k not in have})
            out.update(status="underdetermined", worlds=[list(map(str,w)) for w in (point,other)],
                       target_values=[str(dot(w,target)) for w in (point,other)], follow_up=batch,
                       next="Acquire the listed batch." if "checks" in batch else "Seek a new kind of observation.")
    if prior is not None:
        # A previously computed point is reusable only if its own named witness still proves it.
        valid = False
        if (prior.get("format") == out["format"] and prior.get("status") == "identified"
                and prior.get("query") == out["query"] and feasible is not None):
            old = prior.get("weights")
            if isinstance(old, dict) and set(old) <= set(active):
                w = [number(old.get(k,0)) for k in keys]
                valid = (all(dot(w,[r[j] for r in rows]) == t for j,t in enumerate(target))
                         and dot(w,values) == number(prior["value"]))
        out["prior_point_witness"] = "applies" if valid else "does not establish this answer"
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("bind", help="File a reading against the current model and data basis")
    capture.add_argument("model", type=Path)
    capture.add_argument("check")
    capture.add_argument("value")
    evaluate = commands.add_parser("assess", help="Evaluate the named contrast and find a resolving batch")
    evaluate.add_argument("model", type=Path)
    evaluate.add_argument("records", type=Path)
    evaluate.add_argument("--prior", type=Path, help="Recheck a previous point certificate")
    evaluate.add_argument("--require-identified", action="store_true", help="Use as a TAOS gate")
    args = parser.parse_args()
    if (args.command == "assess" and args.require_identified
            and "files" not in os.environ.get("TAOS_ISOLATED", "").split()):
        print("Refused as a gate: this run was not isolated, so it could read a basis file the project does "
              "not watch. Use taos_gate.py in a gate that says \"isolated\": true.", file=sys.stderr)
        return 3
    try:
        model = load_model(args.model)
        if args.command == "bind":
            out = bind(model, args.check, args.value)
        else:
            prior = json.loads(args.prior.read_text()) if args.prior else None
            out = assess(model,json.loads(args.records.read_text()),prior)
        print(json.dumps(out,indent=2,sort_keys=True))
        return int(args.command == "assess" and args.require_identified and out["status"] != "identified")
    except (ValueError, TypeError, KeyError, AttributeError, ZeroDivisionError, OSError) as exc:
        print(json.dumps({"status":"invalid input","reason":str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
