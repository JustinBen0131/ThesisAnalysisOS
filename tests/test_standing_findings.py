"""A finding from a test is one more thing a task's status can rest on, read back like every other part."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import cleanup, construct_example, make_home  # noqa: E402

from taos_core import basis, gates, hpc_pilot as pilot, standing  # noqa: E402
from taos_core import tasks as tasks_mod  # noqa: E402
from taos_core.util import TaosError  # noqa: E402

CASE = Path(__file__).resolve().parents[1] / "examples/hpc/pilot/range-change.json"


class FindingsInStanding(unittest.TestCase):
    """A researcher closes a task on what one small test showed. Later the case, or the receipt, is not the same."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.case = pilot.read_json(CASE, "case")
        plan = pilot.plan(self.case)
        returned = {"control": 82, "witness-60-70": 0, "witness-70-80": 0}
        self.receipt = pilot.read(self.case, plan["choice"], returned, plan["seal"])
        self._write("case.json", self.case)
        self._write("receipt.json", self.receipt)

    def tearDown(self):
        self.folder.cleanup()

    def _write(self, name, value):
        (self.root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def _part(self, result=None, ref="receipt.json"):
        task = {"evidence": [{"ref": ref, "finding": {"case": "case.json", "result": result, "root": str(self.root)}}]}
        parts = standing._findings(task)
        self.assertEqual(len(parts), 1)
        return parts[0]

    def test_a_decided_finding_holds_and_carries_each_earlier_results_own_word(self):
        self.assertEqual(self.receipt["state"], "decided")
        self.assertEqual(self._part()["state"], basis.HOLDS)
        self.assertEqual(self._part("original-range")["state"], basis.HOLDS)
        self.assertEqual(self._part("added-range-zeros")["state"], basis.STALE)

    def test_a_changed_case_makes_the_finding_stale(self):
        self._write("case.json", dict(self.case, revision=self.case["revision"] + " amended"))
        part = self._part("original-range")
        self.assertEqual(part["state"], basis.STALE)
        self.assertIn("The case changed after this receipt was written", part["reason"])

    def test_an_edited_receipt_is_unknown_never_holds(self):
        self._write("receipt.json", dict(self.receipt, hypothesis="null"))
        self.assertEqual(self._part("added-range-zeros")["state"], basis.UNKNOWN)

    def test_an_open_test_decides_nothing_and_leaves_each_earlier_result_where_it_was(self):
        half = pilot.read(self.case, "both-witnesses", {"control": 82})
        self._write("receipt.json", half)
        self.assertEqual(self._part()["state"], basis.UNKNOWN)                           # the question is still open
        self.assertEqual(self._part("original-range")["state"], basis.HOLDS)             # every explanation keeps it
        self.assertEqual(self._part("added-range-zeros")["state"], basis.UNKNOWN)        # they disagree about it

    def test_a_missing_file_or_an_unnamed_result_is_unknown(self):
        self.assertEqual(self._part(ref="absent.json")["state"], basis.UNKNOWN)
        self.assertEqual(self._part("no-such-result")["state"], basis.UNKNOWN)

    def test_a_task_with_a_stale_finding_no_longer_reads_as_holding(self):
        states = [self._part("original-range")["state"], self._part("added-range-zeros")["state"]]
        self.assertEqual(basis.worst(states), basis.STALE)

    def test_a_task_without_findings_gains_no_part(self):
        self.assertEqual(standing._findings({"evidence": [{"ref": "notes.md"}]}), [])


class AcceptanceIsOfTheTestsItRestedOn(unittest.TestCase):
    """A person accepts a task that rests on a test. Later the case changes, or the receipt is cited another way.
    The case and the receipt are kept outside the declared files, so only the test itself can say what changed."""

    def setUp(self):
        self.tmp, self.paths = make_home()
        construct_example(self.tmp, self.paths, gates=[{"name": "ok", "command": "true"}])
        self.store = tasks_mod.TaskStore(self.paths)
        self.kept = self.tmp / "kept"
        self.kept.mkdir()
        self.case = pilot.read_json(CASE, "case")
        plan = pilot.plan(self.case)
        self.write("case.json", self.case)
        self.write("receipt.json", pilot.read(self.case, plan["choice"],
                                               {"control": 82, "witness-60-70": 0, "witness-70-80": 0}, plan["seal"]))

    def tearDown(self):
        cleanup(self.tmp)

    def write(self, name, value):
        (self.kept / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    def cite(self, result=None):
        self.store.add_evidence("CMP-1", "../kept/receipt.json", "codex", finding_case="../kept/case.json", finding_result=result)

    def close_and_accept(self):
        gates.run(self.paths, task_id="CMP-1", agent="codex")
        self.store.transition("CMP-1", "done", "the test settled it", "codex", evidence="../kept/receipt.json")
        self.store.accept("CMP-1", "human", note="read the receipt")

    def acceptance(self):
        view = standing.of_task(self.paths, "CMP-1")
        return [part for part in view["parts"] if part["kind"] == "acceptance"][0]

    def test_a_case_amended_outside_the_declared_files_makes_the_acceptance_stale(self):
        self.cite()
        self.close_and_accept()
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)
        self.write("case.json", dict(self.case, revision=self.case["revision"] + " amended"))
        given = self.acceptance()
        self.assertEqual(given["state"], basis.STALE)
        self.assertIn("../kept/receipt.json in ws (its case or receipt changed)", given["reason"])
        self.store.accept("CMP-1", "human", note="read it again")                  # a fresh look is a fresh acceptance
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)

    def test_a_receipt_cited_another_way_later_was_never_accepted(self):
        self.cite("original-range")
        self.close_and_accept()
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)
        self.cite()                                                                 # the same receipt, now as the finding itself
        self.assertEqual(self.acceptance()["state"], basis.STALE)
        self.assertIn("../kept/receipt.json in ws (cited after the acceptance)", self.acceptance()["reason"])
        self.cite("original-range")                                                 # the accepted use, cited once more
        self.assertEqual(self.acceptance()["state"], basis.STALE)                   # the other use is still unaccepted
        self.assertEqual(len(standing._findings(self.store.get("CMP-1"))), 2)       # two uses, each read on its own
        self.store.accept("CMP-1", "human", note="read both uses")
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)

    def test_the_same_path_cited_from_two_folders_is_two_uses(self):
        other, plan = self.tmp / "elsewhere" / "ws", pilot.plan(self.case)
        (other.parent / "kept").mkdir(parents=True)
        other.mkdir()
        (other.parent / "kept" / "case.json").write_text(json.dumps(self.case, ensure_ascii=False), encoding="utf-8")
        (other.parent / "kept" / "receipt.json").write_text(json.dumps(pilot.read(
            self.case, plan["choice"], {"control": 82, "witness-60-70": 37, "witness-70-80": 41}, plan["seal"]),
            ensure_ascii=False), encoding="utf-8")
        self.cite()                                                                 # from the first folder
        row = self.store.get("CMP-1")["evidence"][-1]
        with tasks_mod.locked(self.paths):                                          # and the same words from a second one
            data = self.store.load()
            data["tasks"]["CMP-1"]["evidence"].append(dict(row, finding=dict(row["finding"], root=str(other))))
            self.store._save(data)
        self.assertEqual(len(standing._findings(self.store.get("CMP-1"))), 2)
        self.close_and_accept()
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)
        self.write("receipt.json", pilot.read(self.case, plan["choice"],
                                               {"control": 82, "witness-60-70": 37, "witness-70-80": 41}, plan["seal"]))
        given = self.acceptance()                                                   # only the first folder's receipt changed
        self.assertEqual(given["state"], basis.STALE)
        self.assertIn("../kept/receipt.json in ws (its case or receipt changed)", given["reason"])

    def test_citing_the_same_use_twice_is_one_use(self):
        self.cite("original-range")
        self.close_and_accept()
        self.cite("original-range")
        self.assertEqual(self.acceptance()["state"], basis.HOLDS)
        self.assertEqual(len(standing._findings(self.store.get("CMP-1"))), 1)

    def test_a_test_that_cannot_be_read_cannot_be_accepted(self):
        self.cite()
        gates.run(self.paths, task_id="CMP-1", agent="codex")
        self.store.transition("CMP-1", "done", "the test settled it", "codex", evidence="../kept/receipt.json")
        (self.kept / "receipt.json").unlink()
        with self.assertRaises(TaosError):
            self.store.accept("CMP-1", "human")


if __name__ == "__main__":
    unittest.main()
