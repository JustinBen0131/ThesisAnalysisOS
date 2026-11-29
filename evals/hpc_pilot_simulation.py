#!/usr/bin/env python3
"""Can a random case lead the pilot rules to a wrong call, an unsettled pilot, an overspend or a false replay?

This is a model, not a measurement. No real batch ran.

Each simulated case is a valid taos.hpc.pilot.v1 file: two to four explanations, one to three changed regions, three
to nine probes with a prediction for every explanation, references, already-observed values, earlier results, a
budget and the pilots on offer, among them a rerun of every batch input. The explanations follow four patterns (the
batch result stands; the earlier recipe ran; the change ran and the batch holds new records; the change ran for all
but one region). Two cases in five are careful: every witness has a source and every probe runs the batch's own
recipe, settings and check. In the others a share of the predictions, set per case, is replaced by random ones, and
witnesses without a source and probes on another build appear at the rates in PARAMETERS. A case the rules' own
validation refuses is counted as a generator fault and left out.

One explanation is the hidden truth, drawn uniformly before the rules see the case, so it is independent of anything
they choose. Every probe then has one value, the one the truth produces:

  same        the probe's reference
  zero        0
  positive    a whole number from 1 to the value ceiling
  any         a whole number from 0 to the value ceiling

A probe that names a different recipe, settings or check from the batch tests another build. Its value follows the
explanation true of that build, drawn independently of the hidden truth, as the shipped range-change case records
for its developer build. Already-observed values are these same values for a random subset of probes. A pilot
returns the values of its probes.

The rules then plan the case and read returns. Five counts must be zero:

  (a) Definite calls naming a wrong explanation. A definite call is a plan in state "single", which names the one
      explanation that fits what was already observed, or a receipt in state "decided". Every pilot on offer is read
      with its complete truthful return.
  (b) Chosen pilots whose truthful return leaves the question open: the plan is in state "pilot" and reading the
      chosen pilot's complete truthful return, under the plan's seal, gives "open" or "no_call", not "decided".
  (c) Settling pilots cheaper than the chosen one. A pilot settles when the plan marks it so: admissible (within
      budget, a control with a reference, a witness with a source, the batch's own recipe, settings and check, a
      prediction for every live explanation), no pair of live explanations it cannot tell apart, and every changed
      region covered by a witness with a source. Counted whenever two or more explanations are live; when the plan
      chooses nothing, every settling pilot counts.
  (d) Receipts verify fails to reproduce. Every receipt read above, a partial return of the chosen pilot (of a random
      pilot when none is chosen) that has two or more probes, and an arbitrary return of a random pilot are written
      to JSON text and checked against a separate JSON copy of the case. Verify must answer "reproduced".
  (e) Single-field edits that verify still calls reproduced. The receipt of the chosen pilot (of a random pilot when
      none is chosen) is checked against the case with one field changed at a time: a scientific input (recipe,
      settings, a probe's input, reference or source), the check or the case revision, an observation (changed, added
      or removed), a prediction, the budget, a cost or the unit, the format version. Then one field of the receipt
      changes against the unchanged case: its engine version, an observation, or its state or explanation resealed
      under a new SHA-256. Verify must refuse every one.

A plan or receipt that makes no call is valid under every count except (b).

The same cases, hidden truths and values also score four ways of acting. A conclusion is wrong when it names an
explanation other than the hidden truth. Spend is in the cases' own unit, worker-minutes, summed over cases.

  TAOS       plan; conclude from "single", or run the chosen pilot and conclude only from "decided"
  accept     accept the zeros: run nothing and take the batch at face value
  rerun      rerun everything: run every batch input again, at the batch's cost, whatever the budget
  cheapest   run the cheapest pilot on offer, whatever its admissibility or the budget

The three ordinary ways conclude the only explanation left when one is left. When several are left they take the
face-value reading, the explanation under which every earlier result still holds, if it is among them.

Two further lines are reported beside the five counts, not as part of them. The first lets the input of a witness
without a source lack what its reference claims, half the time, and counts chosen pilots that tell some pair of
explanations apart only with such a witness, and wrong calls that follow. The second follows every open receipt
whose next step names a pilot that "can settle it", and reads that pilot's truthful return twice: on the same case,
and on the case with the first pilot's observations added to what was already observed.

    python3 evals/hpc_pilot_simulation.py            print the table
    python3 evals/hpc_pilot_simulation.py --write    store the result
    python3 evals/hpc_pilot_simulation.py --verify   recompute, compare, and require the five counts to be zero

Standard library only. Every random draw is an integer from the SplitMix64 generator written out below. Case n is
built from the n-th output of a generator seeded with the stored seed, so one case can be rebuilt alone (--case n).
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from taos_core import hpc_pilot as pilot  # noqa: E402
from taos_core.util import TaosError  # noqa: E402
from evals import measured  # noqa: E402

RESULT = Path(__file__).resolve().parent / "results" / "hpc_pilot_simulation.json"
STANDS_ON = ["evals/hpc_pilot_simulation.py", "evals/measured.py", "taos_core/hpc_pilot.py", "taos_core/basis.py", "taos_core/util.py"]
MASK = (1 << 64) - 1
UNITS = "worker-minutes"
BASIS = {"recipe": "summary-v2", "settings": "range-wide", "check": "count-per-range-v1"}
PATTERNS = ("stands", "stale", "effect", "partial")
INVARIANTS = (
    ("a", "definite calls naming a wrong explanation"),
    ("b", "chosen pilots whose truthful return leaves the question open"),
    ("c", "settling pilots cheaper than the chosen one"),
    ("d", "receipts verify fails to reproduce"),
    ("e", "single-field edits verify still calls reproduced"),
)
POLICIES = (
    ("taos", "TAOS: plan, then read the chosen pilot"),
    ("accept", "accept the zeros"),
    ("rerun", "rerun everything"),
    ("cheapest", "cheapest pilot regardless of admissibility"),
)
EXAMPLES = 3

# Fixed before the first run. Ranges are inclusive; rates are whole percentages so no rounding is hidden.
PARAMETERS = {
    "seed": 20261129,
    "cases": 3000,
    "careful_percent": 40,
    "explanations": [2, 4],
    "regions": [1, 3],
    "probes": [3, 9],
    "pilots": [2, 6],
    "designed_pilot_percent": 60,
    "value_ceiling": 9,
    "zero_reference_percent": 20,
    "noise_percent": [0, 10, 30, 100],
    "other_basis_percent": 10,
    "named_basis_percent": 6,
    "unsourced_witness_percent": 25,
    "observed_batch_percent": 50,
    "observed_other_percent": 6,
    "budget_ceiling": 100,
    "pilot_cost_ceiling": 40,
    "rerun_cost": [80, 240],
    "absent_content_percent": 50,
}

DOES_NOT_COVER = [
    "No real batch ran. The case shapes, rates and costs are invented.",
    "The hidden truth is always one of the listed explanations. A truth outside the list, such as a moved control, is "
    "not drawn.",
    "A probe on the batch's own recipe, settings and check returns exactly what the true explanation predicts. Noise "
    "and drift inside a probe are not modelled.",
    "A witness without a source returns what the truth predicts in the five counts. Only the line beyond them lets "
    "its input lack the claimed content.",
    "Each way of acting runs at most one pilot. None follows a receipt's next step; the next-step line is read apart.",
    "Spend counts pilot and rerun costs only, not the cost of acting on a wrong conclusion.",
]


class SplitMix64:
    """The SplitMix64 generator (Steele, Lea and Flood, 2014)."""

    def __init__(self, seed: int) -> None:
        self.state = seed & MASK

    def next(self) -> int:
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        """An integer from 0 to n - 1: the high 64 bits of a draw multiplied by n."""
        return (self.next() * n) >> 64


def between(rng: SplitMix64, low: int, high: int) -> int:
    return low + rng.below(high - low + 1)


def chance(rng: SplitMix64, percent: int) -> bool:
    return rng.below(100) < percent


def choose(rng: SplitMix64, items: list):
    return items[rng.below(len(items))]


def shuffled(rng: SplitMix64, items: list) -> list:
    """Fisher-Yates, from the last position down."""
    items = list(items)
    for i in range(len(items) - 1, 0, -1):
        j = rng.below(i + 1)
        items[i], items[j] = items[j], items[i]
    return items


def text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def random_word(rng: SplitMix64) -> str:
    """same, zero and positive three times as likely as any."""
    n = rng.below(10)
    return "same" if n < 3 else "zero" if n < 6 else "positive" if n < 9 else "any"


def pattern_word(role: str, region, pattern: str, missing: str) -> str:
    """What each pattern predicts before noise. The batch result standing predicts zeros in the batch and the known
    count at a witness; the earlier recipe predicts zero at every witness; a partial change misses one region."""
    if role in ("control", "original"):
        return "same"
    if role == "added":
        return "positive" if pattern == "effect" else "zero"
    if pattern == "stale" or (pattern == "partial" and region == missing):
        return "zero"
    return "same"


def draw_value(rng: SplitMix64, word: str, reference, p: dict) -> int:
    if word == "same":
        return reference
    if word == "zero":
        return 0
    if word == "positive":
        return between(rng, 1, p["value_ceiling"])
    return rng.below(p["value_ceiling"] + 1)


def foreign(probe: dict) -> bool:
    return any(BASIS.get(key) != value for key, value in (probe.get("basis") or {}).items())


def make_case(rng: SplitMix64, number: int, p: dict) -> tuple:
    """One case and its hidden side.

    A careful case has no noise, a source on every witness and every probe on the batch's build. Other cases take a
    noise level and the defect rates in the parameters. A partial change needs two regions: with one region it would
    predict exactly what the earlier recipe predicts, so a one-region case has at most three explanations.

    Order of draws: whether the case is careful, the number of regions, the region a partial change misses, the
    number of explanations, the order of the other patterns, the order of all patterns, the noise level, whether
    the batch kept an original-range probe, the number of controls, the number of probes, the order of the probes.
    Per probe: for a witness whether it sits in a region and, past the first witness for each region, which one;
    for the added-range batch probe whether it sits in a region and which; except for a control, one draw per
    explanation for noise and one more for each replaced prediction; its reference; whether a reference it does not
    need is kept; for a witness its source; its build and which setting it names. Then the rerun cost, the number
    of pilots and per pilot whether it is designed, its members, their order and its cost; the order of the pilots;
    the budget; the earlier results; the hidden truth; per other build the explanation true of it; per probe its
    value; per probe whether it is already observed; per witness without a source whether its input lacks the
    claimed content. A careful case still draws for sources and builds and sets the draws aside; its noise level
    is zero, so no prediction is replaced.
    """
    careful = chance(rng, p["careful_percent"])
    regions = ["r%d" % (i + 1) for i in range(between(rng, *p["regions"]))]
    missing = choose(rng, regions)
    others = list(PATTERNS[1:]) if len(regions) > 1 else ["stale", "effect"]
    count = min(between(rng, *p["explanations"]), 1 + len(others))
    patterns = shuffled(rng, ["stands"] + shuffled(rng, others)[:count - 1])
    names = ["h%d" % (i + 1) for i in range(count)]
    pattern_of = dict(zip(names, patterns))
    face = names[patterns.index("stands")]
    level = choose(rng, p["noise_percent"])
    noise = 0 if careful else level
    roles = ["added"] + (["original"] if chance(rng, 50) else [])
    controls = (0, 1, 1, 1, 1, 1, 2, 2, 2, 2)[rng.below(10)]
    witnesses = max(len(regions), between(rng, *p["probes"]) - len(roles) - controls)
    roles = shuffled(rng, roles + ["control"] * controls + ["witness"] * witnesses)

    probes, seen = [], 0
    for j, role in enumerate(roles, 1):
        probe = {"id": "probe-%d" % j, "label": "Probe %d (%s)" % (j, role),
                 "kind": "observation" if role in ("added", "original") else role, "input": "input-%d" % j}
        region = None
        if role == "witness":
            seen += 1
            if rng.below(10):  # the first witnesses take the regions in order; one in ten sits in none
                region = regions[seen - 1] if seen <= len(regions) else choose(rng, regions)
        elif role == "added" and rng.below(4):
            region = choose(rng, regions)
        if region:
            probe["region"] = region
        predict = {}
        for name in names:
            word = pattern_word(role, region, pattern_of[name], missing)
            if role != "control" and chance(rng, noise):
                word = random_word(rng)
            predict[name] = word
        probe["predict"] = predict
        reference = 0 if chance(rng, p["zero_reference_percent"]) else between(rng, 1, p["value_ceiling"])
        if "same" in predict.values() or chance(rng, 50):
            probe["reference"] = reference
        if role == "witness":
            n = rng.below(100)
            if careful or n >= p["unsourced_witness_percent"]:
                probe["source"] = "Independent record of input-%d" % j
            elif n < 5:
                probe["source"] = " "  # blank: the rules read it as no source
        n, key = rng.below(100), choose(rng, sorted(BASIS))
        if role in ("witness", "control") and n < p["other_basis_percent"] and not careful:
            probe["basis"] = {key: BASIS[key] + "-other"}
        elif n >= 100 - p["named_basis_percent"]:
            probe["basis"] = {key: BASIS[key]}
        probes.append(probe)

    ids = {role: [probe["id"] for probe, kind in zip(probes, roles) if kind == role] for role in set(roles)}
    batch = [probe["id"] for probe, role in zip(probes, roles) if role in ("added", "original")]
    pilots = [{"id": "rerun-all", "label": "Run every batch input again", "probes": batch,
               "cost": between(rng, *p["rerun_cost"])}]
    for n in range(between(rng, *p["pilots"])):
        members = []
        if chance(rng, p["designed_pilot_percent"]):  # a control and a witness for each region, as an author would
            for here in [ids.get("control", [])] + [[probe["id"] for probe in probes if probe["kind"] == "witness"
                                                     and probe.get("region") == region] for region in regions]:
                good = [name for name in here if not foreign(index_of(probes, name))
                        and (index_of(probes, name)["kind"] == "control" or text(index_of(probes, name).get("source")))]
                if here:  # the author usually keeps to the batch's build and to witnesses with a source
                    members.append(choose(rng, good if good and rng.below(4) else here))
            if chance(rng, 50):
                members.append(choose(rng, ids["added"]))
        else:
            if ids.get("control") and rng.below(4):
                members.append(choose(rng, ids["control"]))
            if ids.get("witness") and rng.below(10):
                members += shuffled(rng, ids["witness"])[:between(rng, 1, min(3, len(ids["witness"])))]
            if chance(rng, 20):
                members.append(choose(rng, ids["added"]))
        if not members:
            members.append(choose(rng, [probe["id"] for probe in probes]))
        members = shuffled(rng, members)
        if len(pilots) > 1 and rng.below(4) == 0:
            cost = choose(rng, [row["cost"] for row in pilots[1:]])  # a tie with an earlier pilot
        else:
            cost = between(rng, 1, p["pilot_cost_ceiling"])
        pilots.append({"id": "pilot-%d" % (n + 1), "label": "Pilot %d" % (n + 1), "probes": members, "cost": cost})
    pilots = shuffled(rng, pilots)
    n = rng.below(16)  # a quarter of budgets equal some pilot's cost; one in sixteen is zero
    budget = choose(rng, [row["cost"] for row in pilots]) if n < 4 else 0 if n == 4 else \
        between(rng, 0, p["budget_ceiling"])

    results = []
    for n in range(between(rng, 1, 3)):
        holds = [name for name in names if name == face or chance(rng, 50)]
        results.append({"id": "result-%d" % (n + 1), "label": "Earlier result %d" % (n + 1), "holds_under": holds})
    for name in names:
        if name != face and all(name in row["holds_under"] for row in results):
            choose(rng, results)["holds_under"].remove(name)

    truth = choose(rng, names)
    builds = {}
    for probe in probes:
        signature = json.dumps(probe.get("basis") or {}, sort_keys=True)
        if foreign(probe) and signature not in builds:
            builds[signature] = choose(rng, names)
    world = {}
    for probe in probes:
        holds = builds[json.dumps(probe["basis"], sort_keys=True)] if foreign(probe) else truth
        world[probe["id"]] = draw_value(rng, probe["predict"][holds], probe.get("reference"), p)
    observed = {}
    for probe, role in zip(probes, roles):
        if chance(rng, p["observed_batch_percent"] if role in ("added", "original") else p["observed_other_percent"]):
            observed[probe["id"]] = world[probe["id"]]
    absent = [probe["id"] for probe in probes if probe["kind"] == "witness" and not text(probe.get("source"))
              and not foreign(probe) and chance(rng, p["absent_content_percent"])]
    stress = dict(world)
    for name in absent:
        if index_of(probes, name)["predict"][truth] in ("same", "positive"):
            stress[name] = 0

    case = {
        "format": pilot.CASE, "id": "sim-%d" % number, "revision": "1", "title": "Simulated case %d" % number,
        "question": "The batch finished. Which listed explanation fits what it returned?", "units": UNITS,
        "budget": budget,
        "change": {"summary": "A selection range was widened.", "basis": dict(BASIS),
                   "regions": [{"id": region, "label": "Added region " + region} for region in regions]},
        "hypotheses": [{"id": name, "label": "Explanation %s (%s)" % (name, pattern_of[name]),
                        "action": "Act on explanation %s." % name} for name in names],
        "probes": probes, "observed": observed, "pilots": pilots, "prior_results": results,
        "needs": "Find an input independently known to hold records in each added region.",
    }
    hidden = {"truth": truth, "face": face, "world": world, "stress": stress, "absent": absent, "careful": careful,
              "rerun": "rerun-all", "other_basis_observed": any(foreign(index_of(probes, name)) for name in observed)}
    return case, hidden


def index_of(probes: list, name: str) -> dict:
    return next(probe for probe in probes if probe["id"] == name)


def returns(index: dict, chosen: str, values: dict) -> dict:
    return {name: values[name] for name in index["pilots"][chosen]["probes"] if name in values}


def roundtrip(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def calls(case: dict, hidden: dict) -> dict:
    """Counts (a), (b) and (c) for one case, as [found, examined], with the plan and the truthful receipts."""
    index = pilot.check_case(case)
    report = pilot.plan(case)
    truth, world = hidden["truth"], hidden["world"]
    found = {"a": [0, 0], "b": [0, 0], "c": [0, 0]}
    if report["state"] == "single":
        found["a"] = [int(report["live"][0] != truth), 1]
    receipts = {}
    for chosen in index["pilots"]:
        seal = report["seal"] if chosen == report["choice"] else None
        receipts[chosen] = pilot.read(case, chosen, returns(index, chosen, world), seal)
        if receipts[chosen]["state"] == "decided":
            found["a"][0] += receipts[chosen]["hypothesis"] != truth
            found["a"][1] += 1
    if report["state"] == "pilot":
        found["b"] = [int(receipts[report["choice"]]["state"] != "decided"), 1]
    if len(report["live"]) >= 2:
        limit = next((row["cost"] for row in report["pilots"] if row["id"] == report["choice"]), None)
        found["c"] = [sum(1 for row in report["pilots"] if row["settles"] and (limit is None or row["cost"] < limit)), 1]
    return {"found": found, "index": index, "report": report, "receipts": receipts}


def edits(case: dict, receipt: dict, hidden: dict, rng: SplitMix64) -> list:
    """(category, field, receipt, case) for every one-field edit. Each changes exactly one value."""
    out = []

    def on_case(category, field, change):
        edited = copy.deepcopy(case)
        change(edited)
        out.append((category, field, receipt, edited))

    def on_receipt(category, field, change, reseal=False):
        edited = copy.deepcopy(receipt)
        change(edited)
        if reseal:
            edited["receipt_sha256"] = pilot.digest({k: v for k, v in edited.items() if k != "receipt_sha256"})
        out.append((category, field, edited, case))

    probes = case["probes"]
    j = rng.below(len(probes))
    on_case("scientific input", "change.basis.recipe", lambda c: c["change"]["basis"].update(recipe="summary-v3"))
    on_case("scientific input", "change.basis.settings", lambda c: c["change"]["basis"].update(settings="range-wider"))
    on_case("scientific input", "probes[].input", lambda c: c["probes"][j].update(input=c["probes"][j]["input"] + "b"))
    referenced = [i for i, row in enumerate(probes) if "reference" in row]
    if referenced:
        r = choose(rng, referenced)
        on_case("scientific input", "probes[].reference",
                lambda c: c["probes"][r].update(reference=c["probes"][r]["reference"] + 1))
    sourced = [i for i, row in enumerate(probes) if text(row.get("source"))]
    if sourced:
        s = choose(rng, sourced)
        on_case("scientific input", "probes[].source", lambda c: c["probes"][s].update(source=c["probes"][s]["source"] + "."))
    on_case("check revision", "change.basis.check", lambda c: c["change"]["basis"].update(check="count-per-range-v2"))
    on_case("check revision", "revision", lambda c: c.update(revision="2"))
    observed = sorted(case["observed"])
    if observed:
        o = choose(rng, observed)
        on_case("observation", "observed value", lambda c: c["observed"].update({o: c["observed"][o] + 1}))
        on_case("observation", "observed entry removed", lambda c: c["observed"].pop(o))
    unobserved = [row["id"] for row in probes if row["id"] not in case["observed"]]
    if unobserved:
        u = choose(rng, unobserved)
        on_case("observation", "observed entry added", lambda c: c["observed"].update({u: hidden["world"][u]}))
    k = rng.below(len(probes))
    h = choose(rng, sorted(probes[k]["predict"]))
    word = choose(rng, [w for w in pilot.PREDICTIONS if w != probes[k]["predict"][h]])
    on_case("prediction", "probes[].predict", lambda c: c["probes"][k]["predict"].update({h: word}))
    q = rng.below(len(case["pilots"]))
    on_case("budget or unit", "budget", lambda c: c.update(budget=c["budget"] + 1))
    on_case("budget or unit", "pilots[].cost", lambda c: c["pilots"][q].update(cost=c["pilots"][q]["cost"] + 1))
    on_case("budget or unit", "units", lambda c: c.update(units="node-hours"))
    on_case("version", "format", lambda c: c.update(format="taos.hpc.pilot.v2"))
    on_receipt("version", "receipt engine", lambda r: r.update(engine="taos.hpc.pilot.engine.v2"))
    on_receipt("version", "receipt engine, resealed", lambda r: r.update(engine="taos.hpc.pilot.engine.v2"), True)
    seen = sorted(receipt["observations"])
    if seen:
        v = choose(rng, seen)
        on_receipt("observation", "receipt observation",
                   lambda r: r["observations"].update({v: r["observations"][v] + 1}))
    state = choose(rng, [s for s in ("decided", "open", "no_call") if s != receipt["state"]])
    on_receipt("conclusion", "receipt state, resealed", lambda r: r.update(state=state), True)
    other = [row["id"] for row in case["hypotheses"] if row["id"] != receipt["hypothesis"]]
    named = choose(rng, other)
    on_receipt("conclusion", "receipt explanation, resealed", lambda r: r.update(hypothesis=named), True)
    return out


def verdict(receipt: dict, case: dict) -> str:
    try:
        return pilot.verify(roundtrip(receipt), roundtrip(case))["status"]
    except Exception as error:  # a crash is a failure to reproduce, never a pass
        return "raised " + type(error).__name__


def conclude(left: list, face: str):
    if len(left) == 1:
        return left[0]
    return face if face in left else None


def rests_on_unsourced(index: dict, chosen: str, live: list) -> bool:
    """Some pair of live explanations is told apart only by witnesses without a source."""
    probes = [index["probes"][name] for name in index["pilots"][chosen]["probes"]]
    trusted = [probe for probe in probes if probe["kind"] != "witness" or text(probe.get("source"))]

    def apart(rows, a, b):
        return any(pilot.exclusive(row["predict"][a], row["predict"][b], row.get("reference")) for row in rows)

    return any(apart(probes, a, b) and not apart(trusted, a, b) for i, a in enumerate(live) for b in live[i + 1:])


def examine(case: dict, hidden: dict, rng: SplitMix64, tally: dict) -> dict:
    """Every count for one accepted case. Returns the invariants it broke.

    Draws after the case's own, in order: the stand-in pilot when none is chosen, the partial return, the pilot and
    values of the arbitrary return, then the targets of the edits in the order edits() lists them."""
    got = calls(case, hidden)
    index, report, receipts = got["index"], got["report"], got["receipts"]
    truth, world, face = hidden["truth"], hidden["world"], hidden["face"]
    tally["plans"][report["state"]] += 1
    found = dict(got["found"])

    chosen = report["choice"] or choose(rng, sorted(index["pilots"]))
    extra = []
    members = index["pilots"][chosen]["probes"]
    if len(members) > 1:
        kept = shuffled(rng, members)[:between(rng, 1, len(members) - 1)]
        extra.append(pilot.read(case, chosen, {name: world[name] for name in kept}))
    other = choose(rng, sorted(index["pilots"]))
    extra.append(pilot.read(case, other, {name: rng.below(tally["ceiling"] + 1)
                                          for name in index["pilots"][other]["probes"] if rng.below(4)}))
    replayed = list(receipts.values()) + extra
    found["d"] = [sum(1 for receipt in replayed if verdict(receipt, case) != "reproduced"), len(replayed)]

    changes = edits(case, receipts[chosen], hidden, rng)
    found["e"] = [0, len(changes)]
    for category, field, receipt, edited in changes:
        status = verdict(receipt, edited)
        row = tally["edits"].setdefault(field, {"category": category, "examined": 0, "reproduced": 0})
        row["examined"] += 1
        if status == "reproduced":
            row["reproduced"] += 1
            found["e"][0] += 1

    live = report["live"]
    if report["state"] == "single":
        taos, taos_spend = live[0], 0
    elif report["state"] == "pilot":
        decided = receipts[report["choice"]]
        taos = decided["hypothesis"] if decided["state"] == "decided" else None
        taos_spend = index["pilots"][report["choice"]]["cost"]
    else:
        taos, taos_spend = None, 0
    cheapest = min(index["pilots"].values(), key=lambda row: (row["cost"], len(row["probes"]), row["id"]))
    rerun = index["pilots"][hidden["rerun"]]
    outcomes = {
        "taos": (taos, taos_spend),
        "accept": (conclude(live, face), 0),
        "rerun": (conclude(pilot.standing(case, index, returns(index, rerun["id"], world), live), face), rerun["cost"]),
        "cheapest": (conclude(pilot.standing(case, index, returns(index, cheapest["id"], world), live), face),
                     cheapest["cost"]),
    }
    for name, (conclusion, spend) in outcomes.items():
        row = tally["policies"][name]
        row["no_conclusion" if conclusion is None else "right_conclusions" if conclusion == truth
            else "wrong_conclusions"] += 1
        row["spend"] += spend
        row["spend_over_budget"] += spend > case["budget"]

    if report["state"] == "pilot":
        stress = tally["unsourced_witness"]
        if rests_on_unsourced(index, report["choice"], live):
            stress["chosen_pilots_telling_a_pair_apart_only_with_one"] += 1
        if any(name in hidden["absent"] for name in index["pilots"][report["choice"]]["probes"]):
            stress["chosen_pilots_reading_one_whose_input_lacks_the_claimed_content"] += 1
            receipt = pilot.read(case, report["choice"], returns(index, report["choice"], hidden["stress"]))
            if receipt["state"] == "decided" and receipt["hypothesis"] != truth \
                    and receipts[report["choice"]]["hypothesis"] == truth:
                stress["wrong_definite_calls_from_that_input"] += 1

    # An open receipt may name a pilot that "can settle it". Read that pilot on the same case, then on the case
    # with the first pilot's observations added to what was already observed and its cost taken from the budget.
    labels = {row["label"]: name for name, row in index["pilots"].items()}
    follow = tally["follow_up"]
    for first, receipt in receipts.items():
        if receipt["state"] != "open" or " can settle it for " not in receipt["next"]:
            continue
        named = labels[receipt["next"].split(" can settle it for ")[0]]
        follow["named"] += 1
        follow["decided_on_the_same_case"] += receipts[named]["state"] == "decided"
        added = dict(case, budget=max(case["budget"] - index["pilots"][first]["cost"], 0),
                     observed=dict(receipt["observations"], **case["observed"]))
        again = pilot.read(added, named, returns(index, named, world))
        follow["decided_with_the_first_observations_added"] += again["state"] == "decided"
        follow["wrong_with_the_first_observations_added"] += again["state"] == "decided" and again["hypothesis"] != truth

    broken = []
    for key, (count, examined) in found.items():
        row = tally["invariants"][key]
        row["count"] += count
        row["examined"] += examined
        if count:
            row["in_cases_observing_another_build"] += count if hidden["other_basis_observed"] else 0
            broken.append(key)
    return {"broken": broken}


def cases(p: dict):
    """(number, case, hidden) for every case number, with the per-case generator left after the draws."""
    master = SplitMix64(p["seed"])
    for number in range(1, p["cases"] + 1):
        rng = SplitMix64(master.next())
        case, hidden = make_case(rng, number, p)
        yield number, case, hidden, rng


def run(p: dict) -> tuple:
    """The stored result for these parameters, and the case numbers that broke each invariant."""
    tally = {
        "ceiling": p["value_ceiling"],
        "plans": {"pilot": 0, "single": 0, "no_call": 0},
        "invariants": {key: {"count": 0, "examined": 0, "in_cases_observing_another_build": 0} for key, _ in INVARIANTS},
        "policies": {key: {"wrong_conclusions": 0, "right_conclusions": 0, "no_conclusion": 0, "spend": 0,
                           "spend_over_budget": 0} for key, _ in POLICIES},
        "unsourced_witness": {"chosen_pilots_telling_a_pair_apart_only_with_one": 0,
                              "chosen_pilots_reading_one_whose_input_lacks_the_claimed_content": 0,
                              "wrong_definite_calls_from_that_input": 0},
        "follow_up": {"named": 0, "decided_on_the_same_case": 0, "decided_with_the_first_observations_added": 0,
                      "wrong_with_the_first_observations_added": 0},
        "edits": {},
    }
    rejected, failing = {}, {key: [] for key, _ in INVARIANTS}
    careful = observing = 0
    for number, case, hidden, rng in cases(p):
        try:
            pilot.check_case(case)
        except TaosError as error:
            reason = str(error)
            rejected[reason] = rejected.get(reason, 0) + 1
            continue
        careful += hidden["careful"]
        observing += hidden["other_basis_observed"]
        for key in examine(case, hidden, rng, tally)["broken"]:
            failing[key].append(number)
    accepted = p["cases"] - sum(rejected.values())
    result = {
        "question": "Can a random valid case lead the pilot rules to a wrong call, an unsettled pilot, an overspend "
                    "or a false replay?",
        "kind": "model, not a measurement",
        "generator": "SplitMix64, integer draws only",
        "engine": pilot.ENGINE,
        "measured_on": measured.stamp(STANDS_ON),
        "parameters": p,
        "units": UNITS,
        "cases": {"generated": p["cases"], "accepted": accepted, "rejected": sum(rejected.values()),
                  "rejected_reasons": rejected, "careful": careful,
                  "observing_a_probe_on_another_build": observing},
        "plans": tally["plans"],
        "invariants": [dict(tally["invariants"][key], id=key, text=label, first_cases=failing[key][:EXAMPLES])
                       for key, label in INVARIANTS],
        "edits": [dict(row, field=field) for field, row in sorted(tally["edits"].items())],
        "policies": [dict(tally["policies"][key], policy=key, label=label) for key, label in POLICIES],
        "beyond_the_five": {"unsourced_witness": tally["unsourced_witness"], "follow_up": tally["follow_up"]},
        "does_not_cover": DOES_NOT_COVER,
    }
    return result, failing


def build(p: dict = None) -> dict:
    """The whole stored result."""
    return run(dict(PARAMETERS) if p is None else p)[0]


def broken(result: dict) -> list:
    problems = ["(%s) %s: %d" % (row["id"], row["text"], row["count"]) for row in result["invariants"] if row["count"]]
    if result["cases"]["rejected"] or not result["cases"]["accepted"]:
        problems.append("the generator did not produce a valid case for every draw")
    if result["parameters"] == PARAMETERS and any(not row["examined"] for row in result["invariants"]):
        problems.append("the release run did not exercise every declared invariant")
    stress = result["beyond_the_five"]["unsourced_witness"]
    if stress["chosen_pilots_telling_a_pair_apart_only_with_one"] or stress["wrong_definite_calls_from_that_input"]:
        problems.append("a chosen pilot depended on an unsubstantiated witness")
    if next(row for row in result["policies"] if row["policy"] == "taos")["spend_over_budget"]:
        problems.append("a chosen pilot exceeded its case budget")
    follow = result["beyond_the_five"]["follow_up"]
    if follow["decided_on_the_same_case"] != follow["named"] or follow["wrong_with_the_first_observations_added"]:
        problems.append("a named next test failed to settle the case it was recommended for")
    return problems


def verify_record(result: dict) -> None:
    if result.get("parameters") != PARAMETERS or result.get("engine") != pilot.ENGINE:
        raise ValueError("the saved pilot study has different parameters or engine")
    problems = broken(result)
    if problems:
        raise ValueError(", ".join(problems))


def rebuild(p: dict, number: int) -> tuple:
    for n, case, hidden, rng in cases(dict(p, cases=number)):
        if n == number:
            return case, hidden
    raise ValueError("no case %d" % number)


def shrink(case: dict, hidden: dict, key: str) -> dict:
    """Remove pilots, earlier results, observations, probes, explanations and regions one at a time while the case
    stays valid and still breaks the same invariant."""
    def still(candidate):
        try:
            return calls(candidate, hidden)["found"][key][0] > 0
        except TaosError:
            return False

    def variants(c):
        for i in range(len(c["pilots"])):
            yield dict(c, pilots=c["pilots"][:i] + c["pilots"][i + 1:])
        for i in range(len(c["prior_results"])):
            yield dict(c, prior_results=c["prior_results"][:i] + c["prior_results"][i + 1:])
        for name in sorted(c["observed"]):
            yield dict(c, observed={k: v for k, v in c["observed"].items() if k != name})
        for probe in c["probes"]:
            name = probe["id"]
            pilots = [dict(row, probes=[m for m in row["probes"] if m != name]) for row in c["pilots"]]
            yield dict(c, probes=[row for row in c["probes"] if row["id"] != name],
                       pilots=[row for row in pilots if row["probes"]],
                       observed={k: v for k, v in c["observed"].items() if k != name})
        for row in c["hypotheses"]:
            name = row["id"]
            if name == hidden["truth"]:
                continue
            probes = [dict(probe, predict={k: v for k, v in probe["predict"].items() if k != name})
                      for probe in c["probes"]]
            results = [dict(item, holds_under=[h for h in item["holds_under"] if h != name])
                       for item in c["prior_results"]]
            yield dict(c, hypotheses=[h for h in c["hypotheses"] if h["id"] != name], probes=probes,
                       prior_results=results)
        for region in c["change"]["regions"]:
            name = region["id"]
            probes = [{k: v for k, v in probe.items() if not (k == "region" and v == name)} for probe in c["probes"]]
            change = dict(c["change"], regions=[r for r in c["change"]["regions"] if r["id"] != name])
            yield dict(c, change=change, probes=probes)

    current = copy.deepcopy(case)
    progress = True
    while progress:
        progress = False
        for candidate in variants(current):
            if still(candidate):
                current, progress = copy.deepcopy(candidate), True
                break
    return current


def save_violations(p: dict, failing: dict, folder: Path) -> list:
    """Write the seed and a minimal failing case for the first case that broke each invariant."""
    written = []
    for key, numbers in failing.items():
        if not numbers:
            continue
        number = numbers[0]
        case, hidden = rebuild(p, number)
        small = shrink(case, hidden, key) if key in ("a", "b", "c") else case
        index = pilot.check_case(small)
        report = pilot.plan(small)
        reads = {chosen: pilot.read(small, chosen, returns(index, chosen, hidden["world"]))
                 for chosen in index["pilots"]}
        record = {"invariant": key, "text": dict(INVARIANTS)[key], "seed": p["seed"], "case_number": number,
                  "rebuild": "python3 evals/hpc_pilot_simulation.py --case %d" % number,
                  "hidden_truth": hidden["truth"],
                  "values_the_truth_produces": {k: v for k, v in hidden["world"].items()
                                                if k in index["probes"]},
                  "plan": {k: report[k] for k in ("state", "live", "choice", "reason")},
                  "truthful_reads": {k: {f: r[f] for f in ("state", "hypothesis", "standing", "reason")}
                                     for k, r in reads.items()},
                  "minimal_case": small, "original_case": case}
        path = folder / ("%s-case-%d.json" % (key, number))
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(path)
    return written


def table(result: dict) -> str:
    cases_row, plans = result["cases"], result["plans"]
    lines = [
        "%s random cases from seed %d, %d refused by the rules' own validation"
        % (format(cases_row["accepted"], ","), result["parameters"]["seed"], cases_row["rejected"]),
        "plans: %s choose a pilot, %s name one explanation, %s make no call"
        % tuple(format(plans[s], ",") for s in ("pilot", "single", "no_call")),
        "",
        "%-66s%8s%10s" % ("must be zero", "found", "examined"),
    ]
    for row in result["invariants"]:
        lines.append("%-66s%8s%10s" % ("(%s) %s" % (row["id"], row["text"]), format(row["count"], ","),
                                       format(row["examined"], ",")))
    lines += ["", "%-46s%8s%8s%10s%10s%13s" % ("way of acting", "wrong", "right", "no call", "spend", "over budget")]
    for row in result["policies"]:
        lines.append("%-46s%8s%8s%10s%10s%13s" % (row["label"], format(row["wrong_conclusions"], ","),
                                                   format(row["right_conclusions"], ","),
                                                   format(row["no_conclusion"], ","), format(row["spend"], ","),
                                                   format(row["spend_over_budget"], ",")))
    lines.append("spend is in %s, summed over cases" % result["units"])
    stress, follow = result["beyond_the_five"]["unsourced_witness"], result["beyond_the_five"]["follow_up"]
    lines += [
        "",
        "beyond the five counts",
        "  witness without a source: %d chosen pilots tell a pair apart only with one; %d read one whose input lacks "
        "the claimed content; %d of those then decide a wrong explanation"
        % (stress["chosen_pilots_telling_a_pair_apart_only_with_one"],
           stress["chosen_pilots_reading_one_whose_input_lacks_the_claimed_content"],
           stress["wrong_definite_calls_from_that_input"]),
        "  next step: %d open receipts name a pilot that can settle it; %d of those decide when read on the same "
        "case, %d once the first pilot's observations are added (%d of these wrongly)"
        % (follow["named"], follow["decided_on_the_same_case"], follow["decided_with_the_first_observations_added"],
           follow["wrong_with_the_first_observations_added"]),
    ]
    return "\n".join(lines)


def main(argv: list = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="store the result")
    parser.add_argument("--verify", action="store_true", help="recompute, compare with the stored result, and require "
                                                                "the five counts to be zero")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--cases", type=int, default=PARAMETERS["cases"], help="number of cases (default %(default)s)")
    parser.add_argument("--seed", type=int, default=PARAMETERS["seed"], help="seed (default %(default)s)")
    parser.add_argument("--result", type=Path, default=RESULT, help="the stored result (default results/%s)" % RESULT.name)
    parser.add_argument("--case", type=int, help="print one case and its hidden truth, rebuilt from the seed")
    parser.add_argument("--save-violations", type=Path, metavar="FOLDER",
                        help="write the seed and a minimal failing case for each broken invariant")
    args = parser.parse_args(argv)
    if args.cases < 1:
        parser.error("--cases must be at least 1")
    p = dict(PARAMETERS, cases=args.cases, seed=args.seed)
    if args.case is not None:
        case, hidden = rebuild(p, args.case)
        print(json.dumps({"case": case, "hidden": hidden}, indent=2, sort_keys=True, ensure_ascii=False))
        return 0
    result, failing = run(p)
    text_out = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    problems = broken(result)
    if args.save_violations:
        for path in save_violations(p, failing, args.save_violations):
            print("wrote " + str(path))
    if args.write:
        if problems:
            print("Cannot replace the recorded study: " + ", ".join(problems), file=sys.stderr)
            return 1
        args.result.parent.mkdir(parents=True, exist_ok=True)
        args.result.write_text(text_out, encoding="utf-8")
        print("wrote " + args.result.name)
    elif args.verify:
        if not args.result.exists():
            print("no stored result: run with --write first", file=sys.stderr)
            return 1
        if json.loads(args.result.read_text(encoding="utf-8")) != result:
            print("the stored result differs from this run", file=sys.stderr)
            return 1
        print("hpc pilot simulation reproduced: %s cases, seed %d" % (format(result["cases"]["accepted"], ","), p["seed"]))
    else:
        print(text_out if args.json else table(result), end="" if args.json else "\n")
    for line in problems:
        print("must be zero: " + line, file=sys.stderr)
    return 1 if problems and (args.verify or args.write) else 0


if __name__ == "__main__":
    sys.exit(main())
