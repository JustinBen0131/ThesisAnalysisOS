"""Compare a JSONL journal to an independently retained witness of its earlier bytes."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from collections import deque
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


def _witness(receipt):
    witness = read_json(receipt)
    if not isinstance(witness, dict) or witness.get("schema") != SCHEMA:
        raise TaosError(f"missing or unrecognized journal checkpoint: {receipt}")
    length, expected = witness.get("byte_length"), witness.get("sha256")
    if (type(length) is not int or length < 0 or not isinstance(expected, str)
            or not re.fullmatch("[0-9a-f]{64}", expected)):
        raise TaosError(f"invalid byte length or SHA-256 in checkpoint: {receipt}")
    return length, expected


def _checked_read(path, receipt, collect):
    """Internal collectors exhaust the rows into a private result. Only a successful check releases it."""
    with _locked_reader(path) as stream:
        if receipt.is_file() and os.path.samestat(os.fstat(stream.fileno()), receipt.stat()):
            raise TaosError("supply a checkpoint retained separately from the journal")
        length, expected = _witness(receipt)
        digest = hashlib.sha256()
        total = 0
        boundary_error = None

        def measured_lines():
            nonlocal total, boundary_error
            for raw in stream:
                remaining = length - total
                total += len(raw)
                if remaining > 0:
                    prefix = raw[:remaining]
                    digest.update(prefix)
                    if remaining < len(raw):
                        # At issuance this physical line ended here. It must already
                        # have been a complete object or blank, even without its LF.
                        try:
                            next(jsonl_rows([prefix], path, require_complete=True), None)
                        except TaosError as exc:
                            boundary_error = exc
                yield raw

        lines = measured_lines()
        malformed = None

        def decoded_rows():
            nonlocal malformed
            try:
                yield from jsonl_rows(lines, path, require_complete=True)
            except TaosError as exc:
                malformed = exc
                # Finish measuring even when a rewrite prevents JSON parsing.
                deque(lines, maxlen=0)

        result = collect(decoded_rows())
        if total < length:
            raise TaosError(f"journal is shorter than its checkpoint ({total} of {length} witnessed bytes)")
        if digest.hexdigest() != expected:
            raise TaosError(f"journal contents differ within the first {length} witnessed bytes")
        if boundary_error is not None:
            raise TaosError("checkpoint ends inside a journal record") from boundary_error
        if malformed is not None:
            raise TaosError(f"witnessed prefix matches, but the current journal is malformed: {malformed}") from malformed
    return result, {"verified_bytes": length, "appended_bytes": total - length}


def verified_rows(path: Path, receipt: Path):
    """Expose the decoded snapshot only after its measured bytes match the witness."""
    rows, _ = _checked_read(path, receipt, list)
    yield from rows


def verify(path: Path, receipt: Path) -> dict:
    _, counts = _checked_read(path, receipt, lambda rows: deque(rows, maxlen=0))
    return counts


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
