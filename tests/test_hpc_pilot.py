"""Walk the pilot decision as the people who meet it: a first-time reader, an operator, a reviewer, another lab."""
import copy
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

from taos_core import hpc_pilot as pilot
from taos_core.util import TaosError

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "examples/hpc/pilot"


def load(name):
    return pilot.read_json(CASES / f"{name}.json", "case")


def overlapping():
    """Two explanations whose predictions for the witness one value can meet: its earlier value is also more than zero."""
    return {
        "format": "taos.hpc.pilot.v1", "id": "overlapping-predictions", "revision": "1",
        "title": "Two predictions one value can meet", "question": "Which explanation is true?",
        "units": "worker-minutes", "budget": 50, "pilots": [],
        "change": {"summary": "A synthetic change.", "regions": [{"id": "r1", "label": "Region one"}],
                   "basis": {"recipe": "recipe-a", "settings": "settings-a", "check": "check-a"}},
        "hypotheses": [{"id": "h0", "label": "Explanation A", "action": "Act on A."},
                       {"id": "h1", "label": "Explanation B", "action": "Act on B."}],
        "probes": [
            {"id": "control", "label": "Control", "kind": "control", "cost": 1, "reference": 3,
             "predict": {"h0": "same", "h1": "same"}},
            {"id": "w", "label": "Witness", "kind": "witness", "cost": 1, "reference": 37, "region": "r1",
             "source": "an independent log", "predict": {"h0": "positive", "h1": "same"}},
            {"id": "o", "label": "Observation", "kind": "observation", "cost": 1,
             "predict": {"h0": "zero", "h1": "positive"}}],
        "prior_results": [{"id": "earlier", "label": "A result only B keeps", "holds_under": ["h1"]}],
    }


def seeded(rng):
    """A small synthetic case with random predictions, so that overlapping predictions turn up often."""
    names = ["h0", "h1", "h2"][:rng.choice((2, 2, 3))]
    probes = [{"id": "control", "label": "Control", "kind": "control", "cost": 1, "reference": rng.choice((0, 3, 9)),
               "predict": {name: "same" for name in names}}]
    for number in range(rng.choice((2, 3, 4))):
        probe = {"id": f"p{number}", "label": f"Probe {number}", "cost": rng.choice((1, 2, 3)),
                 "kind": "witness" if number == 0 else rng.choice(("witness", "observation")),
                 "reference": rng.choice((0, 4, 37)),
                 "predict": {name: rng.choice(("same", "zero", "positive")) for name in names}}
        if probe["kind"] == "witness":
            probe.update(region="r1", source="an independent log")
        probes.append(probe)
    return dict(overlapping(), id="seeded", probes=probes,
                hypotheses=[{"id": name, "label": "Explanation " + name, "action": "Act on " + name + "."} for name in names],
                prior_results=[{"id": "earlier", "label": "An earlier result", "holds_under": [names[-1]]}])


def a_return(probe, outcome, rng):
    """One value the prediction allows. More than zero is sometimes the earlier value itself."""
    if outcome == "same":
        return probe["reference"]
    return 0 if outcome == "zero" else rng.choice([1, 5] + ([probe["reference"]] if probe["reference"] else []))


def world(case, name, chosen):
    members = pilot.check_case(case)["pilots"][chosen]["probes"]
    return {key: value for key, value in case["worlds"][name]["observations"].items() if key in members}


class FirstReaderOffline(unittest.TestCase):
    """A scientist arrives from GitHub with a clean checkout and no account, network or cluster."""

    def setUp(self):
        self.case = load("range-change")
        self.plan = pilot.plan(self.case)

    def test_two_explanations_fit_six_clean_jobs_and_zero_new_counts(self):
        self.assertEqual(self.plan["live"], ["stale", "null"])
        self.assertEqual(self.plan["ruled_out"], ["effect"])

    def test_a_reference_from_a_different_build_cannot_decide_the_production_result(self):
        self.case["observed"]["witness-other-build"] = 37
        report = pilot.plan(self.case)
        self.assertEqual((report["live"], report["choice"]), (["stale", "null"], "both-witnesses"))
        self.assertEqual(report["unused_evidence"], {"witness-other-build": "Different recipe from the batch."})
        receipt = pilot.read(self.case, report["choice"], world(self.case, "stale", report["choice"]))
        self.assertEqual((receipt["state"], receipt["hypothesis"]), ("decided", "stale"))
        self.assertEqual(receipt["unused_evidence"], report["unused_evidence"])
        self.assertEqual(pilot.verify(receipt, self.case)["status"], "reproduced")

    def test_the_plan_keeps_the_control_and_takes_a_witness_from_the_changed_range(self):
        chosen = pilot.check_case(self.case)["pilots"][self.plan["choice"]]
        kinds = [pilot.check_case(self.case)["probes"][name]["kind"] for name in chosen["probes"]]
        self.assertEqual(sorted(kinds), ["control", "witness", "witness"])
        self.assertEqual(self.plan["state"], "pilot")

    def test_a_second_checkout_reproduces_the_receipt_without_the_first(self):
        receipts = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                for name in ("taos", "taos_core", "examples"):
                    source = REPO / name
                    (shutil.copytree if source.is_dir() else shutil.copy2)(
                        str(source), str(Path(tmp) / name),
                        **({"ignore": shutil.ignore_patterns("__pycache__")} if source.is_dir() else {}))
                out = subprocess.check_output(
                    [sys.executable, "taos", "hpc", "pilot", "read", "examples/hpc/pilot/range-change.json",
                     "--world", "stale", "--json"], cwd=tmp, text=True)
                receipts.append(json.loads(out))
        self.assertEqual(receipts[0], receipts[1])
        self.assertEqual(receipts[0]["state"], "decided")
        self.assertEqual(receipts[0]["receipt_sha256"], pilot.digest(
            {key: value for key, value in receipts[0].items() if key != "receipt_sha256"}))

    def test_the_readme_quotes_the_receipt_this_checkout_prints(self):
        receipt = pilot.read(self.case, self.plan["choice"], world(self.case, "stale", self.plan["choice"]))
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        self.assertIn("./taos hpc pilot read examples/hpc/pilot/range-change.json --world stale", readme)
        self.assertIn("```text\n" + pilot.receipt_text(self.case, receipt) + "\n```", readme)
        policy = (REPO / "policies/HPC.md").read_text(encoding="utf-8")
        self.assertIn("(policies/HPC.md#decide-before-a-rerun)", readme)
        self.assertIn("\n## Decide before a rerun\n", policy)


class OperatorWithSixGreenJobs(unittest.TestCase):
    def setUp(self):
        self.case = load("range-change")
        self.rows = {row["id"]: row for row in pilot.plan(self.case)["pilots"]}

    def test_repeating_the_batch_cannot_tell_the_explanations_apart(self):
        row = self.rows["rerun-six"]
        self.assertFalse(row["settles"])
        self.assertEqual(row["open_pairs"], [["stale", "null"]])

    def test_the_cheaper_of_two_settling_pilots_is_chosen(self):
        self.assertTrue(self.rows["both-witnesses"]["settles"] and self.rows["witnesses-and-production"]["settles"])
        self.assertLess(self.rows["both-witnesses"]["cost"], self.rows["witnesses-and-production"]["cost"])
        self.assertEqual(pilot.plan(self.case)["choice"], "both-witnesses")

    def test_cheaper_pilots_are_refused_for_a_named_reason(self):
        self.assertIn("70–80", self.rows["one-witness"]["gap"])
        self.assertIn("no control", self.rows["no-control"]["gap"])
        self.assertIn("different recipe", self.rows["developer-build"]["gap"])
        for name in ("one-witness", "no-control", "developer-build"):
            self.assertFalse(self.rows[name]["settles"])

    def test_a_budget_below_every_settling_pilot_is_a_no_call_with_the_next_observation(self):
        self.case["budget"] = 13
        report = pilot.plan(self.case)
        self.assertEqual((report["state"], report["choice"], report["seal"]), ("no_call", None, None))
        self.assertIn(self.case["needs"], report["reason"])

    def test_nothing_is_submitted(self):
        source = (REPO / "taos_core/hpc_pilot.py").read_text(encoding="utf-8")
        for word in ("subprocess", "socket", "urllib", "http", "os.system"):
            self.assertNotIn(word, source)


class LegitimateZero(unittest.TestCase):
    def setUp(self):
        self.case = load("range-change")
        self.choice = pilot.plan(self.case)["choice"]

    def read(self, name):
        return pilot.read(self.case, self.choice, world(self.case, name, self.choice))

    def test_a_real_null_and_a_stale_recipe_reach_different_conclusions(self):
        stale, null = self.read("stale"), self.read("true-null")
        self.assertEqual((stale["state"], stale["hypothesis"]), ("decided", "stale"))
        self.assertEqual((null["state"], null["hypothesis"]), ("decided", "null"))
        self.assertEqual({row["id"]: row["action"] for row in stale["reuse"]},
                         {"original-range": "reuse", "added-range-zeros": "rerun"})
        self.assertEqual({row["id"]: row["action"] for row in null["reuse"]},
                         {"original-range": "reuse", "added-range-zeros": "reuse"})
        self.assertEqual(stale["observations"]["control"], null["observations"]["control"])

    def test_each_decision_names_the_observation_that_would_reverse_it(self):
        self.assertEqual(self.read("stale")["reversal"], [
            {"probe": "witness-60-70", "outcome": "same", "hypothesis": "null"},
            {"probe": "witness-70-80", "outcome": "same", "hypothesis": "null"}])
        self.assertEqual([row["outcome"] for row in self.read("true-null")["reversal"]], ["zero", "zero"])

    def test_without_the_independent_record_no_definite_conclusion_is_possible(self):
        for probe in self.case["probes"]:
            probe.pop("source", None)
        report = pilot.plan(self.case)
        self.assertEqual(report["state"], "no_call")
        receipt = pilot.read(self.case, self.choice, world(self.case, "true-null", self.choice))
        self.assertEqual((receipt["state"], receipt["hypothesis"]), ("open", None))
        self.assertEqual(receipt["reuse"], report["ledger"])               # the test added nothing to what was known

    def test_a_reversal_is_the_joint_return_and_one_changed_observation_alone_is_a_no_call(self):
        stale = self.read("stale")
        self.assertEqual({row["hypothesis"] for row in stale["reversal"]}, {"null"})
        text = pilot.receipt_text(self.case, stale)
        self.assertIn("All of these together would point to", text)
        self.assertIn("One of them alone would not. A mixed return is read on its own.", text)
        returns = {(37, 0): "no_call", (0, 41): "no_call", (37, 41): "decided", (0, 0): "decided"}
        for (low, high), state in returns.items():
            receipt = pilot.read(self.case, self.choice, {"control": 82, "witness-60-70": low, "witness-70-80": high})
            self.assertEqual(((low, high), receipt["state"]), ((low, high), state))
        both = pilot.read(self.case, self.choice, {"control": 82, "witness-60-70": 37, "witness-70-80": 41})
        self.assertEqual(both["hypothesis"], "null")

    def test_a_moved_control_or_a_partial_effect_is_a_no_call(self):
        moved, half = self.read("control-moved"), self.read("half-widened")
        self.assertEqual((moved["state"], half["state"]), ("no_call", "no_call"))
        self.assertIn("moved from 82 to 71", moved["reason"])
        self.assertEqual(moved["standing"], [])
        self.assertTrue(all(row["action"] == "check" for row in moved["reuse"] + half["reuse"]))

    def test_a_control_is_a_quantity_every_explanation_expects_unchanged(self):
        """Found by an independent check: a control predicted only as positive let a moved control pass."""
        control = next(probe for probe in self.case["probes"] if probe["id"] == "control")
        for name in control["predict"]:
            control["predict"][name] = "positive"
        with self.assertRaisesRegex(TaosError, "every explanation expects to stay"):
            pilot.plan(self.case)

    def test_a_pilot_that_leaves_a_range_unwitnessed_says_where_the_evidence_runs_out(self):
        receipt = pilot.read(self.case, "one-witness", world(self.case, "true-null", "one-witness"))
        self.assertEqual((receipt["state"], receipt["uncovered"]), ("open", ["added-70-80"]))
        self.assertIn("One production file and both reference ranges", receipt["next"])


class InterruptedOperator(unittest.TestCase):
    def setUp(self):
        self.case = load("range-change")
        self.plan = pilot.plan(self.case)

    def test_partial_returns_stay_open_and_keep_what_is_known(self):
        receipt = pilot.read(self.case, self.plan["choice"], {"control": 82}, self.plan["seal"])
        self.assertEqual((receipt["state"], receipt["missing"]), ("open", ["witness-60-70", "witness-70-80"]))
        self.assertEqual(receipt["standing"], ["stale", "null"])
        later = pilot.read(self.case, self.plan["choice"], world(self.case, "stale", self.plan["choice"]), self.plan["seal"])
        self.assertEqual((later["state"], later["seal"]), ("decided", self.plan["seal"]))

    def test_predictions_changed_after_the_seal_are_refused(self):
        edited = copy.deepcopy(self.case)
        edited["probes"][3]["predict"]["stale"] = "positive"
        with self.assertRaisesRegex(TaosError, "sealed before the run"):
            pilot.read(edited, self.plan["choice"], world(edited, "stale", self.plan["choice"]), self.plan["seal"])

    def test_an_unknown_is_never_written_as_a_zero(self):
        for bad in (None, -1, 1.0, "0", True):
            with self.assertRaisesRegex(TaosError, "unknown stays absent"):
                pilot.read(self.case, self.plan["choice"], {"control": bad})
        with self.assertRaisesRegex(TaosError, "unknown probe"):
            pilot.read(self.case, self.plan["choice"], {"batch-added": 0})


class IndependentReviewer(unittest.TestCase):
    def setUp(self):
        self.case = load("range-change")
        self.choice = pilot.plan(self.case)["choice"]
        self.receipt = pilot.read(self.case, self.choice, world(self.case, "stale", self.choice))

    def test_the_same_case_and_observations_reproduce(self):
        report = pilot.verify(json.loads(json.dumps(self.receipt)), load("range-change"))
        self.assertEqual(report["status"], "reproduced")
        self.assertEqual(report["current"], self.receipt)

    def test_a_changed_input_check_or_prediction_cannot_reuse_the_old_pass(self):
        edits = (lambda c: c["probes"][3].update(reference=38),
                 lambda c: c["change"]["basis"].update(check="count-records-per-range-v2"),
                 lambda c: c["change"]["basis"].update(recipe="survey-summary-v3"),
                 lambda c: c.update(revision="2"),
                 lambda c: c["probes"][3]["predict"].update(null="zero"))
        for edit in edits:
            changed = copy.deepcopy(self.case)
            edit(changed)
            report = pilot.verify(self.receipt, changed)
            self.assertEqual(report["status"], "changed")
            self.assertEqual(report["recorded"], {"state": "decided", "hypothesis": "stale"})

    def test_an_edited_observation_or_conclusion_is_detected(self):
        for key, value in (("observations", {"control": 82, "witness-60-70": 37, "witness-70-80": 41}),
                           ("hypothesis", "null"), ("state", "open"), ("reuse", [])):
            forged = dict(copy.deepcopy(self.receipt), **{key: value})
            self.assertEqual(pilot.verify(forged, self.case)["status"], "altered")
        resealed = dict(self.receipt, hypothesis="null")
        resealed["receipt_sha256"] = pilot.digest({k: v for k, v in resealed.items() if k != "receipt_sha256"})
        self.assertEqual(pilot.verify(resealed, self.case)["status"], "altered")

    def test_unknown_versions_and_malformed_files_fail_with_an_action(self):
        self.assertEqual(pilot.verify(dict(self.receipt, engine="taos.hpc.pilot.engine.v9"), self.case)["status"], "unreadable")
        for key, value in (("pilot", ["both-witnesses"]), ("pilot", None), ("observations", [1, 2]), ("observations", None)):
            forged = dict(self.receipt, **{key: value})
            forged["receipt_sha256"] = pilot.digest({k: v for k, v in forged.items() if k != "receipt_sha256"})
            self.assertEqual(pilot.verify(forged, self.case)["status"], "unreadable", key)
        with self.assertRaisesRegex(TaosError, "Unknown pilot"):
            pilot.read(self.case, ["both-witnesses"], {})
        for bad in (None, [], {"format": "something-else"}, "text"):
            report = pilot.verify(bad, self.case)
            self.assertEqual(report["status"], "unreadable")
            self.assertTrue(report["message"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            for text in ('{"format": "taos.hpc.pilot.v1", "id": 1}', '{"a": 1, "a": 2}', '{"budget": NaN}', "not json"):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(TaosError):
                    pilot.plan(pilot.read_json(path, "case"))

    def test_the_observations_option_explains_that_it_wants_a_saved_file(self):
        base = [sys.executable, str(REPO / "taos"), "hpc", "pilot", "read", str(CASES / "range-change.json"), "--observed"]
        inline = subprocess.run(base + ['{"control": 82}'], capture_output=True, text=True)
        self.assertNotEqual(inline.returncode, 0)
        self.assertIn("path of a saved observations file", inline.stdout + inline.stderr)
        self.assertNotIn("Traceback", inline.stdout + inline.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "observed.json"
            saved.write_text('{"control": 82, "witness-60-70": 0, "witness-70-80": 0}', encoding="utf-8")
            done = subprocess.run(base + [str(saved)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("Decided", done.stdout)
            saved.write_text("[1, 2]", encoding="utf-8")
            listed = subprocess.run(base + [str(saved)], capture_output=True, text=True)
            self.assertIn("one JSON object", listed.stdout + listed.stderr)

    def test_the_command_line_round_trip_exits_nonzero_unless_reproduced(self):
        with tempfile.TemporaryDirectory() as tmp:
            saved = Path(tmp) / "receipt.json"
            saved.write_text(json.dumps(self.receipt), encoding="utf-8")
            base = [sys.executable, str(REPO / "taos"), "hpc", "pilot", "verify", str(saved), "--case"]
            good = subprocess.run(base + [str(CASES / "range-change.json")], capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn("Reproduced", good.stdout)
            other = subprocess.run(base + [str(CASES / "station-frost.json")], capture_output=True, text=True)
            self.assertEqual(other.returncode, 1)
            self.assertIn("The case changed", other.stdout)


class AnotherLab(unittest.TestCase):
    """The same file format carries a second field, and one case a cheap pilot cannot settle."""

    def test_the_station_case_decides_through_the_same_rules(self):
        case = load("station-frost")
        report = pilot.plan(case)
        self.assertEqual((report["state"], report["choice"], report["live"]), ("pilot", "mountain-station", ["stale", "null"]))
        stale = pilot.read(case, report["choice"], world(case, "stale", report["choice"]))
        null = pilot.read(case, report["choice"], world(case, "true-null", report["choice"]))
        self.assertEqual((stale["hypothesis"], null["hypothesis"]), ("stale", "null"))
        self.assertEqual([row["action"] for row in stale["reuse"]], ["reuse", "rerun"])

    def test_the_microscopy_case_has_no_pilot_that_settles_it_within_budget(self):
        case = load("dim-cells")
        report = pilot.plan(case)
        self.assertEqual((report["state"], report["choice"]), ("no_call", None))
        self.assertIn("expert-counted slide", report["reason"])
        cheap = pilot.read(case, "darkened-copy", world(case, "true-null", "darkened-copy"))
        self.assertEqual((cheap["state"], cheap["hypothesis"], cheap["admissible"]), ("open", None, False))
        self.assertIn("No pilot on offer settles it", cheap["next"])
        case["budget"] = 90
        self.assertEqual(pilot.plan(case)["choice"], "expert-slide")

    def test_every_shipped_case_is_read_by_one_format_and_every_world_gets_a_reading(self):
        files = sorted(CASES.glob("*.json"))
        self.assertGreaterEqual(len(files), 3)
        for path in files:
            case = pilot.read_json(path, "case")
            self.assertEqual(case["format"], pilot.CASE)
            index = pilot.check_case(case)
            for name in case["worlds"]:
                for chosen in index["pilots"]:
                    receipt = pilot.read(case, chosen, world(case, name, chosen))
                    self.assertIn(receipt["state"], ("decided", "open", "no_call"))
                    self.assertEqual(receipt["state"] == "decided", receipt["hypothesis"] is not None)
                    if receipt["state"] == "decided":
                        self.assertTrue(receipt["admissible"] and not receipt["uncovered"] and not receipt["missing"])
                        self.assertEqual(receipt["standing"], [receipt["hypothesis"]])
                    self.assertEqual(pilot.verify(receipt, case)["status"], "reproduced")


class Rules(unittest.TestCase):
    def test_predictions_separate_only_when_no_single_observation_fits_both(self):
        """Found by an independent check: an earlier value of 7 is also more than zero."""
        table = {("same", "positive", 7): False, ("same", "positive", 0): True, ("same", "zero", 0): False,
                 ("same", "zero", 7): True, ("zero", "positive", None): True, ("any", "zero", None): False,
                 ("positive", "positive", None): False, ("same", "same", 7): False}
        for (first, second, reference), expected in table.items():
            self.assertEqual(pilot.exclusive(first, second, reference), expected, (first, second, reference))
            self.assertEqual(pilot.exclusive(second, first, reference), expected)
            for value in range(0, 9):
                both = pilot.fits(first, value, reference) and pilot.fits(second, value, reference)
                self.assertFalse(both and expected, (first, second, reference, value))
        case = load("station-frost")
        witness = next(probe for probe in case["probes"] if probe["id"] == "witness-frost")
        witness["predict"]["stale"] = "positive"
        report = pilot.plan(case)
        self.assertEqual((report["state"], report["choice"]), ("no_call", None))
        receipt = pilot.read(case, "mountain-station", {"control": 696, "witness-frost": 12})
        self.assertEqual((receipt["state"], receipt["standing"], receipt["reversal"]), ("open", ["stale", "null"], []))


    def test_the_choice_never_depends_on_the_order_pilots_are_listed(self):
        case = load("range-change")
        case["pilots"].reverse()
        self.assertEqual(pilot.plan(case)["choice"], "both-witnesses")

    def test_one_or_no_explanation_left_needs_no_pilot(self):
        case = load("range-change")
        case["observed"]["batch-added"] = 5
        report = pilot.plan(case)
        self.assertEqual((report["state"], report["live"], report["choice"]), ("single", ["effect"], None))
        case["observed"]["batch-original"] = 479
        self.assertEqual(pilot.plan(case)["state"], "no_call")

    def test_a_case_the_rules_cannot_read_exactly_is_refused_with_the_missing_piece(self):
        for edit, message in ((lambda c: c["probes"][2].pop("reference"), "Record that value"),
                              (lambda c: c["probes"][2]["predict"].pop("null"), "one prediction for each explanation"),
                              (lambda c: c["pilots"][0].update(cost=1.5), r"whole number.*pilots\[0\]\.cost"),
                              (lambda c: c["pilots"][0].pop("cost"), "whole-number cost"),
                              (lambda c: c["pilots"][0].update(probes=["missing"]), "distinct known probes"),
                              (lambda c: c["pilots"][0].update(probes=[["control"]]), "named by its id as text"),
                              (lambda c: c["probes"][3].update(region=["low"]), "id of one changed region"),
                              (lambda c: c["prior_results"][0].update(holds_under=[["null"]]), "still holds"),
                              (lambda c: c.update(budget=-1), r"whole number.*case\.budget"),
                              (lambda c: c.pop("budget"), "whole-number budget"),
                              (lambda c: c["hypotheses"].pop(), "one prediction for each explanation"),
                              (lambda c: c["worlds"]["stale"]["observations"].update(control=-3), "whole number")):
            case = load("range-change")
            edit(case)
            with self.assertRaisesRegex(TaosError, message):
                pilot.plan(case)


class ComposedTest(unittest.TestCase):
    """A scientist lists what could be observed and what each costs. The tool composes the least expensive test."""

    def setUp(self):
        self.case = load("range-change")
        self.case["pilots"] = []
        self.plan = pilot.plan(self.case)

    def test_the_least_expensive_settling_test_is_composed_without_any_offered_pilot(self):
        made = self.plan["design"]
        self.assertEqual((self.plan["state"], self.plan["choice"]), ("pilot", "designed"))
        self.assertEqual((made["probes"], made["cost"]), (["control", "witness-60-70", "witness-70-80"], 14))
        self.assertTrue(made["within_budget"])

    def test_the_lower_bound_is_three_requirements_a_person_can_add_up(self):
        made = self.plan["design"]
        self.assertEqual([(row["kind"], row["least"]) for row in made["bound"]],
                         [("region", 5), ("region", 5), ("control", 4)])
        self.assertTrue(made["tight"])
        self.assertEqual(made["bound_total"], made["cost"])
        self.assertIn("Nothing under 14 worker-minutes can settle it.", made["proof"])

    def test_every_cheaper_combination_was_checked_and_none_settles(self):
        made = self.plan["design"]
        index = pilot.check_case(self.case)
        priced = [row for row in self.case["probes"] if row["id"] != "witness-other-build"]
        self.assertEqual(made["checked"], 2 ** len(priced) - 1)
        cheaper = 0
        for mask in range(1, 2 ** len(priced)):
            members = [row["id"] for place, row in enumerate(priced) if mask >> place & 1]
            cost = sum(index["probes"][name]["cost"] for name in members)
            row = pilot.assess(self.case, index, {"id": "x", "probes": members, "cost": cost}, self.plan["live"])
            if cost < made["cost"]:
                cheaper += 1
                self.assertFalse(row["settles"], members)
        self.assertEqual(cheaper, made["cheaper"])

    def test_a_composed_test_reads_into_a_receipt_that_replays(self):
        returned = {"control": 82, "witness-60-70": 0, "witness-70-80": 0}
        receipt = pilot.read(self.case, "designed", returned, self.plan["seal"])
        self.assertEqual((receipt["state"], receipt["hypothesis"], receipt["pilot"]), ("decided", "stale", "designed"))
        self.assertEqual(pilot.verify(receipt, self.case)["status"], "reproduced")
        self.assertIn("composed from", pilot.receipt_text(self.case, receipt))

    def test_an_offered_pilot_that_costs_no_more_is_kept(self):
        plan = pilot.plan(load("range-change"))
        self.assertEqual(plan["choice"], "both-witnesses")
        self.assertEqual(plan["design"]["cost"], 14)

    def test_a_launch_cost_is_part_of_the_cost_and_of_the_bound(self):
        self.case["launch"] = 3
        made = pilot.plan(self.case)["design"]
        self.assertEqual((made["cost"], made["bound_total"], made["tight"]), (17, 17, True))

    def test_over_budget_the_exact_least_cost_is_stated_and_no_test_is_chosen(self):
        self.case["budget"] = 13
        plan = pilot.plan(self.case)
        self.assertEqual((plan["state"], plan["choice"]), ("no_call", None))
        self.assertIn("costs 14 worker-minutes. The budget is 13.", plan["reason"])

    def test_the_pair_nothing_can_separate_is_named(self):
        for row in self.case["probes"]:
            if row["kind"] == "witness":
                row["predict"]["null"] = "zero"
        plan = pilot.plan(self.case)
        self.assertEqual(plan["state"], "no_call")
        self.assertEqual([row["kind"] for row in plan["design"]["missing"]], ["pair"])
        self.assertIn("Nothing you can run tells", plan["reason"])

    def test_an_observation_on_another_build_is_never_composed_in(self):
        for row in self.case["probes"]:
            if row["id"] == "witness-60-70":
                row["cost"] = 500
        made = pilot.plan(dict(self.case, budget=1000))["design"]
        self.assertNotIn("witness-other-build", made["probes"])
        self.assertIn("witness-60-70", made["probes"])

    def test_when_the_bound_falls_short_the_search_says_so(self):
        case = load("range-change")
        case["pilots"], case["change"]["regions"] = [], case["change"]["regions"][:1]
        case["hypotheses"].append({"id": "third", "label": "A third explanation", "action": "Look again."})
        case["probes"] = [row for row in case["probes"] if row["id"] in ("control", "witness-60-70")]
        for row in case["probes"]:
            row["predict"]["third"] = "same"
        for name, cost, predict in (("a", 3, {"effect": "zero", "stale": "zero", "null": "positive", "third": "positive"}),
                                    ("b", 3, {"effect": "zero", "stale": "positive", "null": "zero", "third": "positive"}),
                                    ("c", 3, {"effect": "zero", "stale": "positive", "null": "positive", "third": "zero"})):
            case["probes"].append({"id": name, "label": "Extra " + name, "kind": "observation", "predict": predict, "cost": cost})
        case["observed"], case["prior_results"], case["worlds"] = {}, [], {}
        made = pilot.plan(case)["design"]
        self.assertFalse(made["tight"])
        self.assertLess(made["bound_total"], made["cost"])
        self.assertIn(f"All {made['checked']} combinations were checked", made["proof"])

    def test_a_reserved_id_and_a_bad_cost_are_refused(self):
        for change, words in ((lambda case: case["pilots"].append({"id": "designed", "label": "x", "probes": ["control"], "cost": 1}),
                               "is kept for the test composed"),
                              (lambda case: case["probes"][0].update(cost=1.5), "whole number"),
                              (lambda case: case.update(launch=-1), "whole number"),
                              (lambda case: [case.update(pilots=[]), [row.pop("cost") for row in case["probes"]]],
                               "List at least one pilot")):
            case = load("range-change")
            change(case)
            with self.assertRaises(TaosError) as caught:
                pilot.plan(case)
            self.assertIn(words, str(caught.exception))


class LedgerOverWhatStillStands(unittest.TestCase):
    """An earlier result is judged over every explanation still standing, not only once one is left."""

    def setUp(self):
        self.case = load("range-change")

    def test_before_any_test_a_result_every_explanation_keeps_already_holds(self):
        ledger = {row["id"]: row["action"] for row in pilot.plan(self.case)["ledger"]}
        self.assertEqual(ledger, {"original-range": "reuse", "added-range-zeros": "check"})
        self.assertIn("Whichever of these is true", pilot.plan_text(self.case, pilot.plan(self.case)))

    def test_a_result_no_standing_explanation_keeps_is_stale_while_the_question_is_open(self):
        self.case["prior_results"].append({"id": "effect-only", "label": "A result only the effect keeps",
                                           "holds_under": ["effect"]})
        ledger = {row["id"]: row["action"] for row in pilot.plan(self.case)["ledger"]}
        self.assertEqual(ledger["effect-only"], "rerun")

    def test_a_test_that_cannot_settle_adds_nothing_and_takes_nothing_away(self):
        before = pilot.plan(self.case)["ledger"]
        for name, returned in (("no-control", {"witness-60-70": 0, "witness-70-80": 0}),         # inadmissible
                               ("one-witness", {"control": 82, "witness-60-70": 0}),                # a range uncovered
                               ("both-witnesses", {"control": 82}),                                 # half returned
                               ("developer-build", {"control": 82, "witness-other-build": 37})):    # another recipe
            receipt = pilot.read(self.case, name, returned)
            self.assertEqual((name, receipt["state"], receipt["reuse"]), (name, "open", before))

    def test_a_valid_test_can_only_narrow_what_the_plan_already_said(self):
        order = {"check": 0, "reuse": 1, "rerun": 1}
        before = {row["id"]: row["action"] for row in pilot.plan(self.case)["ledger"]}
        for name in ("stale", "true-null"):
            after = pilot.read(self.case, "both-witnesses", world(self.case, name, "both-witnesses"))
            self.assertEqual(after["state"], "decided")
            for row in after["reuse"]:
                self.assertGreaterEqual(order[row["action"]], order[before[row["id"]]])
                if before[row["id"]] != "check":
                    self.assertEqual(row["action"], before[row["id"]])

    def test_when_nothing_fits_nothing_is_said(self):
        self.assertTrue(all(row["action"] == "check" for row in pilot.ledger(self.case, [])))

    def test_a_receipt_names_the_explanations_its_earlier_results_were_judged_over(self):
        live = pilot.plan(self.case)["live"]
        half = pilot.read(self.case, "both-witnesses", {"control": 82, "witness-60-70": 37})
        # The first witness alone already contradicts one explanation. The test is not whole, so nothing moves yet.
        self.assertEqual((half["state"], half["judged_over"]), ("open", live))
        self.assertEqual(len(half["standing"]), 1)
        self.assertEqual(half["reuse"], pilot.ledger(self.case, live))
        text = pilot.receipt_text(self.case, half)
        self.assertIn("Judged as before this test, over", text)
        self.assertIn("has fully returned", text)
        whole = pilot.read(self.case, "both-witnesses", world(self.case, "stale", "both-witnesses"))
        self.assertEqual((whole["state"], whole["judged_over"]), ("decided", whole["standing"]))
        self.assertNotIn("Judged as before", pilot.receipt_text(self.case, whole))
        moved = pilot.read(self.case, "both-witnesses", {"control": 81, "witness-60-70": 0, "witness-70-80": 0})
        self.assertEqual((moved["state"], moved["judged_over"]), ("no_call", []))
        self.assertIn("Nothing is said about them", pilot.receipt_text(self.case, moved))

    def test_the_same_number_counts_as_an_earlier_reading_and_not_as_half_a_test(self):
        """A reading listed in the case is part of the case, and the plan is made after it. The same number arriving
        as part of an unfinished test changes nothing yet."""
        half = pilot.read(self.case, "both-witnesses", {"control": 82, "witness-60-70": 37})
        self.assertEqual({row["id"]: row["action"] for row in half["reuse"]}["added-range-zeros"], "check")
        self.case["observed"] = dict(self.case.get("observed", {}), **{"witness-60-70": 37})
        after = pilot.plan(self.case)
        self.assertEqual(len(after["live"]), 1)
        self.assertNotEqual({row["id"]: row["action"] for row in after["ledger"]}["added-range-zeros"], "check")
        self.assertNotEqual(after["case"]["sha256"], half["case"]["sha256"])

    def test_the_plan_says_when_no_earlier_result_depends_on_the_answer(self):
        self.assertNotIn("No earlier result depends", pilot.plan_text(self.case, pilot.plan(self.case)))
        self.case["prior_results"] = [row for row in self.case["prior_results"] if row["id"] == "original-range"]
        report = pilot.plan(self.case)
        self.assertGreater(len(report["live"]), 1)
        self.assertIn("No earlier result depends on which of these is true", pilot.plan_text(self.case, report))


class WhatWouldReverseIt(unittest.TestCase):
    """The reversal toward another explanation is every returned value it does not predict, and nothing less."""

    def setUp(self):
        self.case = overlapping()

    def test_an_observation_both_predictions_could_meet_is_listed_when_its_value_meets_only_one(self):
        receipt = pilot.read(self.case, "designed", {"control": 3, "w": 1, "o": 0})
        self.assertEqual((receipt["state"], receipt["hypothesis"]), ("decided", "h0"))
        self.assertEqual({(row["probe"], row["outcome"], row["hypothesis"]) for row in receipt["reversal"]},
                         {("w", "same", "h1"), ("o", "positive", "h1")})
        text = pilot.receipt_text(self.case, receipt)
        self.assertIn("All of these together would point to “Explanation B”", text)
        self.assertIn("Witness returning 37, as before", text)

    def test_the_listed_returns_together_reverse_it_and_one_of_them_alone_does_not(self):
        both = pilot.read(self.case, "designed", {"control": 3, "w": 37, "o": 5})
        self.assertEqual((both["state"], both["hypothesis"]), ("decided", "h1"))
        for one in ({"control": 3, "w": 1, "o": 5}, {"control": 3, "w": 37, "o": 0}):
            self.assertNotEqual(pilot.read(self.case, "designed", one)["hypothesis"], "h1")

    def test_two_readings_of_one_observation_both_count(self):
        self.case["pilots"] = [{"id": "all", "label": "All three", "probes": ["control", "w", "o"], "cost": 3}]
        self.case["observed"] = {"w": 37}                 # both explanations allow the earlier reading
        self.assertEqual(len(pilot.plan(self.case)["live"]), 2)
        again = pilot.read(self.case, "all", {"control": 3, "w": 1, "o": 0})
        self.assertEqual((again["state"], again["hypothesis"]), ("decided", "h0"))    # A allows 37 and 1, B only 37
        self.case["observed"] = {"o": 0}                  # only A allows this one
        clash = pilot.read(self.case, "all", {"control": 3, "w": 1, "o": 5})
        self.assertEqual((clash["state"], clash["standing"]), ("no_call", []))         # nothing allows both 0 and 5

    def test_on_seeded_cases_the_listed_returns_are_exactly_what_has_to_change(self):
        rng, checked, overlapped = random.Random(744), 0, 0
        for _ in range(600):
            case = seeded(rng)
            plan = pilot.plan(case)
            if plan["choice"] != "designed":
                continue
            probes = pilot.check_case(case)["probes"]
            for truth in plan["live"]:
                returned = {name: a_return(probes[name], probes[name]["predict"][truth], rng) for name in plan["design"]["probes"]}
                receipt = pilot.read(case, "designed", returned)
                if receipt["state"] != "decided":
                    continue
                for other in plan["live"]:
                    if other == receipt["hypothesis"]:
                        continue
                    rows = [row for row in receipt["reversal"] if row["hypothesis"] == other]
                    self.assertTrue(rows, (case, returned))
                    changed = dict(returned)
                    for row in rows:
                        changed[row["probe"]] = a_return(probes[row["probe"]], row["outcome"], rng)
                    again = pilot.read(case, "designed", changed)
                    self.assertEqual((again["state"], again["hypothesis"]), ("decided", other), (case, returned, changed))
                    for row in rows:    # leave any one of them as it came back, and the other explanation does not fit
                        partly = dict(changed, **{row["probe"]: returned[row["probe"]]})
                        self.assertNotEqual(pilot.read(case, "designed", partly)["hypothesis"], other, (case, returned, partly))
                    checked += 1
                    overlapped += any(not pilot.exclusive(row["outcome"], probes[row["probe"]]["predict"][receipt["hypothesis"]],
                                                          probes[row["probe"]].get("reference")) for row in rows)
        self.assertGreater(checked, 200)
        self.assertGreater(overlapped, 20)     # the kind of row the first rule left out


if __name__ == "__main__":
    unittest.main()
