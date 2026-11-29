"""Compare a JSONL journal to an independently retained witness of its earlier bytes."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .store import canonical_json, jsonl_rows, read_json
from .util import TaosError

SCHEMA = "TAOS_JOURNAL_CHECKPOINT_V1"


@contextmanager
def _locked_reader(path):
    if not path.is_file():
        raise TaosError(f"missing or non-regular journal: {path}")
    try:
        with path.open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            yield stream
    except OSError as exc:
        raise TaosError(f"cannot read journal {path}: {exc}") from exc


def checkpoint(path: Path, receipt: Path) -> dict:
    """Witness the raw bytes of complete records. Publish a new receipt without replacing one."""
    digest = hashlib.sha256()
    with _locked_reader(path) as stream:
        def measured_lines():
            for raw in stream:
                digest.update(raw)
                yield raw

        for _ in jsonl_rows(measured_lines(), path, require_complete=True):
            pass
        witness = {"schema": SCHEMA, "byte_length": stream.tell(), "sha256": digest.hexdigest()}

    try:
        with tempfile.NamedTemporaryFile(dir=receipt.parent) as draft:
            draft.write((canonical_json(witness) + "\n").encode("ascii"))
            draft.flush()
            os.fsync(draft.fileno())
            os.link(draft.name, receipt)
    except FileExistsError as exc:
        raise TaosError(f"checkpoint destination already exists: {receipt}") from exc
    except OSError as exc:
        raise TaosError(f"cannot save checkpoint {receipt}: {exc}") from exc
    return witness


@contextmanager
def _matched(path, receipt):
    if path.is_file() and receipt.is_file() and path.samefile(receipt):
        raise TaosError("supply a checkpoint retained separately from the journal")
    witness = read_json(receipt)
    if not isinstance(witness, dict) or witness.get("schema") != SCHEMA:
        raise TaosError(f"missing or unrecognized journal checkpoint: {receipt}")
    length, expected = witness.get("byte_length"), witness.get("sha256")
    if (type(length) is not int or length < 0 or not isinstance(expected, str)
            or not re.fullmatch("[0-9a-f]{64}", expected)):
        raise TaosError(f"invalid byte length or SHA-256 in checkpoint: {receipt}")
    with _locked_reader(path) as stream:
        size = os.fstat(stream.fileno()).st_size
        if size < length:
            raise TaosError(f"journal is shorter than its checkpoint ({size} of {length} witnessed bytes)")
        digest = hashlib.sha256()
        remaining = length
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise TaosError("journal ended before the witnessed prefix")
            digest.update(chunk)
            remaining -= len(chunk)
        if digest.hexdigest() != expected:
            raise TaosError(f"journal contents differ within the first {length} witnessed bytes")
        stream.seek(0)
        yield stream, length, size - length


def verified_rows(path: Path, receipt: Path):
    """Replay from the same locked descriptor whose prefix matched the supplied checkpoint."""
    with _matched(path, receipt) as (stream, _, _):
        yield from jsonl_rows(stream, path, require_complete=True)


def verify(path: Path, receipt: Path) -> dict:
    with _matched(path, receipt) as (stream, witnessed, appended):
        try:
            for _ in jsonl_rows(stream, path, require_complete=True):
                pass
        except TaosError as exc:
            raise TaosError(f"witnessed prefix matches, but the current journal is malformed: {exc}") from exc
    return {"verified_bytes": witnessed, "appended_bytes": appended}


def register(subparsers):
    journal = subparsers.add_parser("journal", help="witness journal bytes and verify them after later appends")
    actions = journal.add_subparsers(dest="journal_action", required=True)
    for name, action, help_text in (
        ("checkpoint", checkpoint, "save a new receipt for the journal's current bytes"),
        ("verify", verify, "check the witnessed prefix and read the current journal"),
    ):
        command = actions.add_parser(name, help=help_text)
        command.add_argument("journal", type=Path, help="local UTF-8 JSONL journal")
        command.add_argument("receipt", type=Path, help="separately retained checkpoint file")
        command.set_defaults(func=_command, journal_operation=action)


def _command(args, paths):
    print(json.dumps(args.journal_operation(args.journal, args.receipt), sort_keys=True))
    return 0
