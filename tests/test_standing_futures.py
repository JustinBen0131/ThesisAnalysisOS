"""The standing lab: seeded histories played through the tool and through an independent reference.

The long run lives in `evals/standing_futures.py` and takes minutes. These are the parts quick enough to run every
time: the stored result is for this exact kernel and reads zero, every shortest history the published kernel
failed replays clean, the lab still notices when a rule is taken out, and the reference itself agrees with a
definition written a third way.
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

import standing_futures as lab  # noqa: E402
import standing_reference as reference  # noqa: E402

from taos_core import gates as gates_mod  # noqa: E402
from taos_core import standing as standing_mod  # noqa: E402

BEFORE = REPO / "evals" / "results" / "standing_futures_ac336d4.json"     # the published kernel, same lab, same seeds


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


if __name__ == "__main__":
    unittest.main()
