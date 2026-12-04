"""Token telemetry: read what the hosts write, sum it correctly, invent nothing."""

from __future__ import annotations

import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path

from helpers import cleanup, construct_example, make_home

from taos_core import config as config_mod
from taos_core import control as control_mod
from taos_core import lifecycle as lifecycle_mod
from taos_core import store as store_mod
from taos_core import usage as usage_mod
from taos_core.cli import main as cli
from taos_core.util import TaosError


def claude_row(ts: str, model: str, inp: int, out: int, cached: int, write: int) -> str:
    return json.dumps({
        "timestamp": ts, "type": "assistant",
        "message": {"role": "assistant", "model": model, "usage": {
            "input_tokens": inp, "output_tokens": out,
            "cache_read_input_tokens": cached, "cache_creation_input_tokens": write}},
    })


def codex_row(ts: str, inp: int, out: int, cached: int, reasoning: int) -> str:
    return json.dumps({
        "timestamp": ts, "type": "token_usage_record",
        "payload": {"usage": {
            "input_tokens": inp, "cached_input_tokens": cached, "cache_write_input_tokens": 0,
            "output_tokens": out, "reasoning_output_tokens": reasoning,
            "total_tokens": inp + out}},
    })


class TestAdapters(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp, self.paths = make_home()
        for name, directory in (("CLAUDE_ROOT", "projects"), ("CODEX_ROOT", "sessions")):
            fixture = patch.object(usage_mod, name, self.tmp / "account" / directory)
            fixture.start()
            self.addCleanup(fixture.stop)
        construct_example(self.tmp, self.paths)

    def tearDown(self) -> None:
        cleanup(self.tmp)

    def test_claude_transcript_parsing(self) -> None:
        path = self.tmp / "session.jsonl"
        path.write_text("\n".join([
            claude_row("2026-09-15T01:00:00Z", "claude-opus-5", 100, 10, 5000, 200),
            "not json at all",
            json.dumps({"type": "user", "message": {"role": "user", "content": "hi"}}),
            claude_row("2026-09-15T02:00:00Z", "claude-opus-5", 150, 20, 6000, 0),
        ]) + "\n", encoding="utf-8")
        result = usage_mod.read_claude(path)
        self.assertTrue(result["ok"])
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["totals"]["input_tokens"], 250)
        self.assertEqual(result["totals"]["output_tokens"], 30)
        self.assertEqual(result["totals"]["cached_tokens"], 11000)
        self.assertEqual(result["totals"]["cache_write_tokens"], 200)
        self.assertEqual(result["models"], {"claude-opus-5": 2})
        windowed = usage_mod.read_claude(path, since="2026-09-15T01:30:00Z")
        self.assertEqual(windowed["rows"], 1)
        self.assertEqual(windowed["totals"]["input_tokens"], 150)

    def test_codex_rollout_parsing_and_reasoning_not_double_counted(self) -> None:
        path = self.tmp / "rollout-x.jsonl"
        path.write_text("\n".join([
            json.dumps({"type": "session_meta", "payload": {"model": "gpt-5.5"}}),
            codex_row("2026-09-15T01:00:00Z", 38158, 178, 0, 40),
            codex_row("2026-09-15T02:00:00Z", 47217, 230, 100, 60),
        ]) + "\n", encoding="utf-8")
        result = usage_mod.read_codex(path)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["totals"]["input_tokens"], 85375)
        self.assertEqual(result["totals"]["output_tokens"], 408)
        self.assertEqual(result["totals"]["reasoning_tokens"], 100)
        # reasoning lives inside output on this host: it is reported, never added
        self.assertLess(result["totals"]["reasoning_tokens"], result["totals"]["output_tokens"])
        self.assertEqual(result["models"], {"gpt-5.5": 1})

    def test_malformed_and_missing_files_are_not_fatal(self) -> None:
        broken = self.tmp / "broken.jsonl"
        broken.write_text('{"message": {"usage": "not a dict"}}\n{oh no\n', encoding="utf-8")
        self.assertFalse(usage_mod.read_claude(broken)["ok"])
        self.assertFalse(usage_mod.read_codex(self.tmp / "nope.jsonl")["ok"])

    def test_inaccessible_history_and_an_uninstrumented_provider(self):
        with patch.object(Path, "iterdir", side_effect=PermissionError), patch.object(Path, "is_dir", side_effect=PermissionError):
            self.assertFalse(usage_mod.probe(self.paths)["any"])
            self.assertEqual(usage_mod.window(self.paths, store_mod.utc_now(), scoped=False)["agents"], {})
        with patch.object(usage_mod, "claude_transcripts", side_effect=AssertionError), patch.object(usage_mod, "codex_sessions", side_effect=AssertionError):
            selected = usage_mod.probe(self.paths, provider="Copilot")
        self.assertEqual(set(selected["adapters"]), {"copilot"})
        self.assertFalse(selected["any"])
        self.assertIn("usage report", selected["adapters"]["copilot"]["note"])

    def test_runner_export_keeps_absent_counts_unknown_and_names_exact_bytes(self):
        export = self.tmp / "runner.json"
        export.write_bytes(b'{"request/usage":[{"calls":17,"tokens":null,"fraction":2.5,"flag":true}]}\n')
        report = usage_mod.runner_report(export, "any-provider", [
            "model_calls=/request~1usage/0/calls", "input_tokens=/request~1usage/0/tokens"])
        self.assertEqual(report["sourceFileSha256"], hashlib.sha256(export.read_bytes()).hexdigest())
        self.assertEqual(report["counts"]["model_calls"], 17)
        self.assertIsNone(report["counts"]["input_tokens"])
        self.assertIsNone(report["counts"]["output_tokens"])
        self.assertEqual(report["metricPointers"]["model_calls"], "/request~1usage/0/calls")
        for invalid in (["model_calls=/missing"], ["model_calls=/request~1usage/0/flag"], ["model_calls=/request~1usage/0/fraction"],
                        ["model_calls=/request~1usage/0/calls"]*2, ["billing=/cost"], ["model_calls=relative"]):
            with self.subTest(invalid=invalid), self.assertRaises(TaosError):
                usage_mod.runner_report(export, "any-provider", invalid)

    def test_cost_is_estimated_from_a_public_table_or_null(self) -> None:
        totals = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "cached_tokens": 0, "cache_write_tokens": 0}
        cost = usage_mod.estimate_cost(self.paths, totals, {"claude-opus-5": 1})
        self.assertIsNotNone(cost)
        self.assertEqual(cost["provenance"], "estimated")
        self.assertEqual(cost["currency"], "USD")
        self.assertAlmostEqual(cost["amount"], 90.0)         # 15 + 75 per million
        self.assertTrue(cost["rates_as_of"])
        self.assertIsNone(usage_mod.estimate_cost(self.paths, totals, {"some-model-nobody-priced": 1}))
        self.assertIsNone(usage_mod.estimate_cost(self.paths, totals, {}))

    def test_probe_reports_with_evidence_and_never_asks(self) -> None:
        sessions = usage_mod.CLAUDE_ROOT / usage_mod._slug_for(self.paths.home)
        sessions.mkdir(parents=True)
        (sessions / "fixture.jsonl").write_text(claude_row(store_mod.utc_now(), "test-model", 100, 10, 5, 0) + "\n", encoding="utf-8")
        result = usage_mod.probe(self.paths)
        self.assertTrue(result["adapters"]["claude"]["available"])
        self.assertFalse(result["adapters"]["codex"]["available"])
        self.assertIn("claude", result["adapters"])
        self.assertIn("codex", result["adapters"])
        for data in result["adapters"].values():
            self.assertIn("available", data)
            self.assertIn("root", data)
            if data["available"]:
                self.assertTrue(data["fields"])
                self.assertGreater(data["sample_rows"], 0)
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli(["--home", str(self.paths.home), "usage", "probe"]), 0)
            self.assertEqual(cli(["--home", str(self.paths.home), "usage", "show", "--days", "1"]), 0)
        self.assertIn("100", output.getvalue())

    def test_bootstrap_records_the_probe_in_config(self) -> None:
        config = config_mod.load(self.paths)
        self.assertIn("telemetry", config)
        self.assertIn("token_usage", config["telemetry"])
        self.assertEqual(set(config["telemetry"]["token_usage"]), {"claude", "codex"})
        for value in config["telemetry"]["token_usage"].values():
            self.assertIsInstance(value, bool)
        events = [r for r in store_mod.read_jsonl(self.paths.events_file) if r.get("type") == "usage_probe"]
        self.assertEqual(len(events), 1)

    def test_attribution_is_scoped_and_says_so(self) -> None:
        from taos_core.store import shift_hours, utc_now as now

        result = usage_mod.window(self.paths, since=shift_hours(now(), -1.0), scoped=True)
        self.assertIn("attribution", result)
        self.assertIn("scoped", result["attribution"]["claude"])
        self.assertIn("machine-wide", result["attribution"]["codex"])
        wide = usage_mod.window(self.paths, since=shift_hours(now(), -1.0), scoped=False)
        self.assertEqual(wide["attribution"]["claude"], "machine-wide")
        # scoping can only ever narrow the file set, never widen it
        self.assertLessEqual(result.get("files_scanned", 0), wide.get("files_scanned", 0))
        roots = usage_mod.scopes_for(self.paths)
        self.assertIn(self.paths.home, roots)
        self.assertTrue(any(str(r).endswith("ws") for r in roots))

    def test_control_vector_carries_tokens_when_visible_and_nulls_when_not(self) -> None:
        capsule = lifecycle_mod.start(self.paths, agent="codex", task_id="CMP-1", session_label="s")
        result = lifecycle_mod.finish(self.paths, agent="codex", task_id="CMP-1", state="review",
                                      reason="r", evidence="e", session_label="s", skip_gates=True)
        vector = result["control"]["vector"]
        for field in ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "cost", "model"):
            self.assertIn(field, vector)
            self.assertIn(vector["provenance"][field], ("observed", "estimated", "unavailable"))
            if vector["provenance"][field] == "unavailable":
                self.assertIsNone(vector[field])
        self.assertEqual(vector["provenance"]["gate_fail"], "observed")
        self.assertEqual(vector["provenance"]["reuse"], "unavailable")


if __name__ == "__main__":
    unittest.main()
