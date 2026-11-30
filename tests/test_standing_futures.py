"""The standing lab: seeded histories played through the tool and through an independent reference.

The long run lives in `evals/standing_futures.py` and takes minutes. These are the parts quick enough to run every
time: the stored result is for this exact kernel and reads zero, every shortest history the published kernel
failed replays clean, the lab still notices when a rule is taken out, and the reference itself agrees with a
definition written a third way. Last, every short history of a very small project is read against laws that name
no rule, by the reference and by the tool's own reading code, and each rule once got wrong is put back to show
that those laws notice.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
for entry in (str(REPO), str(REPO / "evals")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import standing_exhaustive as exhaustive  # noqa: E402
import standing_futures as lab  # noqa: E402
import standing_reference as reference  # noqa: E402

from taos_core import gates as gates_mod  # noqa: E402
from taos_core import standing as standing_mod  # noqa: E402
from taos_core import tasks as tasks_mod  # noqa: E402

BEFORE = REPO / "evals" / "results" / "standing_futures_ac336d4.json"     # the published kernel, same lab, same seeds
RETURNING = REPO / "evals" / "results" / "standing_futures_before_returning.json"   # before files that go back were read rightly


def stored(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def last_step(entry: Dict[str, Any]) -> List[str]:
    """The classes of disagreement read after the last step of one stored shortest history."""
    case = {"seed": entry["seed"], "regime": entry["regime"], "recipes": entry["recipes"], "history": entry["history"]}
    return sorted({lab.name_of(row) for row in lab.play(case, only_last=True)})


class TestStoredResults(unittest.TestCase):
    def test_the_stored_result_is_for_this_kernel_and_reads_zero_where_everything_is_declared(self) -> None:
        result = stored(lab.RESULT)
        self.assertEqual(result["revision"]["taos_core_sha256"], lab.revision()["taos_core_sha256"],
                         "taos_core changed since the lab last ran. Run: python3 evals/standing_futures.py --write")
        self.assertEqual(result["revision"].get("lab_sha256"), lab.revision()["lab_sha256"],
                         "The lab or its reference changed since it last ran. Run: python3 evals/standing_futures.py --write")
        self.assertEqual(result["parameters"], lab.PARAMETERS)
        self.assertEqual(set(result["violations"].values()), {0})
        self.assertEqual(result["regimes"]["careful"]["readings"], {})
        self.assertEqual(result["regimes"]["returning"]["readings"], {})
        # Where declarations are left out, the only false readings left are ones no rule could avoid.
        self.assertTrue(all("/declaration/" in name for name in result["regimes"]["loose"]["readings"]))

    def test_the_published_kernel_is_on_record_failing_all_three_laws(self) -> None:
        before = stored(BEFORE)
        self.assertEqual(before["parameters"], lab.PARAMETERS)
        self.assertTrue(before["revision"]["commit"].startswith("ac336d4"))
        self.assertTrue(all(count > 0 for law, count in before["violations"].items() if law.startswith("L")))
        self.assertTrue(all(entry["minimal"] and entry["steps"] <= 12 for entry in before["shortest_histories"].values()))


class TestReplay(unittest.TestCase):
    def test_every_shortest_history_the_published_kernel_failed_now_replays_clean(self) -> None:
        for key, entry in sorted(stored(BEFORE)["shortest_histories"].items()):
            name = key.split(":", 1)[1]
            with self.subTest(history=key):
                found = last_step(entry)
                if "/declaration/" in name:                # a file was read and never declared: no rule can see that
                    self.assertIn(name, found)
                    self.assertTrue(all("/declaration/" in other for other in found), found)
                else:
                    self.assertEqual(found, [])

    def test_the_history_in_which_the_files_went_back_now_replays_clean(self) -> None:
        before = stored(RETURNING)
        self.assertGreater([count for law, count in before["violations"].items() if law.startswith("L4")][0], 0)
        for regime in ("careful", "loose"):                # the regimes that never go back read as they always did
            self.assertEqual(before["regimes"][regime], stored(lab.RESULT)["regimes"][regime])
        self.assertEqual(last_step(before["shortest_histories"]["returning:needless/artifact"]), [])

    def test_a_careful_history_shows_no_disagreement_at_any_step(self) -> None:
        case = lab.project(lab.PARAMETERS["seed"] + 3, "careful", 60)
        self.assertEqual([lab.name_of(row) for row in lab.play(case)], [])

    def test_the_lab_notices_when_a_rule_is_taken_out(self) -> None:
        """A lab that reads zero proves little unless it reads more than zero when the tool is wrong."""
        histories = stored(BEFORE)["shortest_histories"]
        definition = gates_mod._definition

        with patch.object(standing_mod.Products, "behind", lambda *args: ("holds", "")):
            self.assertIn("false_holds/tool/artifact", last_step(histories["careful:false_holds/tool/artifact"]))
        with patch.object(standing_mod, "_dropped", lambda *args: []):
            self.assertIn("false_holds/tool/closure", last_step(histories["careful:false_holds/tool/closure"]))
        with patch.object(gates_mod, "definitions", lambda gate, settings: (definition(gate, settings, True),) * 2), \
                patch.object(gates_mod, "_definition", lambda gate, settings=None, legacy=False: definition(gate, settings or {}, True)):
            self.assertIn("moved/tool/check", last_step(histories["careful:moved/tool/check"]))

        def latest_only(task: Dict[str, Any], products: Any) -> List[Dict[str, Any]]:
            latest: Dict[str, Dict[str, Any]] = {}
            for row in products.tasks.get(task.get("id"), task).get("evidence", []):
                if isinstance(row.get("artifact"), dict):
                    latest[str(row.get("ref"))] = row
            return [standing_mod._part("artifact", name, *products.standing(row)) for name, row in latest.items()]

        with patch.object(standing_mod, "_artifacts", latest_only):
            self.assertIn("needless/artifact", last_step(stored(RETURNING)["shortest_histories"]["returning:needless/artifact"]))


class TestReference(unittest.TestCase):
    """The reference is the yardstick, so it is checked against the definition written a third way."""

    RULES = (("raw",), ("other",), ("raw", "other"), ("self",))

    def test_a_record_holds_exactly_when_a_finite_derivation_reaches_the_sources(self) -> None:
        names = {"a": "b", "b": "a"}
        every = [(product, index) for product in sorted(names) for index in range(len(self.RULES))]
        queries = 0
        for mask in range(1 << len(every)):
            present = [key for bit, key in enumerate(every) if mask >> bit & 1]
            reads = {key: [{"self": key[0], "other": names[key[0]]}.get(item, item) for item in self.RULES[key[1]]] for key in present}
            supported: set = set()
            while True:
                more = {key[0] for key in present if all(item == "raw" or item in supported for item in reads[key])}
                if more <= supported:
                    break
                supported |= more
            for order in (present, present[::-1]):
                world = reference.World({})
                world.files = {"raw": "raw", "a": "a", "b": "b"}
                world.sources = ["raw"]
                world.records = [{"task": "{0}{1}".format(*key), "ref": key[0], "at": at + 1, "product": key[0],
                                  "inputs": {item: item for item in reads[key]}, "invalidated": None}
                                 for at, key in enumerate(order)]
                for record, key in zip(world.records, order):
                    wanted = all(item == "raw" or item in supported for item in reads[key])
                    self.assertEqual(world.product(record), reference.HOLDS if wanted else reference.UNKNOWN, (mask, key))
                    queries += 1
        self.assertEqual(queries, 2 * 8 * 128)

    def test_what_is_true_is_what_a_rebuild_from_the_sources_gives(self) -> None:
        world = reference.World({"fit": {"reads": ["raw"], "parts": ["all"], "declared": ["raw"]},
                                 "plot": {"reads": ["fit"], "parts": ["all"], "declared": ["fit"]}})
        world.files["raw"] = "one"
        for product in ("fit", "plot"):
            world.files[product] = world.build(product)
        self.assertTrue(world.current("plot"))
        world.files["raw"] = "two"                         # nothing is rebuilt
        self.assertFalse(world.current("fit"))
        self.assertFalse(world.current("plot"))            # its own input is the same bytes, and it is still not current
        world.files["fit"] = world.build("fit")
        self.assertFalse(world.current("plot"))
        world.files["plot"] = world.build("plot")
        self.assertTrue(world.current("plot"))


class TestEveryShortHistory(unittest.TestCase):
    """`evals/standing_exhaustive.py`: laws stated on what happened and on the truth, with no rule in them."""

    def broken(self, depth: int = 3, honest: bool = True) -> List[str]:
        return sorted(exhaustive.explore(depth, honest)["violations"])

    def test_no_history_of_a_few_steps_breaks_a_law(self) -> None:
        built, any_file = exhaustive.explore(4, True), exhaustive.explore(3, False)
        self.assertEqual((built["violations"], any_file["violations"]), ({}, {}), exhaustive.text(built) + exhaustive.text(any_file))
        self.assertEqual((built["histories"], any_file["histories"]), (9620, 1648))   # the search has not quietly shrunk

    def test_the_laws_notice_each_rule_the_tool_once_had(self) -> None:
        word = standing_mod.Products.word

        def latest_only(task: Dict[str, Any], products: Any) -> List[Dict[str, Any]]:
            latest: Dict[str, Dict[str, Any]] = {}
            for row in products.tasks.get(task.get("id"), task).get("evidence", []):
                latest[str(row.get("ref"))] = row
            return [standing_mod._part("artifact", name, *products.standing(row)) for name, row in latest.items()]

        with patch.object(standing_mod, "_artifacts", latest_only):                      # the published rule
            self.assertEqual(self.broken(), ["tool: L4 returning", "tool: L5 doubt", "tool: exact"])
        with patch.object(standing_mod.Products, "word", lambda self, mine, same: word(self, mine, same)[-1:]):
            self.assertEqual(self.broken(), ["tool: L4 returning", "tool: exact"])
        with patch.object(tasks_mod, "doubted", lambda rows, now: rows[-1]):
            self.assertEqual(self.broken(), ["tool: L5 doubt", "tool: exact"])
        with patch.object(standing_mod.Products, "word", lambda self, mine, same: word(self, mine, mine)):
            self.assertEqual(self.broken(), ["tool: L5 doubt", "tool: exact"])

    def test_the_laws_notice_the_same_rules_in_the_reference(self) -> None:
        world, word = reference.World, reference.World.word

        def latest(self: Any, task: str, ref: str) -> str:
            return self.product([record for record in self.records if record["task"] == task and record["ref"] == ref][-1])

        def doubt_latest(self: Any, task: str, product: str) -> None:
            [record for record in self.records if record["task"] == task and record["ref"] == product][-1]["invalidated"] = self.tick

        def own_doubts(self: Any, task: str, ref: str, text: Any) -> List[Dict[str, Any]]:
            same = [record for record in self.records if record["task"] == task and record["ref"] == ref and record["product"] == text]
            cut = max([record["invalidated"] for record in same if record["invalidated"] is not None] or [-1])
            return [record for record in same if record["invalidated"] is None and record["at"] > cut]

        with patch.object(world, "own", latest):
            self.assertEqual(self.broken(), ["reference: L4 returning", "reference: L5 doubt", "reference: exact"])
        with patch.object(world, "word", lambda self, task, ref, text: word(self, task, ref, text)[-1:]):
            self.assertEqual(self.broken(), ["reference: L4 returning", "reference: exact"])
        with patch.object(world, "log_invalidation", doubt_latest):
            self.assertEqual(self.broken(), ["reference: L5 doubt", "reference: exact"])
        with patch.object(world, "word", own_doubts):
            self.assertEqual(self.broken(), ["reference: L5 doubt", "reference: exact"])


if __name__ == "__main__":
    unittest.main()
