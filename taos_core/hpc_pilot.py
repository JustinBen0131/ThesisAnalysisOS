"""Choose the least expensive pilot that can tell competing explanations apart, before spending a batch.

A batch can finish cleanly while every result answers the old question. This module reads a small case file:
the explanations still standing, the observations each one predicts, the pilots on offer and a budget. It names the
cheapest admissible pilot that separates the explanations, seals the predictions before anything runs, and reads the
observations into a receipt a second person can replay. The browser on the HPC page runs the same rules on the same
case file and writes the same receipt. Values are whole numbers and text so both produce identical bytes.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .util import TaosError

CASE = "taos.hpc.pilot.v1"
PLAN = "taos.hpc.pilot.plan.v1"
RECEIPT = "taos.hpc.pilot.receipt.v1"
ENGINE = "taos.hpc.pilot.engine.v1"
PREDICTIONS = ("same", "zero", "positive", "any")
KINDS = ("control", "witness", "observation")
BASIS = ("recipe", "settings", "check")
LIMIT = 1024 * 1024
MAX_ROWS = 64
MAX_COUNT = 2**53 - 1
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
WORDS = {"same": "the earlier value", "zero": "zero", "positive": "more than zero", "any": "no prediction"}
# An earlier result, in the words the rest of the project uses, and what to do when it no longer holds.
REUSE = {"reuse": ("holds", ""), "rerun": ("stale", "run again after the fix"),
         "check": ("unknown", "hold until the question is settled")}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _name(value):
    return isinstance(value, str) and NAME.match(value) is not None


def _count(value):
    return type(value) is int and 0 <= value <= MAX_COUNT


def _rows(case, key, minimum=0):
    rows = case.get(key, [])
    if not isinstance(rows, list) or not minimum <= len(rows) <= MAX_ROWS:
        raise TaosError(f"{key} must list between {minimum} and {MAX_ROWS} entries.")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not _name(row.get("id")) or not _text(row.get("label")):
            raise TaosError(f"Each entry in {key} needs a label and a short id of letters, digits, dots and hyphens.")
        if row["id"] in seen:
            raise TaosError(f"Two entries in {key} share the id {row['id']!r}.")
        seen.add(row["id"])
    return rows


def _readings(values, probes, where):
    if not isinstance(values, dict):
        raise TaosError(f"{where} must map probe ids to whole-number observations.")
    for key, value in values.items():
        if key not in probes:
            raise TaosError(f"{where} names an unknown probe: {key!r}.")
        if not _count(value):
            raise TaosError(f"{where} needs a whole number of at least zero for {key!r}. An unknown stays absent.")
    return values


def _paired(text):
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def portable(value, path="case"):
    """None, or why Python and a browser would read or fingerprint this value differently. They read 8.0 and 8
    as one value and write them as two, and they disagree about half of a character pair, so every number is
    a whole number from 0 to 2**53 - 1 and every piece of text is whole characters. Names are ordered by
    Unicode code point on both sides."""
    if isinstance(value, dict):
        if not all(isinstance(key, str) and _paired(key) for key in value):
            return f"{TEXT} Check the names inside {path}."
        rows = [(f"{path}.{key}", item) for key, item in value.items()]
    elif isinstance(value, list):
        rows = [(f"{path}[{index}]", item) for index, item in enumerate(value)]
    elif isinstance(value, str):
        return None if _paired(value) else f"{TEXT} Check {path}."
    else:
        return None if value is None or isinstance(value, bool) or _count(value) else f"{NUMBERS} Check {path}."
    return next((found for found in (portable(item, where) for where, item in rows) if found), None)


NUMBERS = "Write every number as a whole number from 0 up, without a decimal point, exponent or sign."
TEXT = "Text must be whole characters, and one piece holds half of a character pair. Save the file as UTF-8 again."


def check_case(case):
    """Refuse a case the rules cannot read exactly. Return it indexed by id."""
    if not isinstance(case, dict) or case.get("format") != CASE:
        raise TaosError(f"Expected a {CASE} case.")
    if portable(case):
        raise TaosError(portable(case))
    for key in ("id", "revision", "title", "question", "units"):
        if not _text(case.get(key)):
            raise TaosError(f"The case needs a {key}.")
    if not _name(case["id"]):
        raise TaosError("The case id must be short: letters, digits, dots and hyphens.")
    if not _count(case.get("budget")):
        raise TaosError("The case needs a whole-number budget in its declared units.")
    change = case.get("change")
    if not isinstance(change, dict) or not _text(change.get("summary")) or not isinstance(change.get("basis"), dict) \
            or any(not _text(change["basis"].get(key)) for key in BASIS):
        raise TaosError("Describe the change and name the recipe, settings and check under test.")
    hypotheses = _rows(case, "hypotheses", 2)
    if any(not _text(row.get("action")) for row in hypotheses):
        raise TaosError("Each explanation needs the action that follows if it is the one left standing.")
    names = [row["id"] for row in hypotheses]
    regions = _rows(change, "regions", 1)
    probes = {}
    for row in _rows(case, "probes", 1):
        predict = row.get("predict")
        if row.get("kind") not in KINDS or not isinstance(predict, dict) or sorted(predict) != sorted(names) \
                or any(value not in PREDICTIONS for value in predict.values()):
            raise TaosError(f"Probe {row['id']!r} needs a kind and one prediction for each explanation.")
        if "same" in predict.values() and not _count(row.get("reference")):
            raise TaosError(f"Probe {row['id']!r} predicts the earlier value. Record that value as its reference.")
        if row["kind"] == "control" and set(predict.values()) != {"same"}:
            raise TaosError(f"Control {row['id']!r} must be a quantity every explanation expects to stay at its "
                            "earlier value. A quantity the explanations disagree about is a witness or an observation.")
        if "region" in row and (not isinstance(row["region"], str)
                                or row["region"] not in {region["id"] for region in regions}):
            raise TaosError(f"Probe {row['id']!r} needs its region to be the id of one changed region, as text.")
        if "basis" in row and (not isinstance(row["basis"], dict) or any(
                key not in BASIS or not _text(value) for key, value in row["basis"].items())):
            raise TaosError(f"Probe {row['id']!r} has an unreadable recipe, settings or check.")
        probes[row["id"]] = row
    pilots = {}
    for row in _rows(case, "pilots", 1):
        members = row.get("probes")
        if not isinstance(members, list) or not members or any(not isinstance(member, str) for member in members) \
                or len(set(members)) != len(members) or any(member not in probes for member in members) \
                or not _count(row.get("cost")):
            raise TaosError(f"Pilot {row['id']!r} needs distinct known probes, each named by its id as text, "
                            "and a whole-number cost.")
        pilots[row["id"]] = row
    for row in _rows(case, "prior_results"):
        holds = row.get("holds_under")
        if not isinstance(holds, list) or any(not isinstance(name, str) or name not in names for name in holds):
            raise TaosError(f"Earlier result {row['id']!r} must list the explanations under which it still holds.")
    _readings(case.get("observed", {}), probes, "observed")
    worlds = case.get("worlds", {})
    if not isinstance(worlds, dict) or len(worlds) > MAX_ROWS:
        raise TaosError("worlds must map a name to its label and observations.")
    for name, world in worlds.items():
        if not _name(name) or not isinstance(world, dict) or not _text(world.get("label")):
            raise TaosError(f"World {name!r} needs a short plain name and a label.")
        _readings(world.get("observations"), probes, f"World {name!r}")
    return {"hypotheses": {row["id"]: row for row in hypotheses}, "probes": probes, "pilots": pilots,
            "regions": regions}


def identity(case):
    return {"id": case["id"], "revision": case["revision"], "sha256": digest(case)}


def fits(prediction, value, reference):
    if prediction == "same":
        return value == reference
    if prediction == "zero":
        return value == 0
    return prediction == "any" or value > 0


def exclusive(first, second, reference):
    """True when no single observation can satisfy both predictions. Unequal words are not enough:
    an earlier value of 7 is also more than zero, and an earlier value of 0 is also zero."""
    pair = {first, second}
    if "any" in pair or first == second:
        return False
    if pair == {"zero", "positive"}:
        return True
    return (reference != 0) if pair == {"same", "zero"} else (reference == 0)


def observation_limit(case, probe):
    for key in sorted(probe.get("basis") or {}):
        if probe["basis"][key] != case["change"]["basis"][key]:
            return f"Different {key} from the batch."
    if probe["kind"] == "witness" and not _text(probe.get("source")):
        return "The witness has no independent source."
    return None


def excluded_evidence(case, index, readings):
    return {name: reason for name in readings
            if (reason := observation_limit(case, index["probes"][name]))}


def standing(case, index, readings, among=None):
    """The explanations allowed by observations that apply to this batch."""
    names = list(index["hypotheses"]) if among is None else among
    usable = [(index["probes"][name], value) for name, value in readings.items()
              if not observation_limit(case, index["probes"][name])]
    return [name for name in names if all(
        fits(probe["predict"][name], value, probe.get("reference")) for probe, value in usable)]


def assess(case, index, pilot, live):
    """Say whether one pilot may be run and whether it can settle the question among the live explanations."""
    probes = [index["probes"][name] for name in pilot["probes"]]
    units, issues = case["units"], []
    if pilot["cost"] > case["budget"]:
        issues.append(f"It costs {pilot['cost']} {units}. The budget is {case['budget']}.")
    if not any(probe["kind"] == "control" and _count(probe.get("reference")) for probe in probes):
        issues.append("It has no control: a quantity the change should leave alone, with its earlier value.")
    witnesses = [probe for probe in probes if probe["kind"] == "witness" and _text(probe.get("source"))]
    if not witnesses:
        issues.append("It has no witness: an input independently known to contain what the change adds.")
    for probe in probes:
        for key, value in sorted((probe.get("basis") or {}).items()):
            if value != case["change"]["basis"][key]:
                issues.append(f"{probe['label']} runs a different {key}. It would test something other than the batch.")
        if any(probe["predict"][name] == "any" for name in live):
            issues.append(f"{probe['label']} states no prediction for an explanation still standing.")
    usable = [probe for probe in probes if not observation_limit(case, probe)]
    open_pairs = [[a, b] for i, a in enumerate(live) for b in live[i + 1:] if not any(
        exclusive(probe["predict"][a], probe["predict"][b], probe.get("reference")) for probe in usable)]
    covered = {probe.get("region") for probe in witnesses}
    uncovered = [region["id"] for region in index["regions"] if region["id"] not in covered]
    return {"id": pilot["id"], "cost": pilot["cost"], "admissible": not issues, "issues": issues,
            "open_pairs": open_pairs, "uncovered": uncovered,
            "settles": not issues and not open_pairs and not uncovered}


def seal(case, index, pilot):
    """Fingerprint the predictions for one pilot before any observation exists."""
    return digest({"case": digest(case), "pilot": pilot["id"],
                   "predictions": {name: index["probes"][name]["predict"] for name in pilot["probes"]}})


def _gap(case, index, row):
    labels = {name: item["label"] for name, item in index["hypotheses"].items()}
    regions = {region["id"]: region["label"] for region in index["regions"]}
    parts = list(row["issues"])
    parts += [f"It cannot tell “{labels[a]}” from “{labels[b]}”." for a, b in row["open_pairs"]]
    if row["uncovered"] and len(row["uncovered"]) < len(regions):
        parts.append("No witness covers " + ", ".join(regions[name] for name in row["uncovered"]) + ".")
    return " ".join(parts)


def plan(case):
    index = check_case(case)
    live = standing(case, index, case.get("observed", {}))
    rows = [assess(case, index, pilot, live) for pilot in index["pilots"].values()]
    for row in rows:
        row["gap"] = _gap(case, index, row)
    settling = sorted((row for row in rows if row["settles"]),
                      key=lambda row: (row["cost"], len(index["pilots"][row["id"]]["probes"]), row["id"]))
    result = {"format": PLAN, "engine": ENGINE, "case": identity(case), "live": live,
              "ruled_out": [name for name in index["hypotheses"] if name not in live],
              "pilots": rows, "choice": None, "seal": None}
    limits = excluded_evidence(case, index, case.get("observed", {}))
    if limits:
        result["unused_evidence"] = limits
    if not live:
        result.update(state="no_call", reason="No listed explanation fits what was already observed. "
                                              "Something outside the stated change differs.")
    elif len(live) == 1:
        result.update(state="single", reason="One explanation fits what was already observed: “"
                                             + index["hypotheses"][live[0]]["label"] + "”.")
    elif settling:
        choice = index["pilots"][settling[0]["id"]]
        result.update(state="pilot", choice=choice["id"], seal=seal(case, index, choice),
                      reason=f"{choice['label']} is the least expensive pilot on offer that can settle the question, "
                             f"at {choice['cost']} {case['units']}.")
    else:
        need = case["needs"] if _text(case.get("needs")) else "Name the missing reference or enlarge the budget."
        result.update(state="no_call", reason="No pilot on offer can settle the question within the budget. " + need)
    return result


def read(case, pilot_id, observations, sealed=None):
    """Read what a pilot returned. A definite call needs an admissible pilot and exactly one explanation left."""
    index = check_case(case)
    if not isinstance(pilot_id, str) or pilot_id not in index["pilots"]:
        raise TaosError(f"Unknown pilot: {pilot_id!r}. The case offers " + ", ".join(index["pilots"]) + ".")
    pilot = index["pilots"][pilot_id]
    _readings(observations, {name: 1 for name in pilot["probes"]}, "The observations")
    fingerprint = seal(case, index, pilot)
    if sealed is not None and sealed != fingerprint:
        raise TaosError("The predictions differ from the ones sealed before the run. Keep the sealed plan, "
                        "and read these observations as a new case.")
    known = case.get("observed", {})
    live = standing(case, index, known)
    left = standing(case, index, observations, live)
    row = assess(case, index, pilot, live)
    missing = [name for name in pilot["probes"] if name not in observations]
    labels = {name: item["label"] for name, item in index["hypotheses"].items()}
    moved = [index["probes"][name] for name in pilot["probes"] if name in observations
             and index["probes"][name]["kind"] == "control" and observations[name] != index["probes"][name]["reference"]]
    hypothesis, reversal = None, []
    if moved or not left:
        state, left = "no_call", ([] if moved else left)
        reason = "No listed explanation fits these observations."
        if moved:
            reason = "The pilot cannot be read. " + " ".join(f"{probe['label']} moved from {probe['reference']} to {observations[probe['id']]}."
                                     for probe in moved) + " Something outside the stated change differs."
        step = "Find what else differs before reading the changed range."
    elif missing:
        state = "open"
        reason = "Still waiting for: " + ", ".join(index["probes"][name]["label"] for name in missing) + "."
        step = "Keep the sealed predictions and read the remaining observations when they return."
    elif len(left) > 1 or not row["settles"]:
        state = "open"
        reason = ("These observations fit more than one explanation: " + ", ".join(f"“{labels[n]}”" for n in left) + "."
                  if len(left) > 1 else "These observations fit “" + labels[left[0]] + "”. " + _gap(case, index, row))
        # The next command reads the same case. Recommend a test that can settle it with that evidence.
        step = _next_pilot(case, index, live, pilot)
    else:
        state, hypothesis = "decided", left[0]
        reason = "Every observation fits “" + labels[hypothesis] + "” and no other listed explanation."
        step = index["hypotheses"][hypothesis]["action"]
        for name in pilot["probes"]:
            if observation_limit(case, index["probes"][name]):
                continue
            predict, reference = index["probes"][name]["predict"], index["probes"][name].get("reference")
            for other in live:
                if other != hypothesis and exclusive(predict[other], predict[hypothesis], reference):
                    reversal.append({"probe": name, "outcome": predict[other], "hypothesis": other})
    reuse = [{"id": item["id"], "action": "check" if hypothesis is None else
              ("reuse" if hypothesis in item["holds_under"] else "rerun")} for item in case.get("prior_results", [])]
    body = {"format": RECEIPT, "engine": ENGINE, "case": identity(case), "pilot": pilot_id, "seal": fingerprint,
            "known": dict(known), "observations": dict(observations), "state": state, "hypothesis": hypothesis,
            "standing": left, "missing": missing, "uncovered": row["uncovered"], "admissible": row["admissible"],
            "reason": reason, "next": step, "reuse": reuse, "reversal": reversal}
    limits = excluded_evidence(case, index, {**known, **observations})
    if limits:
        body["unused_evidence"] = limits
        if hypothesis is not None:
            body["reason"] = f"The eligible observations fit “{labels[hypothesis]}” and no other listed explanation."
    return dict(body, receipt_sha256=digest(body))


def _next_pilot(case, index, left, used):
    remaining = dict(case, budget=max(case["budget"] - used["cost"], 0))
    rows = sorted((assess(remaining, index, pilot, left) for pilot in index["pilots"].values()),
                  key=lambda row: (row["cost"], row["id"]))
    for row in rows:
        if row["settles"] and row["id"] != used["id"]:
            return f"{index['pilots'][row['id']]['label']} can settle it for {row['cost']} more {case['units']}."
    need = case["needs"] if _text(case.get("needs")) else "Name the missing reference or enlarge the budget."
    return "No pilot on offer settles it within the remaining budget. " + need


def verify(receipt, case):
    """Replay a colleague's receipt against this copy of the case. An old pass is never reused silently."""
    recorded = {key: receipt.get(key) for key in ("state", "hypothesis")} if isinstance(receipt, dict) else {}
    def result(status, message, current=None):
        return {"status": status, "message": message, "recorded": recorded, "current": current}

    if not isinstance(receipt, dict) or receipt.get("format") != RECEIPT:
        return result("unreadable", f"Expected a {RECEIPT} receipt.")
    if receipt.get("engine") != ENGINE:
        return result("unreadable", f"This receipt was written by {receipt.get('engine')!r}. This copy reads {ENGINE}. "
                                    "Use the release that wrote it, or read the pilot again here.")
    if portable(receipt, "receipt"):
        return result("unreadable", portable(receipt, "receipt") + " Ask for the original file.")
    if not isinstance(receipt.get("pilot"), str) or not isinstance(receipt.get("observations"), dict):
        return result("unreadable", "The receipt must name its pilot as text and list its observations by probe id. "
                                    "Ask for the original file.")
    body = {key: value for key, value in receipt.items() if key != "receipt_sha256"}
    try:
        altered = digest(body) != receipt.get("receipt_sha256")
    except (TypeError, ValueError):
        altered = True
    if altered:
        return result("altered", "The receipt no longer matches its own SHA-256. Ask for the original file.")
    try:
        current = read(case, receipt.get("pilot"), receipt.get("observations"))
    except TaosError as exc:
        return result("changed", f"This copy of the case cannot replay the receipt. {exc}")
    theirs = receipt.get("case") if isinstance(receipt.get("case"), dict) else {}
    if theirs.get("sha256") != current["case"]["sha256"]:
        return result("changed", f"The case changed after this receipt was written (it read revision "
                                 f"{theirs.get('revision')}, this copy is revision {current['case']['revision']}). "
                                 "Its conclusion stands for the earlier case only. The same observations read here: "
                                 + current["reason"], current)
    if current["receipt_sha256"] != receipt["receipt_sha256"]:
        return result("altered", "The observations give a different reading here. Ask for the original file.", current)
    return result("reproduced", "This copy reaches the same reading from the same case and observations.", current)


def read_json(path, what):
    def unique(pairs):
        fields = {}
        for key, value in pairs:
            if key in fields:
                raise TaosError(f"Conflicting duplicate JSON field: {key!r}.")
            fields[key] = value
        return fields

    def invalid(value):
        raise TaosError(f"{NUMBERS} Found {value}.")

    def integer(value):
        if value.startswith("-") or int(value) > MAX_COUNT:
            invalid(value)
        return int(value)

    try:
        if not path.is_file() or path.stat().st_size > LIMIT:
            raise TaosError(f"Give the path of a saved {what} file of at most 1 MiB. {str(path)[:80]!r} is not one.")
        return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique, parse_constant=invalid,
                          parse_float=invalid, parse_int=integer)
    except (OSError, ValueError, RecursionError) as exc:
        raise TaosError(f"Could not read the {what}: {exc}") from exc


def _said(probe, prediction):
    if prediction == "same":
        return f"{probe['reference']}, as before"
    return WORDS[prediction]


def plan_text(case, report):
    index = check_case(case)
    labels = {name: row["label"] for name, row in index["hypotheses"].items()}
    lines = [case["title"], case["question"], "", "Already observed"]
    lines += [f"  {index['probes'][name]['label']}: {value}" for name, value in case.get("observed", {}).items()]
    for name, reason in report.get("unused_evidence", {}).items():
        lines.append(f"  Set aside {index['probes'][name]['label']}: {reason}")
    lines += ["", "Explanations still standing"] + [f"  {labels[name]}" for name in report["live"]]
    if report["ruled_out"]:
        lines += ["Ruled out by what was observed"] + [f"  {labels[name]}" for name in report["ruled_out"]]
    lines += ["", f"Pilots on offer (budget {case['budget']} {case['units']})"]
    for row in report["pilots"]:
        verdict = "can settle the question" if row["settles"] else row["gap"]
        lines.append(f"  {index['pilots'][row['id']]['label']} · {row['cost']} {case['units']} · {verdict}")
    lines += ["", report["reason"]]
    if report["choice"]:
        lines += ["", "Predictions, sealed before the run"]
        for name in index["pilots"][report["choice"]]["probes"]:
            probe = index["probes"][name]
            lines.append(f"  {probe['label']}")
            lines += [f"    {labels[item]}: {_said(probe, probe['predict'][item])}" for item in report["live"]]
        lines += ["", "Seal SHA-256: " + report["seal"]]
    lines.append("Case SHA-256: " + report["case"]["sha256"])
    return "\n".join(lines)


def receipt_text(case, receipt):
    index = check_case(case)
    labels = {name: row["label"] for name, row in index["hypotheses"].items()}
    regions = {region["id"]: region["label"] for region in index["regions"]}
    heading = {"decided": "Decided", "open": "Still open", "no_call": "No call"}[receipt["state"]]
    lines = [f"{heading} · {index['pilots'][receipt['pilot']]['label']}", ""]
    lines += [f"  {index['probes'][name]['label']}: {value}" for name, value in receipt["observations"].items()]
    for name, reason in receipt.get("unused_evidence", {}).items():
        lines.append(f"  Set aside {index['probes'][name]['label']}: {reason}")
    lines += ["", receipt["reason"], "Next: " + receipt["next"]]
    if receipt["reuse"]:
        results = {row["id"]: row["label"] for row in case["prior_results"]}
        lines += ["", "What still holds"]
        for row in receipt["reuse"]:
            word, action = REUSE[row["action"]]
            lines.append(f"  {word:<9}{results[row['id']]}" + (f" · {action}" if action else ""))
    if receipt["reversal"]:
        lines += ["", "What would have reversed this"]
        lines += [f"  {index['probes'][row['probe']]['label']} returning "
                  f"{_said(index['probes'][row['probe']], row['outcome'])} would point to “{labels[row['hypothesis']]}”."
                  for row in receipt["reversal"]]
    if receipt["uncovered"]:
        lines += ["", "Where the evidence runs out: no witness covers "
                  + ", ".join(regions[name] for name in receipt["uncovered"]) + "."]
    lines += ["", "Receipt SHA-256: " + receipt["receipt_sha256"]]
    return "\n".join(lines)


def register(sub):
    parser = sub.add_parser("pilot", help="choose a small test that can tell the explanations apart before a batch")
    verbs = parser.add_subparsers(dest="pilot_action", required=True)
    planner = verbs.add_parser("plan", help="list the explanations still standing and the cheapest pilot that settles them")
    planner.add_argument("case", type=Path)
    planner.add_argument("--json", action="store_true")
    planner.set_defaults(func=_plan)
    reader = verbs.add_parser("read", help="read what a pilot returned into a receipt")
    reader.add_argument("case", type=Path)
    source = reader.add_mutually_exclusive_group(required=True)
    source.add_argument("--world", help="replay one of the returns saved in the case")
    source.add_argument("--observed", type=Path, metavar="FILE",
                        help='path of a saved JSON file such as {"control": 82, "witness-60-70": 0}')
    reader.add_argument("--pilot", help="the pilot that ran (default: the one the plan chooses)")
    reader.add_argument("--seal", help="the seal printed by plan, to confirm the predictions were fixed first")
    reader.add_argument("--json", action="store_true", help="print the receipt the HPC page can open")
    reader.set_defaults(func=_read)
    checker = verbs.add_parser("verify", help="replay a colleague's receipt against this copy of the case")
    checker.add_argument("receipt", type=Path)
    checker.add_argument("--case", type=Path, required=True)
    checker.add_argument("--json", action="store_true")
    checker.set_defaults(func=_verify)


def _plan(args, paths):
    case = read_json(args.case, "case")
    report = plan(case)
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else plan_text(case, report))


def _read(args, paths):
    case = read_json(args.case, "case")
    report = plan(case)
    pilot = args.pilot or report["choice"]
    if pilot is None:
        raise TaosError(report["reason"] + " Name a pilot with --pilot to read one anyway.")
    if args.world is not None:
        worlds = case.get("worlds", {})
        if args.world not in worlds:
            raise TaosError("The case saves these returns: " + (", ".join(worlds) or "none") + ".")
        members = check_case(case)["pilots"].get(pilot, {}).get("probes", [])
        observations = {name: value for name, value in worlds[args.world]["observations"].items() if name in members}
    else:
        observations = read_json(args.observed, "observations")
        if not isinstance(observations, dict):
            raise TaosError('The observations file must hold one JSON object, such as {"control": 82}.')
    receipt = read(case, pilot, observations, args.seal)
    print(json.dumps(receipt, indent=2, ensure_ascii=False) if args.json else receipt_text(case, receipt))


def _verify(args, paths):
    report = verify(read_json(args.receipt, "receipt"), read_json(args.case, "case"))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print({"reproduced": "Reproduced", "changed": "The case changed", "altered": "Altered",
               "unreadable": "Unreadable"}[report["status"]] + " · " + report["message"])
        if report["recorded"].get("state"):
            print("Recorded when written: " + str(report["recorded"]["state"])
                  + (" · " + str(report["recorded"]["hypothesis"]) if report["recorded"].get("hypothesis") else ""))
    if report["status"] != "reproduced":
        raise SystemExit(1)
