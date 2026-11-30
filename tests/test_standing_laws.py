"""Five laws of standing, each pinned to a short case the tool once got wrong.

  Reproducible     a work product that reads holds is what rebuilding from the present sources would give
  Criteria-bound   a closed task that reads holds would still be closed by the checks it was closed under
  Stable           a change to nothing a record was filed under leaves its reading as it was
  Returning        files that go back to a version a task recorded read as that record reads
  Doubt binds      after a version of a file is doubted, nothing reads holds on a record of it made before the doubt

`evals/standing_futures.py` looks for violations over long seeded histories. These are the shortest histories it
found, written out by hand so that each failure has a name. A line marked "before" says what the tool used to print.
"""

from __future__ import annotations

import json
import unittest
from typing import Any, Dict, List, Optional
from unittest.mock import patch

from helpers import cleanup, construct_example, make_home

from taos_core import basis, gates, standing
from taos_core import tasks as tasks_mod


class Home(unittest.TestCase):
    GATES: List[Dict[str, Any]] = [{"name": "ok", "command": "true"}]
    BASIS: Optional[Dict[str, Any]] = None

    def setUp(self) -> None:
        self.tmp, self.paths = make_home()
        construct_example(self.tmp, self.paths, gates=self.GATES)
        self.store = tasks_mod.TaskStore(self.paths)
        self.ws = self.tmp / "ws"
        if self.BASIS is not None:
            self.configure(settings=self.BASIS)

    def tearDown(self) -> None:
        cleanup(self.tmp)

    def configure(self, checks: Optional[List[Dict[str, Any]]] = None, settings: Optional[Dict[str, Any]] = None) -> None:
        config = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
        if checks is not None:
            config["gates"] = checks
        if settings is not None:
            config["basis"] = settings
        self.paths.config_file.write_text(json.dumps(config), encoding="utf-8")

    def put(self, name: str, text: str) -> None:
        (self.ws / name).parent.mkdir(parents=True, exist_ok=True)
        (self.ws / name).write_text(text, encoding="utf-8")

    def run_checks(self, task_id: str = "CMP-1") -> None:
        gates.run(self.paths, task_id=task_id, agent="codex")

    def close(self, task_id: str = "CMP-1", **more: Any) -> None:
        self.run_checks(task_id)
        self.store.transition(task_id, "done", "the fixture compiles fast", "codex", evidence="commit abc", **more)

    def view(self, task_id: str = "CMP-1") -> Dict[str, Any]:
        return standing.of_task(self.paths, task_id)

    def part(self, kind: str, task_id: str = "CMP-1", name: Optional[str] = None) -> Dict[str, Any]:
        return [item for item in self.view(task_id)["parts"] if item["kind"] == kind and name in (None, item["name"])][0]

    def checks(self, task_id: str = "CMP-1") -> Dict[str, str]:
        return {verdict["gate"]: verdict["state"] for verdict in gates.standing(self.paths, task_id)}


class Chain(Home):
    """raw.csv is a source. One task builds fit.json from it. Another builds plot.png from fit.json."""

    def setUp(self) -> None:
        super().setUp()
        self.put("raw.csv", "x\n1\n")
        self.put("fit.json", '{"slope": 1}')
        self.put("plot.png", "a plot of slope 1")
        self.fit = "CMP-1"
        self.plot = self.store.create(title="plot the fit", actor="codex")["id"]

    def record(self, *names: str) -> None:
        for name in names or ("fit", "plot"):
            if name == "fit":
                self.store.add_evidence(self.fit, "fit.json", "codex", depends_on=["raw.csv"])
            else:
                self.store.add_evidence(self.plot, "plot.png", "codex", depends_on=["fit.json"])

    def product(self, name: str) -> Dict[str, Any]:
        return self.part("artifact", self.fit if name == "fit.json" else self.plot, name)


class TestReproducible(Chain):
    def test_a_product_built_from_a_product_that_no_longer_stands_does_not_stand(self) -> None:
        self.record()
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)
        self.put("raw.csv", "x\n2\n")                      # the source changes and nobody rebuilds anything
        self.assertEqual(self.product("fit.json")["state"], basis.STALE)
        below = self.product("plot.png")
        self.assertEqual(below["state"], basis.STALE)      # before: holds, "its 1 declared input(s) are unchanged"
        self.assertEqual(below["reason"], "fit.json, which it was built from, does not stand (raw.csv changed)")
        self.assertEqual(self.view(self.plot)["state"], basis.STALE)
        self.put("raw.csv", "x\n1\n")                      # changed back: nothing was rebuilt and nothing has to be
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)

    def test_a_product_changed_after_it_was_recorded_does_not_stand(self) -> None:
        self.record("fit")
        self.put("fit.json", '{"slope": 99}')              # edited by hand; the input it declared is untouched
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.STALE)      # before: holds
        self.assertIn("changed since it was recorded", found["reason"])
        (self.ws / "fit.json").unlink()
        self.assertEqual(self.product("fit.json")["reason"], "it is gone")

    def test_recording_a_rebuilt_product_retires_the_record_before_it(self) -> None:
        self.record()
        self.put("raw.csv", "x\n2\n")
        self.put("fit.json", '{"slope": 2}')               # rebuilt from the new source, and recorded again
        self.record("fit")
        rows = [(item["name"], item["state"]) for item in self.view(self.fit)["parts"] if item["kind"] == "artifact"]
        self.assertEqual(rows, [("fit.json", basis.HOLDS)])   # before: the first record stayed stale for good
        self.assertEqual(self.product("plot.png")["reason"], "fit.json changed")
        self.put("plot.png", "a plot of slope 2")
        self.record("plot")
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)

    def test_recording_the_same_file_again_corrects_the_record_before_it(self) -> None:
        self.put("config.yaml", "window: 5")
        self.record()                                      # the fit is recorded as built from raw.csv alone
        self.store.add_evidence(self.fit, "fit.json", "codex", depends_on=["raw.csv", "config.yaml"])   # the whole list this time
        self.put("config.yaml", "window: 9")
        self.assertEqual(self.product("fit.json")["state"], basis.STALE)
        self.assertEqual(self.product("plot.png")["state"], basis.STALE)   # the first record of the fit no longer vouches

    def test_a_product_built_from_a_version_nobody_recorded_is_unknown(self) -> None:
        self.record()
        self.put("fit.json", '{"slope": 3}')               # refitted and never recorded
        self.put("plot.png", "a plot of slope 3")
        self.record("plot")
        found = self.product("plot.png")
        self.assertEqual(found["state"], basis.UNKNOWN)    # before: holds
        self.assertIn("the version this was built from was never recorded", found["reason"])

    def test_a_doubted_record_vouches_for_nothing_until_the_product_is_recorded_again(self) -> None:
        self.record()
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-01T10:00:00Z"):
            self.store.invalidate_artifact(self.fit, "fit.json", "the fit used the wrong column", "claude")
        self.assertEqual(self.product("plot.png")["state"], basis.STALE)   # before: holds
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-02T10:00:00Z"):
            self.record("fit")                              # looked at again, found right, recorded again
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)

    def test_a_record_made_before_a_doubt_about_the_same_bytes_does_not_vouch(self) -> None:
        second = self.store.create(title="the same fit, checked by someone else", actor="claude")["id"]
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-01T10:00:00Z"):
            self.record()
            self.store.add_evidence(second, "fit.json", "claude", depends_on=["raw.csv"])
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-02T10:00:00Z"):
            self.store.invalidate_artifact(self.fit, "fit.json", "the fit used the wrong column", "claude")
        self.assertEqual(self.product("plot.png")["state"], basis.STALE)   # the second record is of the bytes now in doubt
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-03T10:00:00Z"):
            self.store.add_evidence(second, "fit.json", "claude", depends_on=["raw.csv"])   # looked at after the doubt
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)

    def test_an_input_of_no_recorded_origin_is_unknown_once_the_sources_are_declared(self) -> None:
        """Two histories can leave the same records and differ only in whether an input was itself built. Saying
        which files are sources is what tells them apart; without it, an unrecorded input is taken as a source."""
        self.record("plot")
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)
        self.configure(settings={"sources": ["raw.csv", "src/*"]})
        found = self.product("plot.png")
        self.assertEqual(found["state"], basis.UNKNOWN)
        self.assertIn("fit.json is not one of the declared sources, and no record says what it was built from", found["reason"])
        self.record("fit")
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)
        self.put("raw.csv", "x\n2\n")
        self.assertEqual(self.product("plot.png")["state"], basis.STALE)

    def test_two_records_that_only_vouch_for_each_other_vouch_for_nothing(self) -> None:
        self.store.add_evidence(self.fit, "fit.json", "codex", depends_on=["plot.png"])
        self.store.add_evidence(self.plot, "plot.png", "codex", depends_on=["fit.json"])
        found = self.product("plot.png")
        self.assertEqual(found["state"], basis.UNKNOWN)    # nothing under the two reaches a file nobody built
        self.assertIn("rests on this one", found["reason"])
        self.assertEqual(self.product("fit.json")["state"], basis.UNKNOWN)
        other = self.store.create(title="fit again, from the source", actor="codex")["id"]
        self.store.add_evidence(other, "fit.json", "codex", depends_on=["raw.csv"])   # the same bytes, reached from a source
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)
        self.put("raw.csv", "x\n2\n")                      # now one record of the fit rests on the plot, and the other has moved
        found = self.product("plot.png")
        self.assertEqual(found["state"], basis.UNKNOWN)
        self.assertIn("rests on this one", found["reason"])
        self.assertIn("raw.csv changed", found["reason"])

    def test_a_record_made_before_products_were_bound_is_read_as_it_was(self) -> None:
        self.record()
        data = self.store.load()
        for task in data["tasks"].values():
            for row in task.get("evidence", []):
                (row.get("artifact") or {}).pop("product", None)
        self.store._save(data)
        self.put("raw.csv", "x\n2\n")
        self.assertEqual(self.product("fit.json")["state"], basis.STALE)
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)   # the old reading: by its declared inputs alone


class TestCriteriaBound(Home):
    """A task is closed under two checks. `physics` passes only while the file physics_ok is there."""

    GATES = [{"name": "units", "command": "true"}, {"name": "physics", "command": "test -f physics_ok"}]
    BASIS = {"domains": {"everything": ["*"]}}
    WEAK = [{"name": "units", "command": "true"}, {"name": "physics", "command": "true"}]

    def setUp(self) -> None:
        super().setUp()
        self.put("physics_ok", "yes")

    def test_a_closure_does_not_outlive_a_check_it_was_closed_under(self) -> None:
        self.close()
        self.configure(checks=self.WEAK)                   # the same name, and it can no longer fail
        self.run_checks()
        closure = self.part("closure")
        self.assertEqual(self.view()["state"], basis.HOLDS)   # nothing has changed, so the old check still covers it
        self.assertIn("physics, a check it was closed under, is no longer asked, and the files it passed on are the same",
                      closure["reason"])
        (self.ws / "physics_ok").unlink()                  # the check it was closed under would now fail
        self.run_checks()                                  # and the checks asked today all pass
        view = self.view()
        closure = self.part("closure")
        self.assertEqual(view["state"], basis.STALE)       # before: holds, and `taos why` said it stands as recorded
        self.assertEqual(closure["state"], basis.STALE)
        self.assertIn("physics, a check it was closed under, is no longer asked, and the files it passed on have changed",
                      closure["reason"])
        self.assertIn("ask that check again, or reopen the task and close it under the checks asked today", view["next"])
        self.configure(checks=self.GATES)                  # asked again, it answers for itself
        self.run_checks()
        self.assertEqual(self.checks()["physics"], basis.FAILS)
        self.assertNotIn("no longer asked", self.part("closure")["reason"])

    def test_a_check_removed_since_covers_the_closure_only_while_its_files_are_the_same(self) -> None:
        self.close()
        self.configure(checks=self.GATES[:1])              # physics is deleted from the configuration
        self.assertEqual(self.view()["state"], basis.HOLDS)
        self.put("notes.txt", "a new file")
        self.run_checks()
        self.assertEqual(self.part("closure")["state"], basis.STALE)   # before: holds

    def test_a_removed_check_that_named_its_files_ignores_changes_elsewhere(self) -> None:
        self.configure(checks=[self.GATES[0], dict(self.GATES[1], depends_on=["physics"])],
                       settings={"domains": {"physics": ["physics_ok"], "everything": ["*"]}})
        self.close()
        self.configure(checks=self.GATES[:1])
        self.put("notes.txt", "a new file")                # not a file the removed check said it reads
        self.run_checks()
        self.assertEqual(self.view()["state"], basis.HOLDS)
        self.put("physics_ok", "no")
        self.run_checks()
        closure = self.part("closure")
        self.assertEqual(closure["state"], basis.STALE)
        self.assertIn("since it passed physics changed", closure["reason"])

    def test_a_closure_made_without_a_check_passing_is_unknown_once_that_check_is_gone(self) -> None:
        (self.ws / "physics_ok").unlink()
        self.close(waive="the physics check is being rewritten")
        self.assertEqual(self.part("closure")["state"], basis.UNKNOWN)
        self.configure(checks=self.GATES[:1])              # the check that never passed is deleted
        self.run_checks()
        closure = self.part("closure")
        self.assertEqual(closure["state"], basis.UNKNOWN)  # before: holds, "the checks have passed since"
        self.assertIn("it had not passed when the task was closed", closure["reason"])

    def test_a_closure_recorded_before_closures_kept_their_checks_reads_as_it_did(self) -> None:
        self.close()
        data = self.store.load()
        del data["tasks"]["CMP-1"]["closures"][-1]["criteria"]
        self.store._save(data)
        self.configure(checks=self.GATES[:1])
        (self.ws / "physics_ok").unlink()
        self.run_checks()
        self.assertEqual(self.part("closure")["state"], basis.HOLDS)


class TestStable(Home):
    """`fit` names the files it reads. `whole` names none, so it reads the whole workspace."""

    GATES = [{"name": "fit", "command": "true", "depends_on": ["analysis"]}, {"name": "whole", "command": "test -d ."}]
    BASIS = {"domains": {"analysis": ["analysis/*"], "figures": ["figs/*"], "rest": ["*"]}}
    REDRAWN = {"domains": {"analysis": ["analysis/*"], "figures": ["figs/*"], "rest": ["*"], "images": ["figs/*.png"]}}

    def setUp(self) -> None:
        super().setUp()
        for name in ("analysis/fit.py", "figs/style.txt", "figs/a.png"):
            self.put(name, "first")

    def test_declaring_an_unrelated_domain_leaves_every_check_standing(self) -> None:
        self.run_checks()
        self.configure(settings=self.REDRAWN)              # files already claimed are also given a name of their own
        self.assertEqual(self.checks(), {"fit": basis.HOLDS, "whole": basis.HOLDS})   # before: both stale, "the check itself changed"
        self.put("figs/a.png", "second")
        self.assertEqual(self.checks(), {"fit": basis.HOLDS, "whole": basis.STALE})

    def test_a_result_is_shared_across_a_regrouping(self) -> None:
        other = self.store.create(title="a second task", actor="codex")["id"]
        self.run_checks()
        self.assertEqual(self.checks(other), {"fit": basis.HOLDS, "whole": basis.HOLDS})
        self.configure(settings=self.REDRAWN)
        self.assertEqual(self.checks(other), {"fit": basis.HOLDS, "whole": basis.HOLDS})   # before: both unknown, never run

    def test_a_person_accepts_the_same_files_however_they_are_grouped(self) -> None:
        self.close()
        self.store.accept("CMP-1", "human")
        self.configure(settings=self.REDRAWN)
        self.assertEqual(self.part("acceptance")["state"], basis.HOLDS)   # before: unknown, "images was not recorded"
        self.assertEqual(self.view()["state"], basis.HOLDS)
        self.put("figs/a.png", "second")
        self.assertEqual(self.part("acceptance")["state"], basis.STALE)

    def test_a_result_recorded_under_the_older_definition_is_still_read(self) -> None:
        other = self.store.create(title="a second task", actor="codex")["id"]
        self.run_checks()
        settings = gates._settings(self.paths)
        older = {gate["name"]: gates._definition(gate, settings, legacy=True) for gate in self.GATES}
        run = sorted((self.paths.state / "gates").glob("CMP-1_*.json"))[-1]
        record = json.loads(run.read_text(encoding="utf-8"))
        table = {}
        for result in record["results"]:
            result["definition"] = older[result["name"]]
            table[gates._key(result["definition"], result["basis"])] = dict(result, task="CMP-1")
        run.write_text(json.dumps(record), encoding="utf-8")
        (self.paths.state / gates.KNOWN).write_text(json.dumps(table), encoding="utf-8")
        self.assertEqual(self.checks(), {"fit": basis.HOLDS, "whole": basis.HOLDS})
        self.assertEqual(self.checks(other), {"fit": basis.HOLDS, "whole": basis.HOLDS})
        (self.paths.state / gates.KNOWN).unlink()
        self.assertEqual(self.checks(), {"fit": basis.HOLDS, "whole": basis.HOLDS})
        self.configure(settings=self.REDRAWN)              # an older record still reads as it did: the settings were part of it
        self.assertEqual(self.checks(), {"fit": basis.STALE, "whole": basis.STALE})


class TestGrounded(Home):
    """Every way two files can be recorded as built from one source, from each other and from themselves.

    Each file has up to four records, each from a different task: built from the source, from the other file, from
    both, or from itself. That is 256 sets of records. What should hold is worked out here by the definition, with
    no walk at all: start with nothing supported, and keep adding any file some record builds from supported
    inputs, until nothing more can be added. A record holds exactly when all its inputs are supported that way."""

    BASIS = {"sources": ["raw.csv"]}
    RULES = (("raw.csv",), ("other",), ("raw.csv", "other"), ("self",))

    def test_a_record_holds_exactly_when_a_finite_derivation_reaches_the_sources(self) -> None:
        for name in ("raw.csv", "a.txt", "b.txt"):
            self.put(name, name)
        rows: Dict[Any, Any] = {}
        for product, other in (("a.txt", "b.txt"), ("b.txt", "a.txt")):
            for index, rule in enumerate(self.RULES):
                task = self.store.create(title="{0} by rule {1}".format(product, index), actor="codex")["id"]
                inputs = [{"self": product, "other": other}.get(item, item) for item in rule]
                self.store.add_evidence(task, product, "codex", depends_on=inputs)
                rows[(product, index)] = (task, self.store.get(task)["evidence"][-1])
        queries = circular = 0
        for mask in range(1 << len(rows)):
            present = [key for bit, key in enumerate(sorted(rows)) if mask >> bit & 1]
            reads = {key: rows[key][1]["artifact"]["depends_on"] for key in present}
            supported: set = set()
            while True:
                more = {key[0] for key in present if all(item == "raw.csv" or item in supported for item in reads[key])}
                if more <= supported:
                    break
                supported |= more
            for order in (present, present[::-1]):          # the order the records are met in must not matter
                tasks = {rows[key][0]: {"id": rows[key][0], "evidence": [rows[key][1]]} for key in order}
                shared = standing.Products(self.paths, tasks)   # one reader for every question, so nothing remembered leaks
                for key in order:
                    wanted = basis.HOLDS if all(item == "raw.csv" or item in supported for item in reads[key]) else basis.UNKNOWN
                    alone = standing.Products(self.paths, tasks).standing(rows[key][1])[0]
                    self.assertEqual((alone, shared.standing(rows[key][1])[0]), (wanted, wanted), (mask, key, order))
                    queries += 1
                    circular += wanted == basis.UNKNOWN and any(item != "raw.csv" and any(k[0] == item for k in present)
                                                                 for item in reads[key])
        self.assertEqual(queries, 2 * 8 * 128)             # each of the 8 records is present in half of the 256 sets
        self.assertGreater(circular, 0)                    # records met whose only support was each other


class TestReturning(Chain):
    """The fit and the plot are rebuilt from a new source and recorded again. Then the files go back to what they
    were, as when an earlier version of a project is checked out. Nothing is rebuilt and nothing is recorded."""

    def rebuilt(self) -> None:
        self.record()
        self.put("raw.csv", "x\n2\n")
        self.put("fit.json", '{"slope": 2}')
        self.record("fit")
        self.put("plot.png", "a plot of slope 2")
        self.record("plot")

    def back(self) -> None:
        self.put("raw.csv", "x\n1\n")
        self.put("fit.json", '{"slope": 1}')
        self.put("plot.png", "a plot of slope 1")

    def test_files_that_go_back_to_a_recorded_version_read_as_that_record_reads(self) -> None:
        self.rebuilt()
        self.back()
        fit, plot = self.product("fit.json"), self.product("plot.png")
        self.assertEqual(fit["state"], basis.HOLDS)        # before: stale, "it has changed since it was recorded"
        self.assertEqual(plot["state"], basis.HOLDS)
        self.assertIn("an earlier record of this task", fit["reason"])
        rows = [item["name"] for item in self.view(self.fit)["parts"] if item["kind"] == "artifact"]
        self.assertEqual(rows, ["fit.json"])               # one file is still one line

    def test_the_latest_record_still_speaks_while_the_file_is_what_it_recorded(self) -> None:
        self.rebuilt()
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.HOLDS)
        self.assertNotIn("an earlier record", found["reason"])

    def test_the_earlier_record_is_judged_like_any_other(self) -> None:
        self.rebuilt()
        self.back()
        self.put("raw.csv", "x\n3\n")                     # the earlier version's own input is now something else
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.STALE)
        self.assertIn("raw.csv changed", found["reason"])
        self.assertIn("an earlier record of this task", found["reason"])   # the reader is told which record this is

    def test_a_version_the_task_never_recorded_still_reads_changed(self) -> None:
        self.rebuilt()
        self.put("fit.json", '{"slope": 7}')
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.STALE)
        self.assertIn("changed since it was recorded", found["reason"])

    def test_going_back_to_a_version_that_was_doubted_does_not_restore_it(self) -> None:
        self.record("fit")
        self.store.invalidate_artifact(self.fit, "fit.json", "the fit used the wrong column", "claude")
        self.put("raw.csv", "x\n2\n")
        self.put("fit.json", '{"slope": 2}')
        self.record("fit")
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)
        self.put("raw.csv", "x\n1\n")
        self.put("fit.json", '{"slope": 1}')
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.STALE)
        self.assertIn("invalidated it", found["reason"])

    def test_two_records_of_the_same_bytes_from_different_inputs_are_both_witnesses(self) -> None:
        self.record()
        self.put("raw.csv", "x\n1\n# checked by hand\n")   # a note in the source; the fit comes out the same
        self.record("fit")
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)
        self.put("raw.csv", "x\n1\n")                     # the note is taken out again
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.HOLDS)      # before: stale, "raw.csv changed"
        self.assertIn("an earlier record of this task", found["reason"])
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)   # and what was built on the fit stands with it


class TestDoubtBinds(Chain):
    """A doubt is about a version of a file. It reaches every record of that version made no later."""

    def doubt(self, task_id: str, at: str = "2031-03-02T10:00:00Z") -> None:
        with patch.object(tasks_mod, "utc_now", lambda: at):
            self.store.invalidate_artifact(task_id, "fit.json", "the fit used the wrong column", "claude")

    def test_a_doubt_raised_after_the_files_went_back_is_about_the_version_that_is_there(self) -> None:
        self.record()
        self.put("raw.csv", "x\n2\n")
        self.put("fit.json", '{"slope": 2}')
        self.record("fit")
        self.put("raw.csv", "x\n1\n")                     # the files go back; the first record of the fit speaks again
        self.put("fit.json", '{"slope": 1}')
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)
        self.doubt(self.fit)
        found = self.product("fit.json")
        self.assertEqual(found["state"], basis.STALE)      # before: holds, because the doubt was put on the other version
        self.assertIn("invalidated it", found["reason"])
        self.assertEqual(self.product("plot.png")["state"], basis.STALE)
        self.put("raw.csv", "x\n2\n")                     # the version nobody doubted is untouched by it
        self.put("fit.json", '{"slope": 2}')
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)

    def test_a_doubt_reaches_another_tasks_record_of_the_same_version(self) -> None:
        second = self.store.create(title="the same fit, checked by someone else", actor="claude")["id"]
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-01T10:00:00Z"):
            self.record()
            self.store.add_evidence(second, "fit.json", "claude", depends_on=["raw.csv"])
        self.assertEqual(self.part("artifact", second, "fit.json")["state"], basis.HOLDS)
        self.doubt(self.fit)
        found = self.part("artifact", second, "fit.json")
        self.assertEqual(found["state"], basis.STALE)      # before: holds, while everything built on the fit read stale
        self.assertIn("another task's record of this version was invalidated", found["reason"])
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-03T10:00:00Z"):
            self.store.add_evidence(second, "fit.json", "claude", depends_on=["raw.csv"])   # looked at after the doubt
        self.assertEqual(self.part("artifact", second, "fit.json")["state"], basis.HOLDS)
        self.assertEqual(self.product("fit.json")["state"], basis.STALE)   # the task that was asked has not answered

    def test_a_doubt_silences_the_tasks_earlier_records_of_the_same_version(self) -> None:
        self.record("fit")
        self.record("fit")                                 # the same bytes, recorded twice
        self.doubt(self.fit)
        self.assertEqual(self.product("fit.json")["state"], basis.STALE)   # the first record does not answer for the second

    def test_recording_again_in_the_same_second_as_the_doubt_still_answers_it(self) -> None:
        with patch.object(tasks_mod, "utc_now", lambda: "2031-03-02T10:00:00Z"):
            self.record()
            self.doubt(self.fit)
            self.assertEqual(self.product("plot.png")["state"], basis.STALE)
            self.record("fit")                             # later in the task's own list, whatever the clock says
        self.assertEqual(self.product("fit.json")["state"], basis.HOLDS)
        self.assertEqual(self.product("plot.png")["state"], basis.HOLDS)   # before: stale until a later second


if __name__ == "__main__":
    unittest.main()
