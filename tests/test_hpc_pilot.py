"""Walk the pilot decision as the people who meet it: a first-time reader, an operator, a reviewer, another lab."""
import copy
import json
from pathlib import Path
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
        self.assertTrue(all(row["action"] == "check" for row in receipt["reuse"]))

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


if __name__ == "__main__":
    unittest.main()
