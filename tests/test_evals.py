"""The evaluations are code too. A small run of each keeps them from rotting."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

from helpers import REPO


def load(name: str):
    spec = importlib.util.spec_from_file_location("evals_" + name, str(REPO / "evals" / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestEvals(unittest.TestCase):
    def test_the_reuse_predictions_hold_on_a_small_run(self) -> None:
        reuse = load("reuse_frontier")
        result = reuse.experiment(edits=8, seed=3, ks=(1, 6, 12), timing=False)
        self.assertEqual({key: item["held"] for key, item in result["predictions"].items()},
                         {key: True for key in reuse.PREDICTIONS})
        rows = {row["policy"]: row for row in result["rows"]}
        self.assertEqual(rows["TAOS, 12 domain(s) declared"]["executions"], rows["oracle (knows what every check reads)"]["executions"])
        self.assertEqual(rows["TAOS, 1 domain(s) declared"]["executions"], rows["rerun everything"]["executions"])

    def test_a_seeded_fault_is_caught_and_every_fault_still_applies(self) -> None:
        mutations = load("mutations")
        self.assertGreaterEqual(len(mutations.FAULTS), 12)
        self.assertEqual(len({fault[0] for fault in mutations.FAULTS}), len(mutations.FAULTS))
        for name, relative, protection, _, module in mutations.FAULTS:
            self.assertEqual((REPO / relative).read_text(encoding="utf-8").count(protection), 1, name)
            self.assertTrue((REPO / "tests" / (module + ".py")).is_file(), name)
        self.assertTrue(mutations.caught(mutations.FAULTS[0]))

    def test_a_missing_or_unimportable_suite_cannot_detect_a_fault(self) -> None:
        mutations = load("mutations")
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            tests = tree / "tests"
            tests.mkdir()
            module = "test_probe"
            with self.assertRaisesRegex(ValueError, "Could not run"):
                mutations.passes(tree, module)
            (tests / (module + ".py")).write_text(
                "from unavailable_test_dependency import probe\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Failed to import test module"):
                mutations.passes(tree, module)
            (tree / "project_probe.py").write_text("value = 7\n", encoding="utf-8")
            (tests / (module + ".py")).write_text(
                "import unittest\nfrom project_probe import value\n"
                "class Reading(unittest.TestCase):\n    def test_value(self):\n        self.assertEqual(value, 7)\n",
                encoding="utf-8")
            self.assertTrue(mutations.passes(tree, module))
            (tree / "project_probe.py").write_text("value = 8\n", encoding="utf-8")
            self.assertFalse(mutations.passes(tree, module))

    def test_no_claim_names_something_that_is_not_there_or_misquotes_a_recorded_run(self) -> None:
        claims = load("claims")
        if not claims.CLAIMS.is_file():
            self.skipTest("this copy keeps no docs/CLAIMS.md")
        rows = claims.check()
        self.assertGreaterEqual(len(rows), 20)
        self.assertEqual([(row["claim"], row["reason"]) for row in rows if row["state"] == "fails"], [])

    def test_a_recorded_number_goes_stale_when_the_code_it_measured_changes(self) -> None:
        measured = load("measured")
        stamp = measured.stamp(["evals/measured.py"])
        self.assertEqual(measured.standing({"measured_on": stamp})["state"], "holds")
        stamp["files"]["sha256"] = "0" * 64
        stamp["files"]["files"] = {"evals/measured.py": "0" * 64}
        self.assertEqual(measured.standing({"measured_on": stamp}),
                         {"state": "stale", "reason": "the code it measured changed: evals/measured.py"})
        self.assertEqual(measured.standing({})["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
