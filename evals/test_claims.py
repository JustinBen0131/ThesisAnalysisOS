"""Regression checks for evidence reported by the public claims register."""
import copy
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evals import claims


class NamedEvidence(unittest.TestCase):
    def test_cli_rechecks_changed_code_and_shares_a_result_across_rows(self):
        """Run the ordinary CLI against a tiny checkout, then edit the implementation it tests."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("evals", "tests", "docs"):
                (root / name).mkdir()
            shutil.copytree(claims.REPO / "taos_core", root / "taos_core", ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("claims.py", "measured.py", "session_footprint.py"):
                shutil.copyfile(claims.REPO / "evals" / name, root / "evals" / name)
            source = root / "taos_core/answer.py"
            source.write_text("def answer(): return 1\n")
            (root / "tests/test_answer.py").write_text(
                "import unittest\nfrom pathlib import Path\nfrom taos_core.answer import answer\n"
                "class Reading(unittest.TestCase):\n"
                "    def test_answer(self):\n"
                "        with Path('observed').open('a') as f: f.write('ran\\n')\n"
                "        self.assertEqual(answer(), 1)\n")
            register = root / "docs/CLAIMS.md"
            how = "`tests/test_answer.py::Reading::test_answer`"
            register.write_text(f"| First | `answer.answer` | {how} | tested |\n| Second | `answer.answer` | {how} | tested |\n")

            def read():
                cmd = [sys.executable, "-I", "-B", str(root / "evals/claims.py"), "--strict", "--json"]
                run = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
                return run.returncode, [row["state"] for row in json.loads(run.stdout)]

            self.assertEqual(read(), (0, ["holds", "holds"]))
            source.write_text("def answer(): return 2\n")
            self.assertEqual(read(), (1, ["fails", "fails"]))
            self.assertEqual((root / "observed").read_text().splitlines(), ["ran", "ran"])
            register.write_text("")
            self.assertEqual(read(), (1, ["fails"]))

    def test_only_an_ordinary_pass_supports_a_tested_row(self):
        """Import a small, real test module and use the same selection and result code as the CLI."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "tests"
            folder.mkdir()
            source = folder / "test_claim_example.py"
            source.write_text(
                "import unittest\n"
                "class Evidence(unittest.TestCase):\n"
                "    executions = 0\n"
                "    def test_pass(self): Evidence.executions += 1\n"
                "    def test_fail(self): self.fail('wrong result')\n"
                "    def test_error(self): raise RuntimeError('broken fixture')\n"
                "    @unittest.skip('unavailable')\n"
                "    def test_skip(self): pass\n"
                "    def test_partial(self):\n"
                "        with self.subTest(part=1): self.skipTest('missing part')\n"
                "    @unittest.expectedFailure\n"
                "    def test_expected(self): self.fail()\n"
                "    @unittest.expectedFailure\n"
                "    def test_unexpected(self): pass\n"
                "class Broken(unittest.TestCase):\n"
                "    @classmethod\n"
                "    def tearDownClass(cls): raise RuntimeError('cleanup failed')\n"
                "    def test_body(self): pass\n",
                encoding="utf-8",
            )
            expected = {"Evidence::test_pass": "holds", "Evidence::test_fail": "fails",
                        "Evidence::test_error": "fails", "Evidence::test_skip": "unknown",
                        "Evidence::test_partial": "unknown", "Evidence::test_expected": "fails",
                        "Evidence::test_unexpected": "fails", "Broken::test_body": "fails",
                        "Missing::test_misspelled": "fails", "Evidence": "fails"}
            prefix = "tests/test_claim_example.py::"
            names = [prefix + suffix for suffix in expected]
            self.addCleanup(sys.modules.pop, "test_claim_example", None)
            with mock.patch.object(claims, "REPO", root), mock.patch.object(sys, "path", sys.path.copy()):
                results = claims.execute_named(names + names)
            self.assertEqual(sys.modules["test_claim_example"].Evidence.executions, 1)
            code_ref = "`taos_core/basis.py`"
            for suffix, state in expected.items():
                name = prefix + suffix
                with self.subTest(name=name):
                    row = claims.tested_row(code_ref, f"`{name}`", {}, results)
                    self.assertEqual(row["state"], state, row)
            mixed = claims.tested_row(code_ref, f"`{names[0]}`, `{names[1]}`", {}, results)
            self.assertEqual(mixed["state"], "fails")
            self.assertEqual(claims.tested_row(code_ref, "unspecified", {}, {})["state"], "fails")
            self.assertEqual(claims.tested_row("", f"`{names[0]}`", {}, results)["state"], "fails")
            self.assertEqual(claims.tested_row("`absent.py`", f"`{names[0]}`", {}, results)["state"], "fails")

    def test_a_named_test_cannot_run_the_register_recursively(self):
        with mock.patch.dict(claims.os.environ, TAOS_RUNNING_CLAIM_TESTS="1"), mock.patch.object(claims.subprocess, "run") as run:
            result = claims.run_named(["tests/test_evals.py::TestEvals::test_register"])
        run.assert_not_called()
        self.assertEqual(next(iter(result.values()))["state"], "fails")

    def test_an_empty_or_partial_runner_report_never_holds(self):
        name = "tests/test_example.py::Example::test_answer"
        for response in ("", "[]", "{}", json.dumps({name: None}), json.dumps({name: {"state": "holds"}})):
            with self.subTest(response=response), mock.patch.object(claims.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, stdout=response, stderr="")
                self.assertEqual(claims.run_named([name])[name]["state"], "fails")

    def test_a_measurement_row_cannot_borrow_another_rows_numbers(self):
        run = claims.recorded("measurement_audit")
        quotes = claims.audit_quotes("measurement_audit", run)
        first, second = claims.FIT_LABEL, claims.CONTROL_LABEL
        with tempfile.TemporaryDirectory() as temp:
            register = Path(temp) / "claims.md"
            readme = Path(temp) / "absent.md"
            def check(label, text):
                register.write_text(f"| {label} | {text} | `python3 evals/measurement_audit.py` | measured |\n")
                with mock.patch.object(claims, "CLAIMS", register), mock.patch.object(claims, "README", readme), \
                        mock.patch.object(claims, "audited_result", return_value=({"state": "holds", "reason": "checked"}, quotes)):
                    return claims.check()[0]["state"]
            self.assertEqual(check(first, quotes[first]), "holds")
            self.assertEqual(check(first, quotes[second]), "fails")

    def test_independent_audits_refuse_altered_observations(self):
        import review_handoff_audit
        # Isolate the handoff's arithmetic from source drift, which the separate manifest check covers.
        with mock.patch.object(review_handoff_audit, "original_sources"):
            original = claims.recorded("handoff_audit")
            self.assertIn(claims.HANDOFF_LABEL, claims.audit_quotes("handoff_audit", original))
            altered = copy.deepcopy(original)
            altered["counts"]["executions"] += 1
            with self.assertRaisesRegex(ValueError, "summary counts"):
                claims.audit_quotes("handoff_audit", altered)
        for study in ("measurement_audit", "model_evaluation", "hpc_pilot_simulation"):
            record = copy.deepcopy(claims.recorded(study))
            if study == "measurement_audit":
                record["cases"][0]["fresh_exit"] = 1
            elif study == "model_evaluation":
                record["cases"][0]["counts"]["A"]["tp"] += 1
            else:
                record["invariants"][0]["count"] += 1
            with self.subTest(study=study), self.assertRaises(ValueError):
                claims.audit_quotes(study, record)

    def test_history_readings_distinguish_repeat_observations_from_operations_and_histories(self):
        recurring = {"histories": 1, "times_it_began": 2, "task_steps": 7}
        record = {"parameters": {"histories": 2}, "regimes": {
            "careful": {"histories": 2, "steps": 12, "readings": {}},
            "loose": {"histories": 2, "steps": 10, "readings": {"false_holds/declaration/artifact": recurring}}}}
        self.assertEqual(claims.audit_quotes("standing_futures", record), {
            claims.HISTORY_LABEL: "0 task readings across 12 operations in 2 simulated histories",
            claims.OMITTED_HISTORY_LABEL: "7 task readings across 10 operations in 2 simulated histories"})
        self.assertEqual(claims.run_standing("standing_futures", record)["state"], "unknown")
        record["regimes"]["returning"] = {"histories": 2, "steps": 9, "readings": {}}
        quotes = claims.audit_quotes("standing_futures", record)
        self.assertEqual(quotes[claims.RETURNING_HISTORY_LABEL], "0 task readings across 9 operations in 2 simulated histories")
        record["regimes_tested"] = {"careful": {}, "loose": {}}
        with self.assertRaisesRegex(ValueError, "conditions tested"):
            claims.audit_quotes("standing_futures", record)
        record["regimes_tested"]["returning"] = {}
        recurring["times_it_began"] = 8
        with self.assertRaisesRegex(ValueError, "repeated disagreements"):
            claims.audit_quotes("standing_futures", record)

    def test_native_source_manifests_keep_missing_changed_and_current_evidence_distinct(self):
        import measurement_audit
        with mock.patch.object(measurement_audit, "sources", return_value={"data.csv": "new bytes"}):
            expected = [({}, "unknown"), ({"sources": {"data.csv": "old bytes"}}, "stale"),
                        ({"sources": {"data.csv": "new bytes"}}, "holds")]
            for record, state in expected:
                self.assertEqual(claims.run_standing("measurement_audit", record)["state"], state)
        self.assertEqual(claims.source_files("measurement_audit", expected[-1][0]), ["data.csv"])
        self.assertEqual(claims.source_files("reuse_frontier", {"measured_on": {"files": {"files": {"fit.py": "abc"}}}}), ["fit.py"])

    def test_each_graph_claim_links_to_its_source_line(self):
        module = importlib.util.spec_from_file_location("policy_evidence", claims.REPO / "site/policy_evidence.py")
        evidence = importlib.util.module_from_spec(module)
        module.loader.exec_module(evidence)
        rows = claims.register_rows(claims.CLAIMS.read_text().splitlines())
        runs = {name: claims.recorded(name) for name in claims.RUNS}
        titles = [parts[0] for _, parts in rows]
        titles.extend("README.md repeats: " + phrase for phrase in claims.front_page(runs, claims.collected_tests()))
        nodes = [{"k": "c", "l": re.sub(r"[`*]", "", title)} for title in titles]
        nodes.extend({"k": "r", "l": f"evals/results/{name}.json"} for name in runs)
        files = {"site/recorded-sessions.json", "site/recorded-boundaries.json"}
        for name, record in runs.items():
            files.update(path for path in claims.source_files(name, record)
                         if path.endswith((".json", ".yaml", ".yml", ".tmpl")) or path.startswith("policies/"))
        nodes.extend({"k": "f", "l": path} for path in sorted(files))
        evidence.attach_policy_evidence({"nodes": nodes, "edges": []}, claims.REPO)
        for node in nodes:
            with self.subTest(title=node["l"]):
                links = node["evidence"]["links"]
                self.assertTrue(links)
                for link in links:
                    lines = (claims.REPO / link["path"]).read_text().splitlines()
                    self.assertTrue(1 <= link["line"] <= len(lines))
                    self.assertTrue(lines[link["line"] - 1].strip())
                    self.assertTrue(link["href"].endswith(f".html#L{link['line']}"))

    def test_sensor_pilot_costs_and_reference_counts_match_the_worked_example(self):
        from taos_core import hpc_pilot
        path = claims.REPO / "examples/hpc/pilot/range-change.json"
        case = json.loads(path.read_bytes())
        plan = hpc_pilot.plan(case)
        pilots = {row["id"]: row for row in plan["pilots"]}
        selected = pilots[plan["choice"]]
        self.assertEqual((case["budget"], selected["cost"], pilots["rerun-six"]["cost"]), (60, 14, 180))
        self.assertTrue(selected["settles"])
        self.assertFalse(pilots["rerun-six"]["settles"])
        self.assertEqual(case["observed"], {"batch-original": 480, "batch-added": 0})
        witnesses = {row["id"]: row["reference"] for row in case["probes"] if row["kind"] == "witness"}
        members = hpc_pilot.check_case(case)["pilots"][plan["choice"]]["probes"]
        self.assertEqual([witnesses[name] for name in members if name in witnesses], [37, 41])


if __name__ == "__main__":
    unittest.main()
