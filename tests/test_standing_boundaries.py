"""Standing when a check has no sound result to reuse."""

import itertools
import unittest
from unittest.mock import patch

from helpers import cleanup, construct_example, make_home
from taos_core import basis, config, gates, standing
from taos_core.store import atomic_write_json


class TestStandingBoundaries(unittest.TestCase):
    def setUp(self):
        self.tmp, self.paths = make_home()
        self.addCleanup(cleanup, self.tmp)
        construct_example(self.tmp, self.paths, gates=[{"name": "count", "command": "true"}])

    def configure(self, checks):
        settings = config.load(self.paths)
        settings["gates"] = checks
        atomic_write_json(self.paths.config_file, settings)

    def test_changed_during_a_check_leaves_its_result_unknown(self):
        source = self.tmp / "ws" / "Cargo.toml"
        original = source.read_bytes()
        self.configure([{"name": "change", "command": "echo changed >> Cargo.toml"}])
        run = gates.run(self.paths, task_id="CMP-1", agent="codex")
        self.assertEqual(run["results"][0]["exit"], 0)
        self.assertIn("Cargo.toml", run["results"][0]["changed_during_run"])
        for content in (source.read_bytes(), original):
            source.write_bytes(content)
            result, = gates.standing(self.paths, "CMP-1")
            self.assertEqual(result["state"], basis.UNKNOWN)
            self.assertIn("changed while it ran", result["reason"])
            self.assertIsNone(result["result"])

    def test_a_pass_expires_only_after_its_recorded_age_limit(self):
        self.configure([{"name": "count", "command": "true", "max_age_hours": 2}])
        gates.run(self.paths, task_id="CMP-1", agent="codex")
        for age, expected in ((2, basis.HOLDS), (2.01, basis.STALE)):
            with self.subTest(age=age), patch.object(gates, "age_hours", return_value=age):
                result, = gates.standing(self.paths, "CMP-1")
                self.assertEqual(result["state"], expected)

    def test_first_unclassified_file_is_named_in_both_directions_only_when_the_records_allow_it(self):
        workspace = self.tmp / "fieldwork"
        workspace.mkdir()
        (workspace / "data.csv").write_text("7\n", encoding="utf-8")
        groups = {"domains": {"data": ["data.csv"]}}
        empty = basis.snapshot(workspace, groups)
        (workspace / "field notes.md").write_text("First visit.\n", encoding="utf-8")
        one = basis.snapshot(workspace, groups)
        for before, after, change in ((empty, one, "+"), (one, empty, "-")):
            result = basis.compare(basis.digests(before, ["data"]), after, listed=before, declared=True)
            self.assertEqual(result["state"], basis.UNKNOWN)
            self.assertIn(change + "field notes.md", result["reason"])
        # A real older nonempty bucket can have only a digest. It cannot identify a removed file.
        one["domains"][basis.UNDECLARED]["files"] = None
        partial = basis.compare(basis.digests(one, ["data"]), empty, listed=one, declared=True)
        self.assertEqual(partial, basis.verdict(basis.UNKNOWN, "a file outside every declared domain changed"))

    def test_part_priority_is_independent_of_iteration_order(self):
        order = (basis.HOLDS, basis.UNKNOWN, basis.STALE, basis.FAILS)
        for size in range(1, len(order) + 1):
            for items in itertools.permutations(order, size):
                self.assertEqual(basis.worst(iter(items)), max(items, key=order.index))

    def test_a_task_with_no_recorded_parts_has_unknown_standing(self):
        self.configure([])
        view = standing.of_task(self.paths, "CMP-1")
        self.assertEqual(view["parts"], [])
        self.assertEqual(view["state"], basis.UNKNOWN)
