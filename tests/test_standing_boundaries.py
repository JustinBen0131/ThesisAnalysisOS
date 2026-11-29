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
