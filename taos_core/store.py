"""Durable-file primitives: time, hashing, atomic writes, the single lock."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterable, Iterator, List, Optional

from .util import TaosError

TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_LOCAL = threading.local()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime(TS_FORMAT)


def parse_ts(ts: str) -> datetime:
    try:
        return datetime.strptime(str(ts), TS_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        cleaned = str(ts).replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(cleaned)
        except ValueError:
            raise TaosError("unparseable timestamp: {0!r}".format(ts))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)


def age_hours(ts: str, now: Optional[str] = None) -> float:
    reference = parse_ts(now) if now else datetime.now(timezone.utc)
    return (reference - parse_ts(ts)).total_seconds() / 3600.0


def age_days(ts: str, now: Optional[str] = None) -> float:
    return age_hours(ts, now) / 24.0


def shift_hours(ts: str, hours: float) -> str:
    return (parse_ts(ts) + timedelta(hours=hours)).strftime(TS_FORMAT)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    import hashlib

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    path = Path(path)
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaosError("cannot read {0}: {1}".format(path, exc))


def atomic_write_json(path: Path, value: Any, mode: int = 0o600) -> None:
    atomic_write_text(
        Path(path),
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        mode=mode,
    )


def write_numbered_receipt(directory: Path, stem: str, value: Any) -> Path:
    """Append a JSON receipt while the caller holds the record's writer lock."""
    path = directory / (stem + ".json")
    serial = 1
    while path.exists():
        serial += 1
        path = directory / f"{stem}_{serial}.json"
    atomic_write_json(path, value)
    return path


def atomic_write_text(path: Path, text: str, mode: int = 0o644) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _last_record(handle: BinaryIO) -> bytes:
    """Read backward through the last nonblank record and trailing whitespace."""
    position = handle.seek(0, os.SEEK_END)
    pieces = []
    while position:
        size = min(position, 8192)
        position -= size
        handle.seek(position)
        block = handle.read(size)
        if not pieces:
            block = block.rstrip(b" \t\r\n")
            if not block:
                continue
        _, delimiter, tail = block.rpartition(b"\n")
        pieces.append(tail)
        if delimiter:
            break
    return b"".join(reversed(pieces))


def _record(raw: bytes) -> Dict[str, Any]:
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise TypeError("expected a JSON object")
    return value


def append_jsonl(path: Path, row: Dict[str, Any]) -> None:
    path = Path(path)
    if not isinstance(row, dict):
        raise TaosError("a journal record must be a JSON object")
    encoded = (json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Event notes and telemetry can write without taking the workspace lock.
    with path.open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        tail = _last_record(handle)
        if tail:
            try:
                _record(tail)
            except (ValueError, TypeError) as exc:
                raise TaosError(f"{path}: last record is damaged; append refused. "
                                "Preserve this file and recover from a verified copy.") from exc
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                encoded = b"\n" + encoded
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())


def iter_jsonl(path: Path, *, require_complete: bool = False) -> Iterator[Dict[str, Any]]:
    """Read UTF-8 objects framed by LF. Prefix readers tolerate a torn final fragment."""
    path = Path(path)
    if not path.is_file():
        return
    with path.open("rb") as handle:
        yield from jsonl_rows(handle, path, require_complete=require_complete)


def jsonl_rows(lines: Iterable[bytes], path: Path, *, require_complete: bool) -> Iterator[Dict[str, Any]]:
    """Decode physical records from the caller's open journal snapshot."""
    for number, raw in enumerate(lines, start=1):
        if not raw.strip(b" \t\r\n"):
            continue
        try:
            row = _record(raw)
        except ValueError as exc:
            if not require_complete and not raw.endswith(b"\n"):
                return
            raise TaosError(f"{path} line {number} is not valid UTF-8 JSON: {exc}") from exc
        except TypeError as exc:
            raise TaosError(f"{path} line {number}: {exc}") from exc
        yield row


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return list(iter_jsonl(path))


def torn_last_line(path: Path) -> bool:
    """Does the last nonblank physical record fail to decode as a UTF-8 JSON object?"""
    path = Path(path)
    if not path.is_file():
        return False
    with path.open("rb") as handle:
        raw = _last_record(handle)
    if not raw:
        return False
    try:
        _record(raw)
    except (ValueError, TypeError):
        return True
    return False


@contextmanager
def locked(paths, timeout: float = 15.0) -> Iterator[None]:
    """Single-writer lock over the whole state directory.

    Re-entrant within a process: nested `locked()` blocks are no-ops.
    """
    depth = getattr(_LOCAL, "depth", 0)
    if depth:
        _LOCAL.depth = depth + 1
        try:
            yield
        finally:
            _LOCAL.depth -= 1
        return

    paths.ensure_state()
    lock_path = Path(paths.lock_file)
    deadline = time.time() + timeout
    handle = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() > deadline:
                    raise TaosError("Another taos command is writing the record right now ({0} is held). "
                                    "Wait for it to finish, then run this again.".format(lock_path))
                time.sleep(0.05)
        _LOCAL.depth = 1
        try:
            yield
        finally:
            _LOCAL.depth = 0
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)
