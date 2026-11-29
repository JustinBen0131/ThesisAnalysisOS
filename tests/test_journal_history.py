"""Persistence and source-attribution regressions through the public storage and score APIs."""
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import REPO, cleanup, construct_example, make_home
from taos_core import _science, changes, store
from taos_core.util import TaosError


class Journal(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = pathlib.Path(self.directory.name) / "history.jsonl"

    def test_writer_and_reader_agree_on_unicode_framing_and_legacy_endings(self):
        for ending in (b"", b"\r\n\n ", b"\n"):
            for separator in ("\u0085", "\u2028", "\u2029", "\n", "\r"):
                with self.subTest(separator=ascii(separator), ending=ending):
                    first = {"note": "a" * 9000 + separator + "b"}
                    self.path.write_bytes(json.dumps(first, ensure_ascii=False).encode() + ending)
                    store.append_jsonl(self.path, {"v": 2})
                    self.assertEqual(store.read_jsonl(self.path), [first, {"v": 2}])
                    self.assertFalse(store.torn_last_line(self.path))

    def test_invalid_utf8_tail_preserves_received_prefix_and_refuses_append_in_place(self):
        for raw in (b'{"v":"\xe2', b'{"v":'):
            data = b'{"previous":1}\n' + raw
            self.path.write_bytes(data)
            self.assertEqual(store.read_jsonl(self.path), [{"previous": 1}])
            self.assertTrue(store.torn_last_line(self.path))
            with self.assertRaises(TaosError):
                store.append_jsonl(self.path, {"v": 2})
            self.assertEqual(self.path.read_bytes(), data)

    def test_complete_damaged_record_cannot_be_read_as_missing(self):
        for data in (b"[]\n", b'{"unfinished":\n', b"\xff\n", b'null\n\n', b'{}\nfalse'):
            self.path.write_bytes(data)
            with self.assertRaises(TaosError):
                store.read_jsonl(self.path)
            with self.assertRaises(TaosError):
                store.append_jsonl(self.path, {})
            self.assertEqual(self.path.read_bytes(), data)

    def test_process_exit_at_each_byte_boundary_preserves_acknowledged_predecessor(self):
        # Exit from a separate writer without Python cleanup after exactly n persisted bytes.
        payload = '{"reading":"雪"}\n'.encode()
        child = ("import os,sys\n"
                 "fd=os.open(sys.argv[1],os.O_APPEND | os.O_WRONLY)\n"
                 "os.write(fd,bytes.fromhex(sys.argv[2])); os.fsync(fd); os._exit(79)")
        for cut in range(len(payload) + 1):
            self.path.write_bytes(b"")
            store.append_jsonl(self.path, {"acked": 1})
            result = subprocess.run([sys.executable, "-c", child, str(self.path), payload[:cut].hex()])
            self.assertEqual(result.returncode, 79)
            expected = [{"acked": 1}]
            if cut >= len(payload) - 1:
                expected.append({"reading": "雪"})
            self.assertEqual(store.read_jsonl(self.path), expected)
            if 0 < cut < len(payload) - 1:
                with self.assertRaises(TaosError):
                    store.append_jsonl(self.path, {"next": 2})
            else:
                store.append_jsonl(self.path, {"next": 2})
                self.assertEqual(store.read_jsonl(self.path), expected + [{"next": 2}])

    def test_independent_processes_preserve_every_record_and_each_writers_order(self):
        self.path.write_bytes(b'{"old":true}')
        program = ("from pathlib import Path\nimport sys\nfrom taos_core.store import append_jsonl\n"
                   "for i in range(16): append_jsonl(Path(sys.argv[1]), "
                   "{'agent':sys.argv[2],'i':i,'note':'\\u2028'+'x'*16384})")
        children = [subprocess.Popen([sys.executable, "-c", program, str(self.path), name], cwd=REPO)
                    for name in ("one", "two", "three", "four")]
        try:
            for child in children:
                self.assertEqual(child.wait(timeout=30), 0)
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                child.wait()
        first, *rows = store.read_jsonl(self.path)
        self.assertEqual(first, {"old": True})
        self.assertEqual(len(rows), 64)
        for name in ("one", "two", "three", "four"):
            self.assertEqual([r["i"] for r in rows if r["agent"] == name], list(range(16)))

    def test_tail_inspection_work_depends_on_last_record_not_history(self):
        class Meter(io.BytesIO):
            consumed = 0

            def read(self, size=-1):
                data = super().read(size)
                self.consumed += len(data)
                return data

        for rows in (10000, 100000):
            stream = Meter(b'{"v":1}\n' * rows + b'{"last":2}\n')
            self.assertEqual(store._last_record(stream), b'{"last":2}')
            self.assertLessEqual(stream.consumed, 8192)


class Measurements(unittest.TestCase):
    def setUp(self):
        tmp, self.paths = make_home()
        self.addCleanup(cleanup, tmp)
        construct_example(tmp, self.paths)
        self.key = changes.register_change(self.paths, title="time a fit", builder="codex", cost="time",
            unit="seconds", baseline=10, predict_low=5, predict_high=5, control="events",
            control_baseline=1, control_tolerance=0, canary="one fit", rollback="restore")["id"]
        changes.seal(self.paths, self.key, "codex")

    def receipt(self, value):
        return changes.receipt(self.paths, self.key, "codex", value)

    def score(self, observed=5, **kwargs):
        return changes.score(self.paths, self.key, grader="claude", observed=observed, control_observed=1, **kwargs)

    def standing(self):
        return changes.all_changes(self.paths)[0]["score"]["evidence_standing"]

    def test_grade_recovery_survives_each_process_cut_and_rejects_a_competing_grade(self):
        probe = pathlib.Path(__file__).with_name("score_recovery_probe.py")
        result = subprocess.run([sys.executable, "-I", str(probe), str(REPO)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_an_exact_retry_reports_the_present_standing_to_the_cli(self):
        from types import SimpleNamespace
        from contextlib import redirect_stdout
        self.receipt(5)
        self.score()
        self.receipt(8)
        args = SimpleNamespace(change_id=self.key, grader="claude", observed=5,
                               control_observed=1, note=None, source=None)
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(changes._cmd_score(args, self.paths), 0)
        self.assertIn("evidence is now stale", output.getvalue())

    def test_a_receipt_for_90_cannot_confirm_a_prediction_of_5(self):
        self.receipt(90)
        with self.assertRaises(TaosError):
            self.score()
        self.assertEqual(changes.all_changes(self.paths)[0]["status"], "sealed")
        result = self.score(source="an external clock showing 5 seconds")["score"]
        self.assertEqual(result["measured"], "attested by the grader")
        self.assertEqual(self.standing(), "attested")

    def test_late_duplicate_invalidates_live_total_even_with_an_identical_timestamp(self):
        with patch.object(changes, "utc_now", return_value="2036-01-01T00:00:00Z"):
            self.receipt(5)
            historical = self.score()["score"]
            self.assertEqual(self.standing(), "holds")
            self.receipt(5)
        self.assertEqual(self.standing(), "stale")
        self.assertEqual(historical["verdict"], "CONFIRMED")
        self.assertEqual(changes.track_record(self.paths)["CONFIRMED"], 0)
        self.assertEqual(changes.track_record(self.paths)["stale"], 1)

    def test_receipt_loss_damage_and_changed_value_affect_the_readback(self):
        self.receipt(5)
        self.score()
        path = _science.science_dir(self.paths) / "change_receipts.jsonl"
        data = path.read_bytes()
        for payload, expected in ((b"", "unknown"), (data + b'{"late":', "unknown"),
                                  (data.replace(b'"value": 5.0', b'"value": 6.0'), "stale")):
            path.write_bytes(payload)
            self.assertEqual(self.standing(), expected)
            self.assertEqual(changes.track_record(self.paths)["CONFIRMED"], 0)

    def test_saved_verdict_tamper_and_legacy_unbound_count_do_not_inflate_totals(self):
        self.receipt(5)
        self.score()
        data = _science.load(self.paths, "changes", "changes")
        record = data["changes"][0]["score"]
        record["observed"] = 900
        _science.save(self.paths, "changes", data)
        self.assertEqual(self.standing(), "unknown")
        del record["measurement_basis"], record["sha256"]
        record["measured"] = "counted from receipts"
        _science.save(self.paths, "changes", data)
        self.assertEqual(self.standing(), "unknown")
        self.assertEqual(changes.track_record(self.paths)["CONFIRMED"], 0)

    def test_ambiguous_reduction_and_nonfinite_measurements_are_refused(self):
        self.receipt(4)
        self.receipt(6)
        with self.assertRaises(TaosError):
            self.score()
        for value in (float("nan"), float("inf")):
            with self.assertRaises(TaosError):
                self.receipt(value)
            with self.assertRaises(TaosError):
                self.score(value, source="named")
