"""Gates: the commands that must pass before work is called reviewable.

The human configures them once (tests, lint, a numerical check). An agent
runs them with `taos gate run`. Each result is recorded with what it stood
on: the files it depends on and its own definition. Later, the result holds
for exactly as long as those are the same. A pass from last month still holds
if nothing it tested has changed; a pass from a minute ago is stale if a file
was edited since.

A gate may name the domains it depends on (`"depends_on": ["inputs", "code"]`,
with the domains declared under `"basis"` in the config). Then a change
elsewhere leaves it standing, and a change that no domain claims makes it
unknown. A gate that depends on something no file records (a service, the
clock) can say `"max_age_hours"`.

A gate may say `"isolated": true`. Then it runs in an empty folder that holds
only the files its result is filed under. A file it did not declare is not
there to be read, so the result cannot be reused wrongly, and what the check
writes is discarded. It also sees a fixed environment, and where the machine
can do it (macOS today) the network and the rest of the workspace are closed
to it. The record says which of these were in force. A gate that says
`"isolated": "strict"` does not run where they cannot all be. The check is told
too: `TAOS_ISOLATED` names what was closed, and a run that was not isolated
never carries it. A check whose answer is only as good as the list of files it
read can ask for that word and refuse to pass without it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import basis
from . import config as config_mod
from . import events as events_mod
from . import page, plain
from . import tasks as tasks_mod
from .paths import Paths
from .plain import shell
from .store import (age_hours, atomic_write_json, canonical_json, locked, parse_ts, read_json,
                    sha256_file, sha256_text, utc_now, write_numbered_receipt)
from .util import TaosError

TAIL_LINES = 25
KNOWN = "gate_results.json"   # every check result, filed under the check and the bytes it read
KEEP_KNOWN = 500


def _gates_dir(paths: Paths) -> Path:
    directory = paths.state / "gates"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _workspace_for(paths: Paths, task: Dict[str, Any], override: Optional[str]) -> Path:
    """The task's worktree when it exists, else its workspace, else primary, else home."""
    if override:
        return Path(override).expanduser()
    if task.get("worktree") and Path(task["worktree"]).is_dir():
        return Path(task["worktree"])
    if task.get("workspace") and Path(task["workspace"]).is_dir():
        return Path(task["workspace"])
    config = config_mod.load_soft(paths)
    for workspace in config.get("workspaces") or []:
        if workspace.get("primary") and Path(workspace["path"]).is_dir():
            return Path(workspace["path"])
    return paths.home


def _settings(paths: Paths) -> Dict[str, Any]:
    value = config_mod.load_soft(paths).get("basis")
    return value if isinstance(value, dict) else {}


def _name(gate: Dict[str, Any]) -> str:
    return str(gate.get("name") or gate["command"])


def _depends(gate: Dict[str, Any]) -> Optional[List[str]]:
    value = gate.get("depends_on")
    return sorted({str(item) for item in value}) if isinstance(value, list) and value else None


def _isolation(gate: Dict[str, Any]) -> Any:
    """How far a gate asks to be closed off: None, True, or "strict"."""
    value = gate.get("isolated")
    return value if value is True or value == "strict" else None


def _definition(gate: Dict[str, Any], settings: Optional[Dict[str, Any]] = None, legacy: bool = False) -> str:
    """What makes two checks the same check: what they run and what they say they read.

    The bytes a result stood on are kept with the result, one digest per domain. So how the domains are drawn is
    not part of the check: redrawing a domain the check does not name changes no digest it was filed under, and
    redrawing one it names changes that digest. `legacy` is the definition written before this was understood,
    which also hashed every basis setting; results recorded under it are still read."""
    said: Dict[str, Any] = {"command": str(gate["command"]), "depends_on": _depends(gate)}
    if legacy:
        said["basis"] = settings if isinstance(settings, dict) else {}
    if _isolation(gate):
        said["isolated"] = _isolation(gate)
        said["input_copy"] = "verified"  # Older runs shared storage with the project files.
    return sha256_text(canonical_json(said))


def definitions(gate: Dict[str, Any], settings: Dict[str, Any]) -> Tuple[str, str]:
    """Every definition a recorded result of this check may carry: today's, and the one older records were given."""
    return _definition(gate), _definition(gate, settings, legacy=True)


def filing(depends: Optional[List[str]], snap: Dict[str, Any]) -> Dict[str, str]:
    """The bytes a result is filed under, where tasks share results and where a closure keeps its checks.

    A check that names its domains is filed under those domains and the files no domain claims. A check that
    names none reads the whole workspace, so it is filed under the files themselves: the same files are the same
    question however they are grouped."""
    if depends is None:
        every = basis.whole(snap)
        if every is not None:
            return {basis.WORKSPACE: every}
    return basis.digests(snap, depends)


STOPPED_EXIT = 124      # what the runner writes for a check it stops at the time limit
REFUSED_EXIT = 125      # what the runner writes for an isolated check it could not start


class _Stopped(str):
    """The tail of a run the runner ended itself. The words say why. The type says the command gave no exit status,
    which the number 124 cannot say: a command may finish with 124 on its own, and that one did give its answer."""


class _Refused(str):
    """The reason the runner never started an isolated check. The type says no command ran, which the number 125
    cannot say: a command may end with 125 on its own."""


def _execute(command: str, cwd: Path, timeout: int, env: Optional[Dict[str, str]] = None,
             prefix: Optional[List[str]] = None) -> Tuple[int, str]:
    if env is None:      # an open run keeps the caller's environment, except the word that says a run was isolated
        env = {name: value for name, value in os.environ.items() if name != ISOLATED}
    try:
        if prefix:
            process = subprocess.run(prefix + ["/bin/sh", "-c", command], cwd=str(cwd), env=env, capture_output=True,
                                     text=True, timeout=timeout)
        else:
            process = subprocess.run(command, shell=True, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return STOPPED_EXIT, _Stopped("timed out after {0}s".format(timeout))
    return process.returncode, "\n".join((process.stdout + process.stderr).splitlines()[-TAIL_LINES:])


KEPT = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "SYSTEMROOT", "COMSPEC", "PATHEXT")   # what a command needs in order to start
ISOLATED = "TAOS_ISOLATED"   # tells an isolated check what was closed to it: files, environment, network, workspace
SANDBOX = "/usr/bin/sandbox-exec"
_CLOSES: Dict[str, bool] = {}


def _fixed_environment(home: Path, tmp: Path, closed: Optional[List[str]] = None) -> Dict[str, str]:
    """What an isolated check sees of the environment: where programs are, the locale, an empty home, and
    `TAOS_ISOLATED`, the list of what was closed to it.

    A variable the check needs is written into its command (`SEED=7 python3 fit.py`),
    where it is part of what the check is, so changing it asks the question again.
    """
    env = {name: os.environ[name] for name in KEPT if name in os.environ}
    env.update({"HOME": str(home), "TMPDIR": str(tmp), "TMP": str(tmp), "TEMP": str(tmp),
                ISOLATED: " ".join(closed or [])})
    return env


def _closed(workspace: Path, scratch: Path) -> Optional[List[str]]:
    """The command prefix that closes the network and the workspace outside `scratch`, where this machine has one.

    macOS has one. The interpreter and the folders on PATH may lie inside the
    workspace (a virtual environment), so those stay readable.
    """
    if sys.platform != "darwin" or not os.access(SANDBOX, os.X_OK):
        return None
    real = os.path.realpath
    shut = real(str(workspace))
    opened = {real(str(scratch))}
    for entry in [sys.prefix, sys.base_prefix] + os.environ.get("PATH", "").split(os.pathsep):
        path = real(entry) if entry else ""
        if path.startswith(shut + os.sep):
            opened.add(path)
            if os.path.dirname(path) != shut:
                opened.add(os.path.dirname(path))      # `.venv/bin` needs `.venv`
    quoted = lambda path: '(subpath "{0}")'.format(path.replace("\\", "\\\\").replace('"', '\\"'))  # noqa: E731
    return [SANDBOX, "-p", "(version 1)(allow default)(deny network*)(deny file-read-data {0})(allow file-read-data {1})".format(
        quoted(shut), " ".join(quoted(path) for path in sorted(opened)))]


TRIAL = """import socket, sys
reached = []
try:
    open(sys.argv[1]).read()
    reached.append("file")
except OSError:
    pass
try:
    socket.create_connection(("127.0.0.1", int(sys.argv[2])), timeout=2).close()
    reached.append("network")
except OSError:
    pass
print("reached", *reached)
"""


def closes() -> bool:
    """Whether that prefix really closes both, found once by trying: a file outside, and a socket that is listening."""
    if "answer" not in _CLOSES:
        outside, inside = Path(tempfile.mkdtemp(prefix="taos-outside-")), Path(tempfile.mkdtemp(prefix="taos-inside-"))
        listener = socket.socket()
        try:
            prefix = _closed(outside, inside)
            (outside / "canary").write_text("canary\n", encoding="utf-8")
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            done = prefix and subprocess.run(
                prefix + [sys.executable, "-c", TRIAL, str(outside / "canary"), str(listener.getsockname()[1])],
                cwd=str(inside), capture_output=True, text=True, timeout=30)
            _CLOSES["answer"] = bool(done) and done.returncode == 0 and done.stdout.strip() == "reached"
        except (OSError, subprocess.SubprocessError):
            _CLOSES["answer"] = False
        finally:
            listener.close()
            shutil.rmtree(str(outside), ignore_errors=True)
            shutil.rmtree(str(inside), ignore_errors=True)
    return _CLOSES["answer"]


def _isolated(cwd: Path, snap: Dict[str, Any], filed: Dict[str, str], command: str, timeout: int,
              strict: bool = False) -> Tuple[int, str, List[str]]:
    """Run a check where only the files its result is filed under exist.

    A result is reused for as long as the bytes it is filed under are the
    same. Copy each selected file into an empty folder and verify its bytes
    against the saved input hash before running the check there. Changes
    within that folder are discarded when the command finishes.

    Three more ways to read something else are closed where they can be. The
    environment is fixed everywhere. The network and the rest of the workspace
    (reached by its absolute path) are closed where the machine has a way,
    which `closes()` finds by trying. Returns the exit code, the tail, and
    what was closed, so the record never says more than was in force.
    """
    if not snap.get("complete"):
        return REFUSED_EXIT, _Refused("cannot isolate: {0}".format(snap.get("reason") or "the workspace could not be read")), []
    inputs: Dict[str, str] = {}
    for domain in filed:
        entry = (snap.get("domains") or {}).get(domain)
        if entry and entry.get("files") is None:
            return REFUSED_EXIT, _Refused("cannot isolate: {0} holds {1} files, too many to place; split the domain".format(
                domain, entry.get("count"))), []
        inputs.update((entry or {}).get("files") or {})
    root = Path(tempfile.mkdtemp(prefix="taos-isolated-"))
    scratch, home, tmp = root / "work", root / "home", root / "tmp"
    prefix = _closed(cwd, root) if closes() else None
    if prefix is None and strict:
        shutil.rmtree(str(root), ignore_errors=True)
        return REFUSED_EXIT, _Refused(
            "cannot isolate strictly: this machine has no way to close the network and the rest of the workspace"), []
    closed = ["files", "environment"] + (["network", "workspace"] if prefix else [])
    try:
        for folder in (scratch, home, tmp):
            folder.mkdir()
        for name, expected in sorted(inputs.items()):
            target = scratch / name
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(cwd / name, target)
                if sha256_file(target) != expected:
                    return REFUSED_EXIT, _Refused("cannot isolate: an input changed while preparing the check: " + name), []
            except OSError as error:
                return REFUSED_EXIT, _Refused("cannot isolate: could not prepare {0}: {1}".format(name, error)), []
        code, tail = _execute(command, scratch, timeout, env=_fixed_environment(home, tmp, closed), prefix=prefix)
    finally:
        shutil.rmtree(str(root), ignore_errors=True)
    if isinstance(tail, _Stopped):          # ended at the time limit: it found nothing missing, it did not finish
        return code, tail, closed
    if code != 0:
        called = {basis.UNDECLARED: "the files no domain claims", basis.WORKSPACE: "the files git lists in the workspace"}
        there = [name for name in sorted(filed, key=lambda name: (name in called, name))
                 if ((snap.get("domains") or {}).get(name) or {}).get("count")]
        named = ", ".join(name for name in there if name not in called)
        rest = " and ".join(called[name] for name in there if name in called)
        tail = (tail + "\n" if tail else "") + ("isolated: it could read only {0}. A file it could not find is one "
                                                "it did not declare.").format(" and ".join(part for part in (named, rest) if part) or "nothing")
        tail += "\nalso closed to it: " + ", ".join(["the environment"] + (["the network", "the rest of the workspace"] if prefix else []))
    return code, tail, closed


def _where(paths: Paths, task: Dict[str, Any], record: Optional[Dict[str, Any]]) -> Path:
    """Where the work is now: the task's own lane, else where it was last checked."""
    own = task.get("worktree") or task.get("workspace")
    if own and Path(own).is_dir():
        return Path(own)
    if record and record.get("workspace") and Path(record["workspace"]).is_dir():
        return Path(record["workspace"])
    return _workspace_for(paths, task, None)


def _key(definition: str, digests: Dict[str, str]) -> str:
    """A check and the exact bytes it reads. Two tasks asking the same question of the same files share the answer."""
    return sha256_text(canonical_json([definition, digests]))


def _known(paths: Paths) -> Dict[str, Any]:
    data = read_json(paths.state / KNOWN, None)
    return data if isinstance(data, dict) else {}


UNFINISHED = "its last run was stopped at its {0} before it finished, so it has no outcome; run it again"
NOT_STARTED = "its last run never started the command ({0}), so it has no outcome"
UNTOLD = ("recorded with exit status {0} before the runner said whether a check had finished or {1}; which it was "
          "cannot be reconstructed, so it has no outcome; run it again")
ALSO_THE_RUNNERS = {STOPPED_EXIT: "been stopped at its time limit", REFUSED_EXIT: "never been started"}


def _no_outcome(result: Dict[str, Any]) -> Optional[str]:
    """Why a recorded run settled nothing, or None when the command ran to an exit status of its own.

    Two numbers each stand for two things: the runner writes one for a check it stopped and the other for an isolated
    check it could not start, and a command may end with either by itself. A record made now says which: the cause
    when the runner stopped the check or never started it, a mark when the command finished. A record made before
    these were written says none of it. Reading that one as a failed test would assert something nobody observed,
    so it reads as what it is, undetermined. The record itself is left as it was written."""
    if result.get("unfinished"):
        return UNFINISHED.format(result["unfinished"])
    if result.get("not_started"):
        return NOT_STARTED.format(result["not_started"])
    code = result.get("exit")
    if result.get("finished") or code not in ALSO_THE_RUNNERS:
        return None
    if code == REFUSED_EXIT and not result.get("isolated"):
        return None         # the runner refuses only an isolated check, so in the open this was the command's own
    return UNTOLD.format(code, ALSO_THE_RUNNERS[code])


def _judge(gate: Dict[str, Any], result: Dict[str, Any], own: bool) -> Dict[str, Any]:
    """A result that ran on the files as they are now: is it a pass, and is it inside any limit the gate sets?"""
    settled_nothing = _no_outcome(result)
    if settled_nothing:
        return basis.verdict(basis.UNKNOWN, settled_nothing)
    limit = gate.get("max_age_hours")
    if isinstance(limit, (int, float)) and age_hours(result["ran_at"]) > float(limit):
        return basis.verdict(basis.STALE, "older than its limit of {0:g} h".format(limit))
    if result.get("exit") != 0:
        return basis.verdict(basis.FAILS, "exit {0} on the files as they are now".format(result.get("exit")))
    whose = "" if own or not result.get("task") else " for {0}".format(result["task"])
    how = " with only the files it declared present" if result.get("isolated") else ""
    if "network" in (result.get("closed") or []):
        how += ", and the network and the rest of the workspace closed"
    return basis.verdict(basis.HOLDS, "passed {0}{1}{2}; nothing it tested has changed".format(result["ran_at"], whose, how))


def latest(paths: Paths, task_id: str) -> Optional[Dict[str, Any]]:
    directory = paths.state / "gates"
    if not directory.is_dir():
        return None
    files = sorted(directory.glob("{0}_*.json".format(task_id)), key=_run_order)
    if not files:
        return None
    data = read_json(files[-1], None)
    return data if isinstance(data, dict) else None


def _run_order(path: Path) -> Tuple[str, int]:
    """Runs in the order they were made: by their second, then by their number within it.

    Sorting the names as text puts `_10` before `_2`, so the tenth run in one second would hide behind the ninth."""
    stamp, _, serial = path.stem.rpartition("_")
    if serial.isdigit():
        return stamp.rpartition("_")[2], int(serial)
    return serial, 1


def standing(paths: Paths, task_id: str, snap: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """One verdict per configured gate: has it passed on the files as they are now?

    A result belongs to the bytes it tested, not to the task that asked. When
    this exact check has run on exactly these files, that result is the
    answer, whichever task ran it. Otherwise the task's own last run says
    what has changed since.
    """
    gates = config_mod.gates(paths)
    if not gates:
        return []
    task = tasks_mod.TaskStore(paths).get(task_id)
    record = latest(paths, task["id"])
    settings = _settings(paths)
    if snap is None:
        snap = basis.snapshot(_where(paths, task, record), settings)
    results = {result.get("name"): result for result in (record or {}).get("results", [])}
    same = {result.get("definition"): result for result in (record or {}).get("results", []) if result.get("definition")}
    kept = (record or {}).get("snapshot") or {}
    known = _known(paths) if snap.get("complete") else {}
    out = []
    for gate in gates:
        mine = definitions(gate, settings)
        places = [filing(_depends(gate), snap), basis.digests(snap, _depends(gate))] if known else []   # today's, then the older filing
        shared = next((known[key] for key in (_key(one, place) for place in places for one in mine) if key in known), None)
        # Two checks may share one command. A result answers for every check with that exact definition, under its
        # own name, so a run recorded under the other name is still this check's run.
        own = results.get(_name(gate)) or same.get(mine[0]) or same.get(mine[1])
        if shared is not None and own is not None and _no_outcome(shared):
            shared = None       # a stored copy that settled nothing answers for nobody; the task's own run says more
        result = shared or own
        undeclared = sorted(set(_depends(gate) or []) - set(settings.get("domains") or {}))
        if undeclared:
            verdict = basis.verdict(basis.UNKNOWN, "it depends on {0}, which basis.domains in the config does not declare".format(
                ", ".join(undeclared)))
        elif shared is not None:
            verdict = _judge(gate, shared, shared.get("task") == task["id"])
        elif record is None:
            verdict = basis.verdict(basis.UNKNOWN, "never run for this task")
        elif result is None:
            verdict = basis.verdict(basis.UNKNOWN, "not part of the latest run")
        elif "basis" not in result:
            verdict = basis.verdict(basis.UNKNOWN, "recorded before results were bound to what they tested; run it again")
        elif not kept.get("complete", True):
            verdict = basis.verdict(basis.UNKNOWN, kept.get("reason") or "the workspace could not be read when it ran")
        elif _no_outcome(result):               # nothing to hold, fail or lapse: the run settled nothing
            verdict = basis.verdict(basis.UNKNOWN, _no_outcome(result))
        elif result.get("definition") not in mine:
            verdict = basis.verdict(basis.STALE, "the check itself changed since it ran")
        elif result.get("changed_during_run"):
            verdict = basis.verdict(basis.UNKNOWN, "files it depends on changed while it ran: {0}".format(
                ", ".join(result["changed_during_run"][:basis.NAMED])))
        else:
            verdict = basis.compare(result["basis"], snap, listed=kept, declared=_depends(gate) is not None)
            if verdict["state"] == basis.HOLDS:
                verdict = _judge(gate, result, True)
        verdict["gate"] = _name(gate)
        verdict["ran_at"] = result.get("ran_at") if result else None
        verdict["result"] = result if verdict["state"] == basis.HOLDS else None
        out.append(verdict)
    return out


def closing(paths: Paths, task_id: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """What a task is closed under: a verdict for each check asked today, and the record a closure keeps of each.

    The record names a check by what it runs and what it says it reads, with the bytes it is filed under at this
    moment. A check that holds has passed on exactly those bytes. So the closure can be asked later whether they
    are still the same, after the check itself has been removed from the configuration or changed."""
    gates = config_mod.gates(paths)
    if not gates:
        return [], []
    task = tasks_mod.TaskStore(paths).get(task_id)
    snap = basis.snapshot(_where(paths, task, latest(paths, task["id"])), _settings(paths))
    verdicts = standing(paths, task["id"], snap)
    kept = [{"gate": _name(gate), "command": str(gate["command"]), "depends_on": _depends(gate),
             "definition": _definition(gate), "held": verdict["state"] == basis.HOLDS,
             "filed": filing(_depends(gate), snap) if snap.get("complete") else None}
            for gate, verdict in zip(gates, verdicts)]
    return verdicts, kept


def fresh_pass(paths: Paths, task_id: str, hours: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """The latest run, if every configured gate still holds. `hours` is accepted and ignored: age is not validity."""
    verdicts = standing(paths, task_id)
    if not verdicts or any(verdict["state"] != basis.HOLDS for verdict in verdicts):
        return None
    return latest(paths, task_id)


def run(paths: Paths, *, task_id: str, agent: str, workspace: Optional[str] = None, timeout: int = 1800,
        force: bool = False) -> Dict[str, Any]:
    """Run the gates that need running. A gate whose last pass still holds is reused, and the record says so."""
    config_mod.require_actor(paths, agent)
    gates = config_mod.gates(paths)
    if not gates:
        raise TaosError(NONE_CONFIGURED)
    store = tasks_mod.TaskStore(paths)
    task = store.get(task_id)
    cwd = _workspace_for(paths, task, workspace)
    if not cwd.is_dir():
        raise TaosError("The checks for {0} run in {1}, and that folder does not exist. Run them somewhere else: "
                        "taos gate run --task {0} --workspace <folder>".format(task["id"], shell(str(cwd))))

    settings = _settings(paths)
    before = basis.snapshot(cwd, settings)
    held = {} if force else {v["gate"]: v["result"] for v in standing(paths, task["id"], snap=before) if v.get("result")}

    results: List[Dict[str, Any]] = []
    ran: List[Dict[str, Any]] = []
    for gate in gates:
        name = _name(gate)
        if name in held:
            result = dict(held[name])   # this exact check already ran on exactly these files
            result["name"] = name       # recorded under the check it answers, even when another check shares its command
            result.setdefault("tail", "")
            result["reused_from"] = result.get("reused_from") or result["ran_at"]
            results.append(result)
            continue
        command = str(gate["command"])
        filed = basis.digests(before, _depends(gate))
        closed: List[str] = []
        if _isolation(gate):
            code, tail, closed = _isolated(cwd, before, filed, command, timeout, strict=_isolation(gate) == "strict")
        else:
            code, tail = _execute(command, cwd, timeout)
        result = {"name": name, "command": command, "exit": code, "tail": tail, "ran_at": utc_now(),
                  "depends_on": _depends(gate), "definition": _definition(gate, settings), "basis": filed}
        if _isolation(gate):
            result["isolated"] = True
            result["closed"] = closed
        if isinstance(tail, _Stopped):      # the runner ended it, so the command never gave an exit status
            result["unfinished"] = "time limit of {0}s".format(timeout)
        elif isinstance(tail, _Refused):    # the runner never started it, and says why
            result["not_started"] = str(tail)
        elif code in ALSO_THE_RUNNERS:      # the command's own answer, which the number alone would not show
            result["finished"] = True
        results.append(result)
        ran.append(result)

    if ran:
        after = basis.snapshot(cwd, settings)
        for result in ran:
            moved: List[str] = []
            for domain in result["basis"]:
                old, new = before["domains"].get(domain), after["domains"].get(domain)
                if (old or {}).get("sha256") != (new or {}).get("sha256"):
                    moved.extend(basis.differences(old, new) or [domain])
            if moved:
                result["changed_during_run"] = sorted(set(moved))

    ok = all(result["exit"] == 0 for result in results)
    reused = [result["name"] for result in results if result not in ran]
    record = {
        "schema": "TAOS_GATE_RUN_V2",
        "task_id": task["id"],
        "agent": agent,
        "ran_at": utc_now(),
        "workspace": str(cwd),
        "ok": ok,
        "results": results,
        "reused": reused,
        "snapshot": before,
    }
    stamp = parse_ts(record["ran_at"]).strftime("%Y%m%dT%H%M%SZ")
    with locked(paths):
        path = write_numbered_receipt(_gates_dir(paths), f"{task['id']}_{stamp}", record)
        if ran and before.get("complete"):
            known = _known(paths)
            for result in ran:                  # a run that settled nothing answers for nobody, so it is not kept as known
                if not result.get("changed_during_run") and not _no_outcome(result):
                    entry = {key: value for key, value in result.items() if key != "tail"}
                    entry.update(task=task["id"], receipt=paths.relative(path))
                    known[_key(result["definition"], filing(result.get("depends_on"), before))] = entry
            newest = sorted(known, key=lambda key: str(known[key].get("ran_at")))[-KEEP_KNOWN:]
            atomic_write_json(paths.state / KNOWN, {key: known[key] for key in newest})
    failed = ", ".join(r["name"] for r in results if r["exit"] != 0 and not _no_outcome(r))
    unfinished = ", ".join(r["name"] for r in results if r.get("unfinished"))
    refused = ", ".join(r["name"] for r in results if r.get("not_started"))
    note = "gates {0}".format("passed" if ok else "; ".join(part for part in (
        "FAILED: " + failed if failed else "", "DID NOT FINISH: " + unfinished if unfinished else "",
        "NOT STARTED: " + refused if refused else "") if part))
    if reused:
        note += " (reused, unchanged: {0})".format(", ".join(reused))
    store.add_evidence(task["id"], paths.relative(path), agent, note=note)
    events_mod.emit(paths, "gate_run", agent, task_id=task["id"], ok=ok, gates=[r["name"] for r in results], reused=reused)
    record["path"] = paths.relative(path)
    return record


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


NONE_CONFIGURED = "No checks are configured yet. Add them to .taos/config.json under \"gates\"; policies/GATES.md says how."


def _by_hand() -> bool:
    """A person typing at a terminal, not a script or an agent reading a pipe."""
    return page.terminal(sys.stdin) and page.terminal(sys.stdout)


def _say(line: str = "") -> None:
    """A line for the reader. At a terminal a recorded UTC time reads on the local clock; a pipe gets it as recorded."""
    print(plain.fold(plain.local(line)) if page.terminal(sys.stdout) else line)


def _row(state: str, name: str, words: str, wide: int) -> str:
    """One check: its answer first, then its name, then why. `gate run` and `gate show` share the columns."""
    return "  {0:<8} {1}  {2}".format(state, name.ljust(max(wide, 11)), words)


def rows(record: Dict[str, Any]) -> List[str]:
    """What one run answered, a row for each check, with the end of a failing check's output under its row."""
    wide, said = max(len(result["name"]) for result in record["results"]), []
    for result in record["results"]:                               # a run answers in the same four words as everything else
        if result["name"] in record["reused"]:
            said.append(_row(basis.HOLDS, result["name"], "not run again: nothing it tested has changed since {0}".format(
                result["reused_from"]), wide))
            continue
        if result.get("unfinished"):
            said.append(_row(basis.UNKNOWN, result["name"], "ran now and did not finish: stopped at its {0}".format(
                result["unfinished"]), wide))
            continue
        if result.get("not_started"):
            said.append(_row(basis.UNKNOWN, result["name"], "not started: {0}".format(result["not_started"]), wide))
            continue
        said.append(_row(basis.HOLDS if result["exit"] == 0 else basis.FAILS, result["name"],
                         "ran now and {0} (exit {1})".format("passed" if result["exit"] == 0 else "failed", result["exit"]), wide))
        if result["exit"] != 0 and result["tail"]:
            said.append("    " + result["tail"].replace("\n", "\n    "))
    return said


def _again(task_id: str) -> str:
    """The command that runs a task's checks again, as the reader would type it."""
    return "taos gate run --task {0}{1}".format(shell(task_id), "" if _by_hand() else " --agent <you>")


def _cmd_run(args: argparse.Namespace, paths: Paths) -> int:
    agent = args.agent or ("human" if _by_hand() else None)        # at a terminal the person running it is the human
    if agent is None:
        sys.stderr.write("taos gate run needs --agent: who is running the checks.\n"
                         "  taos gate run --agent <{0}> --task {1}\n"
                         "At a terminal it is you, and --agent human is assumed.\n".format("|".join(config_mod.project_agents(paths) + list(config_mod.RESERVED_ACTORS)), shell(args.task)))
        return 2
    record = run(paths, task_id=args.task, agent=agent, workspace=args.workspace, timeout=args.timeout, force=args.force)
    for line in rows(record):
        _say(line)
    _say()
    failed = [result for result in record["results"] if result["exit"] != 0 and not _no_outcome(result)]
    unfinished = [result for result in record["results"] if result.get("unfinished")]
    refused = [result for result in record["results"] if result.get("not_started")]
    if unfinished:
        _say("{0} of {1} checks did not finish: {2}. That is not a failed test. Give it longer: {3} --timeout <seconds>".format(
            len(unfinished), len(record["results"]), ", ".join(result["name"] for result in unfinished), _again(record["task_id"])))
    if refused:
        _say("{0} of {1} checks could not be started: {2}. That is not a failed test. The reason is above.".format(
            len(refused), len(record["results"]), ", ".join(result["name"] for result in refused)))
    if failed:
        _say("{0} of {1} checks did not pass; the output above says why. When it is fixed: {2}".format(
            len(failed), len(record["results"]), _again(record["task_id"])))
    elif not unfinished and not refused:
        _say("Every check passes. What {0} rests on now: taos why {0}".format(shell(record["task_id"])))
    _say("Recorded in {0}".format(record["path"]))
    return 0 if record["ok"] else 1


def _cmd_show(args: argparse.Namespace, paths: Paths) -> int:
    record = latest(paths, args.task)
    verdicts = standing(paths, args.task)
    if args.json:
        lean = [{key: value for key, value in verdict.items() if key != "result"} for verdict in verdicts]
        print(json.dumps({"latest": record, "standing": lean}, indent=2, sort_keys=True))
        return 0
    if not verdicts:
        print(NONE_CONFIGURED)
        return 0
    task = tasks_mod.TaskStore(paths).get(args.task)["id"]
    _say("{0}, each check on the files as they are now:".format(task))
    wide = max(len(verdict["gate"]) for verdict in verdicts)
    for verdict in verdicts:                                       # the answer leads the row (docs/INTERFACE.md, rule 1)
        _say(_row(verdict["state"], verdict["gate"], verdict["reason"], wide))
    if record is None:
        _say("{0} has not been checked yet. Check it: {1}".format(task, _again(task)))
    elif any(verdict["state"] != basis.HOLDS for verdict in verdicts):
        _say("Last run {0}, in {1}. Run the checks again: {2}".format(record["ran_at"], record["workspace"], _again(task)))
    else:
        _say("Last run {0}, in {1}.".format(record["ran_at"], record["workspace"]))
    return 0


def _cmd_list(args: argparse.Namespace, paths: Paths) -> int:
    gates = config_mod.gates(paths)
    if not gates:
        print(NONE_CONFIGURED)
        return 0
    for gate in gates:
        depends = _depends(gate)
        print("{0:<12} {1}{2}{3}".format(gate.get("name") or "-", gate["command"],
                                        "   depends on: " + ", ".join(depends) if depends else "",
                                        "   isolated" + (" (strict)" if _isolation(gate) == "strict" else "") if _isolation(gate) else ""))
    return 0


def register(subparsers: Any) -> None:
    gate = subparsers.add_parser("gate", help="run the checks, and see whether each still holds")
    sub = gate.add_subparsers(dest="gate_cmd", required=True)

    runner = sub.add_parser("run", help="run the gates that need it and record what each result stood on")
    runner.add_argument("--agent", choices=subparsers.actors,
                        help="who runs the checks; at a terminal, human unless you say otherwise")
    runner.add_argument("--task", required=True)
    runner.add_argument("--workspace", help="run somewhere other than the task's worktree or the primary workspace")
    runner.add_argument("--timeout", type=int, default=1800)
    runner.add_argument("--force", action="store_true", help="rerun even the gates whose last pass still holds")
    runner.set_defaults(func=_cmd_run)

    shower = sub.add_parser("show", help="the latest gate run for a task, and whether each result still holds")
    shower.add_argument("--task", required=True)
    shower.add_argument("--json", action="store_true")
    shower.set_defaults(func=_cmd_show)

    lister = sub.add_parser("list", help="which gates are configured")
    lister.set_defaults(func=_cmd_list)
