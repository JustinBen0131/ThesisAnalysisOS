"""Reproduce the prospectively specified paired-history comparison and alternate-support control."""

import argparse
import hashlib
import json
import random
import sys
import tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path

from challenge_span import dot, model_file, reference, validate


def nonzero(rng, width):
    while True:
        row = [rng.randint(-2, 2) for _ in range(width)]
        if any(row):
            return row


def observe(api, folder, seed):
    rng = random.Random(seed)
    width = rng.randint(2, 4)
    truth = [rng.randint(-3, 3) for _ in range(width)]
    target = nonzero(rng, width)
    checks = {}
    for index in range(rng.randint(3, 6)):
        kind = rng.randrange(4)
        if kind == 3:
            row = target[:]
        elif kind == 2 and checks:
            row = rng.choice(list(checks.values()))[0][:]
        else:
            row = nonzero(rng, width)
        checks[f"r{index}"] = (row, rng.randint(1, 4))
    retired = sorted(rng.sample(sorted(checks), rng.randint(1, len(checks) - 1)))
    path = model_file(folder, target, checks)
    model = api.load_model(path)
    records = [api.bind(model, k, str(dot(row, truth))) for k, (row, _) in checks.items()]
    initial = api.assess(model, records)
    for name in retired:
        (folder / (name + ".basis")).write_text("New calibration epoch for this channel.\n")
    model = api.load_model(path)
    after = api.assess(model, records, initial)
    score = []
    for reading, keep in [(initial, list(checks)), (after, [k for k in checks if k not in retired])]:
        y = [dot(checks[k][0],truth) for k in keep]
        cases = {k: v for k,v in checks.items() if k not in keep}
        expected, best = reference([checks[k][0] for k in keep], y, target, cases)
        plan = reading.get("follow_up", {})
        chosen = [] if reading["status"] == "identified" else plan.get("checks")
        cost = 0 if reading["status"] == "identified" else plan.get("cost")
        matches = (reading["status"] == expected and chosen == (list(best[2]) if best else None)
                   and (None if cost is None else Fraction(cost)) == (best[0] if best else None)
                   and validate(reading, checks, target, [r for r in records if r["check"] in keep]))
        if reading["status"] == "identified":
            matches &= Fraction(reading["value"]) == dot(target, truth)
        if chosen:
            more = [api.bind(model, k, str(dot(checks[k][0], truth))) for k in chosen]
            recovered = api.assess(model, records + more)
            matches &= recovered["status"] == "identified" and Fraction(recovered["value"]) == dot(target,truth)
        score.append({"status":expected,"min_cost":None if best is None else int(best[0]),
                      "batch":None if best is None else list(best[2]),"matched":matches})
    return {"seed":seed,"target":target,"scoring_truth":truth,"checks":checks,"retired":retired,
            "initial":initial,"after":after,"oracle":score,"rerun_all_cost":sum(checks[k][1] for k in retired)}


def alternate_support(api, folder):
    checks = {"channel":([1,1],1),"ref1":([0,1],1),"ref2":([0,1],1)}
    path = model_file(folder,[1,0],checks)
    model = api.load_model(path)
    records = [api.bind(model,k,str(dot(v[0],[1,0]))) for k,v in checks.items()]
    before = api.assess(model,records)
    used = next(r["check"] for r in before["active"] if r["id"] in before["weights"] and r["check"].startswith("ref"))
    for name in [used]:
        (folder/(name+".basis")).write_text("Calibration withdrawn.\n")
    other = api.assess(api.load_model(path),records,before)
    for name in {"ref1","ref2"}-{used}:
        (folder/(name+".basis")).write_text("Calibration withdrawn.\n")
    both = api.assess(api.load_model(path),records,before)
    ok = (before["value"] == other["value"] == "1" and other["prior_point_witness"] != "applies"
          and both["status"] == "underdetermined")
    return {"original_witness_reference":used,"before":before,"one_withdrawn":other,"both_withdrawn":both,"pass":ok}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("example",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str(args.example.resolve()))
    import check_span as api
    histories = []
    for seed in range(22001,22065):
        with tempfile.TemporaryDirectory() as tmp:
            histories.append(observe(api, Path(tmp), seed))
    with tempfile.TemporaryDirectory() as tmp:
        special = alternate_support(api, Path(tmp))
    counts = Counter()
    for h in histories:
        a,b=h["oracle"]
        counts["all_current_unsupported"] += a["status"] != "identified"
        counts["identified_after_withdrawal"] += b["status"] == "identified"
        counts["all_stale_reruns_unnecessary"] += b["min_cost"] == 0
        counts["no_resolving_batch_even_with_all_rows"] += b["min_cost"] is None
        counts["identified_before_withdrawal"] += a["status"] == "identified"
        counts["identifiable_only_after_reacquisition"] += b["min_cost"] is not None and b["min_cost"] > 0
        counts["old_witness_gone_but_target_survives"] += (b["status"] == "identified" and h["after"]["prior_point_witness"] != "applies")
        if b["min_cost"] is not None:
            counts["comparable_histories"] += 1
            counts["rerun_all_cost_on_comparable"] += h["rerun_all_cost"]
            counts["minimum_cost_on_comparable"] += b["min_cost"]
            counts["rerun_all_has_avoidable_acquisition_on_comparable"] += b["min_cost"] < h["rerun_all_cost"]
        counts["matched_states"] += sum(row["matched"] for row in [a,b])
    result = {"protocol":"PREDICTIONS_HISTORIES.md","cases":histories,"summary":counts,"alternate_support":special,
              "checker_sha256":hashlib.sha256(Path(api.__file__).read_bytes()).hexdigest(),
              "pass":counts["matched_states"] == 128 and special["pass"]}
    print(json.dumps(result,indent=2))
    return int(not result["pass"])


if __name__ == "__main__":
    sys.exit(main())
