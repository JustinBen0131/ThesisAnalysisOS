"""An external byte witness survives appends and detects changes that JSON still accepts."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from helpers import REPO
from taos_core import events, journal, store
from taos_core.paths import Paths
from taos_core.util import TaosError


class JournalCheckpoint(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = self.root / "history.jsonl"
        self.receipt = self.root / "trusted.json"

    def test_exact_bytes_match_independent_hash_and_prefix_extends(self):
        initial = '{"value":"café\u2028line"}\r\n'.encode() + b'{"v":1}'
        self.log.write_bytes(initial)
        journal.checkpoint(self.log, self.receipt)
        witness = json.loads(self.receipt.read_bytes())
        self.assertEqual(witness, {"schema": "TAOS_JOURNAL_CHECKPOINT_V1", "byte_length": len(initial),
                                   "sha256": hashlib.sha256(initial).hexdigest()})
        store.append_jsonl(self.log, {"v": 2})
        result = journal.verify(self.log, self.receipt)
        self.assertEqual(result, {"verified_bytes": len(initial), "appended_bytes": self.log.stat().st_size - len(initial)})
        self.assertEqual(list(journal.verified_rows(self.log, self.receipt))[-1], {"v": 2})
        copy = self.root / "portable-copy"
        copy.write_bytes(self.log.read_bytes())
        self.assertEqual(journal.verify(copy, self.receipt), result)

    def test_parseable_rewrites_deletions_and_reordering_are_refused(self):
        rows = [b'{"n":1}\n', b'{"n":2}\n', b'{"n":3}\n']
        original = b"".join(rows)
        self.log.write_bytes(original)
        journal.checkpoint(self.log, self.receipt)
        for damaged in (original.replace(b"2", b"9"), b"".join(rows[:-1]), b"".join(rows[::-1]),
                        rows[0]+original, original.replace(b'":', b'": ', 1)):
            with self.subTest(damaged=damaged):
                self.log.write_bytes(damaged)
                self.assertTrue(store.read_jsonl(self.log))
                with self.assertRaises(TaosError):
                    journal.verify(self.log, self.receipt)
        self.log.write_bytes(original + rows[-1])
        self.assertEqual(journal.verify(self.log, self.receipt)["appended_bytes"], len(rows[-1]))

    def test_bad_seam_and_torn_later_record_are_reported_after_prefix_matches(self):
        self.log.write_bytes(b'{"a":1}')
        journal.checkpoint(self.log, self.receipt)
        for suffix in (b'{"joined":2}\n', b'\n{"partial":', b'\n[\xff]\n'):
            with self.subTest(suffix=suffix):
                self.log.write_bytes(b'{"a":1}' + suffix)
                with self.assertRaisesRegex(TaosError, "prefix matches"):
                    journal.verify(self.log, self.receipt)
        self.log.write_bytes(b'{"a":1}\n{"late":2}')
        self.assertEqual(journal.verify(self.log, self.receipt)["verified_bytes"], 7)

    def test_issue_requires_complete_records_and_never_replaces_a_witness(self):
        for damaged in (b'{"done":1}\n{"torn":', b'null\n', b'{bad}\n{"valid":2}\n'):
            self.log.write_bytes(damaged)
            with self.assertRaises(TaosError):
                journal.checkpoint(self.log, self.receipt)
            self.assertFalse(self.receipt.exists())
        self.log.write_bytes(b'{}\n')
        journal.checkpoint(self.log, self.receipt)
        saved = self.receipt.read_bytes()
        self.log.write_bytes(b'{"v":1}\n')
        with self.assertRaises(TaosError):
            journal.checkpoint(self.log, self.receipt)
        self.assertEqual(self.receipt.read_bytes(), saved)
        with self.assertRaises(TaosError):
            journal.verify(self.log, self.receipt)
        with self.assertRaises(TaosError):
            journal.checkpoint(self.log, self.log)
        self.assertEqual(self.log.read_bytes(), b'{"v":1}\n')

    def test_empty_checkpoint_and_bad_receipt_are_distinct(self):
        with self.assertRaises(TaosError):
            journal.checkpoint(self.log, self.receipt)
        self.log.touch()
        witness = journal.checkpoint(self.log, self.receipt)
        self.log.write_bytes(b'{"new":1}\n')
        self.assertEqual(journal.verify(self.log, self.receipt), {"verified_bytes": 0, "appended_bytes": 10})
        for bad in (None, {}, dict(witness, byte_length=True), dict(witness, byte_length=-1),
                    dict(witness, sha256="xyz"), dict(witness, schema="unrecognized")):
            self.receipt.write_text(json.dumps(bad))
            with self.assertRaises(TaosError):
                journal.verify(self.log, self.receipt)
        self.receipt.write_bytes(b"{")
        with self.assertRaises(TaosError):
            journal.verify(self.log, self.receipt)
        self.log.write_text(json.dumps(witness))
        with self.assertRaises(TaosError):
            journal.verify(self.log, self.log)

    def test_interrupted_publication_leaves_no_partial_witness(self):
        self.log.write_bytes(b'{"ok":1}\n')
        with patch.object(journal.os, "link", side_effect=OSError("publication interrupted")):
            with self.assertRaises(TaosError):
                journal.checkpoint(self.log, self.receipt)
        self.assertEqual(list(self.root.iterdir()), [self.log])
        journal.checkpoint(self.log, self.receipt)
        self.assertEqual(journal.verify(self.log, self.receipt)["appended_bytes"], 0)

    def test_filtered_event_cli_refuses_an_edit_outside_the_selected_rows(self):
        paths = Paths(self.root)
        events.emit(paths, "old", "system", value=1)
        launcher = [sys.executable, str(REPO / "taos"), "--home", str(self.root)]
        def cli(*args):
            return subprocess.run(launcher+list(args), capture_output=True, text=True)
        issued = cli("journal", "checkpoint", str(paths.events_file), str(self.receipt))
        self.assertEqual(issued.returncode, 0, issued.stderr)
        events.emit(paths, "later", "system", value=2)
        args = ("events", "--type", "later", "--limit", "1", "--json", "--checkpoint", str(self.receipt))
        good = cli(*args)
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual([r["value"] for r in json.loads(good.stdout)], [2])
        raw = paths.events_file.read_bytes()
        paths.events_file.write_bytes(raw.replace(b'"value": 1', b'"value": 0', 1))
        for result in (cli(*args), cli("journal", "verify", str(paths.events_file), str(self.receipt))):
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_verified_replay_releases_the_writer_lock_and_retains_the_matched_snapshot(self):
        self.log.write_bytes(b'{"v":1}\n{"v":2}\n')
        journal.checkpoint(self.log, self.receipt)
        reader = journal.verified_rows(self.log, self.receipt)
        with self.log.open("rb") as competing:
            self.assertEqual(next(reader), {"v": 1})
            fcntl.flock(competing, fcntl.LOCK_EX | fcntl.LOCK_NB)
            replacement = self.root / "replacement"
            replacement.write_bytes(b'{"v":99}\n')
            os.replace(replacement, self.log)
            self.assertEqual(list(reader), [{"v": 2}])
        with self.assertRaises(TaosError):
            journal.verify(self.log, self.receipt)

    def test_reported_rows_survive_an_in_place_rewrite_after_the_first_yield(self):
        middle = b'{"padding":"' + b'x' * (2**20) + b'"}\n'
        last = b'{"v":2}\n'
        self.log.write_bytes(b'{"v":1}\n' + middle + last)
        journal.checkpoint(self.log, self.receipt)
        reader = journal.verified_rows(self.log, self.receipt)
        self.assertEqual(next(reader), {"v": 1})
        with self.log.open("r+b") as edit:
            edit.seek(-len(last), os.SEEK_END)
            edit.write(b'{"v":9}\n')
        self.assertEqual(list(reader)[-1], {"v": 2})
        with self.assertRaises(TaosError):
            journal.verify(self.log, self.receipt)

    def test_independent_digest_must_end_at_a_complete_record_or_blank(self):
        raw = b'{"a":0}\n{"amount":1299}\n'
        self.log.write_bytes(raw)
        self.receipt.write_text(json.dumps({"schema":journal.SCHEMA, "byte_length":20,
                                            "sha256":hashlib.sha256(raw[:20]).hexdigest()}))
        for read in (lambda: journal.verify(self.log, self.receipt),
                     lambda: list(journal.verified_rows(self.log, self.receipt))):
            with self.assertRaisesRegex(TaosError, "inside a journal record"):
                read()
