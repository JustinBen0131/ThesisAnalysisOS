"""A small seeded run of the pilot simulation: the five counts stay at zero, and a saved result replays only unedited."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("hpc_pilot_simulation", REPO / "evals" / "hpc_pilot_simulation.py")
sim = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sim)

CASES = 200
FEW = ["--cases", "40"]


def quietly(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = sim.main(argv)
    return code, out.getvalue(), err.getvalue()


class SmallSeededRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = sim.build(dict(sim.PARAMETERS, cases=CASES))

    def test_every_generated_case_is_one_the_rules_accept(self):
        self.assertEqual(self.result["cases"]["rejected"], 0, self.result["cases"]["rejected_reasons"])

    def test_the_five_counts_are_zero(self):
        found = {row["id"]: row["count"] for row in self.result["invariants"]}
        self.assertEqual(found, dict.fromkeys("abcde", 0),
                         "first failing case numbers: %s" % {row["id"]: row["first_cases"] for row in self.result["invariants"]})

    def test_every_count_examined_something(self):
        # A zero over nothing examined would be no evidence.
        for row in self.result["invariants"]:
            self.assertGreater(row["examined"], 0, row["id"])
        self.assertTrue(all(row["examined"] for row in self.result["edits"]))
        self.assertGreater(self.result["plans"]["pilot"], 0)

    def test_the_ordinary_ways_of_acting_are_sometimes_wrong(self):
        # Otherwise the zero in (a) could come from a model in which no conclusion is ever wrong.
        rows = {row["policy"]: row for row in self.result["policies"]}
        self.assertGreater(rows["accept"]["wrong_conclusions"], 0)
        self.assertEqual(rows["accept"]["spend"], 0)
        self.assertGreater(rows["rerun"]["spend"], rows["taos"]["spend"])

    def test_the_same_seed_gives_the_same_result_and_another_seed_does_not(self):
        few = dict(sim.PARAMETERS, cases=40)
        self.assertEqual(sim.build(few), sim.build(dict(few)))
        self.assertNotEqual(sim.build(dict(few, seed=1)), sim.build(few))

    def test_case_n_is_built_from_the_nth_draw_of_the_seed(self):
        master = sim.SplitMix64(sim.PARAMETERS["seed"])
        for _ in range(16):
            master.next()
        alone = sim.make_case(sim.SplitMix64(master.next()), 17, sim.PARAMETERS)
        self.assertEqual(alone, sim.rebuild(sim.PARAMETERS, 17))

    def test_the_generator_matches_the_published_values(self):
        rng = sim.SplitMix64(1234567)
        self.assertEqual([rng.next() for _ in range(3)],
                         [6457827717110365317, 3203168211198807973, 9817491932198370423])


class Verify(unittest.TestCase):
    def test_a_written_result_replays_and_an_edited_copy_does_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hpc_pilot_simulation.json"
            quietly(["--write", "--result", str(path)] + FEW)
            code, out, err = quietly(["--verify", "--result", str(path)] + FEW)
            self.assertIn("reproduced", out)
            self.assertNotIn("differs", err)
            stored = json.loads(path.read_text(encoding="utf-8"))
            # --verify also refuses a result that reproduces while one of the five counts is not zero.
            self.assertEqual(code, 1 if sim.broken(stored) else 0, err)
            stored["policies"][0]["spend"] += 1
            path.write_text(json.dumps(stored, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            code, out, err = quietly(["--verify", "--result", str(path)] + FEW)
            self.assertEqual(code, 1)
            self.assertIn("differs", err)

    def test_the_stored_result_matches_these_parameters_and_holds_every_count_at_zero(self):
        stored = json.loads(sim.RESULT.read_text(encoding="utf-8"))
        self.assertEqual((stored["parameters"], stored["engine"]), (sim.PARAMETERS, sim.pilot.ENGINE))
        self.assertEqual(sim.broken(stored), [])

    def test_the_stored_result_holds_whole_numbers_only(self):
        def walk(value):
            self.assertNotIsInstance(value, float)
            for inner in (value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()):
                walk(inner)

        walk(json.loads(sim.RESULT.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
