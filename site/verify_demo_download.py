"""Replay the visitor download from this repository's trusted release build."""

import argparse
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile


RENDER = """
import io
import json
import sys

from taos_core.page import write

record = json.load(sys.stdin)
views = {}
method = record.get("scene") == "method"
files = (("method-transcript.txt", True),) if method else (("demo.txt", False), ("demo-transcript.txt", True))
for name, full in files:
    output = io.StringIO()
    write(record, output, full=full, width=None if full else 80, color=False, **({"replay": False} if method else {}))
    views[name] = output.getvalue()
print(json.dumps(views))
"""


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def decisions(record):
    """Compare the checks and observations, leaving run-specific output in the transcript."""
    fields = ("command", "id", "answer", "measured", "expected")
    moments = [
        (moment["id"], [tuple(step.get(field) for field in fields)
                        for step in moment["steps"] if step["kind"] == "run"])
        for moment in record["moments"]
    ]
    return record["schema"], record["commands"], record["checked"], moments


def run(command, cwd, *, data=None):
    result = subprocess.run(command, cwd=cwd, input=data, capture_output=True,
                            encoding="utf-8", timeout=60)
    if result.returncode:
        raise ValueError(f"{command[0]} exited {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def verify_text_views(root, package, record):
    views = json.loads(run([sys.executable, "-c", RENDER], package, data=json.dumps(record)))
    for name, expected in views.items():
        if (root / "records" / name).read_text(encoding="utf-8-sig") != expected:
            raise ValueError(f"the downloaded renderer and records/{name} disagree")


def method_readback(record):
    """Compare the entire run, including each printed answer, apart from the new execution's own dates."""
    shaped = copy.deepcopy(record)
    clock = re.compile(r"^((?:holds\s+check finished: passed |holds\s+closure: .*? on |stale\s+acceptance: .*? on ))"
                       r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?(?=;)")
    for moment in shaped["moments"]:
        for step in moment["steps"]:
            if step.get("id") in ("closed", "invalidation"):
                step["printed"] = [clock.sub(r"\1<run date>", line) for line in step["printed"]]
    return shaped


def pendulum_readback(record, capsule):
    """Compare one recorded session with a fresh one, retaining links between its local identifiers."""
    aliases = {}
    identifiers = re.compile(r"(?P<gate>\.taos/gates/PEN-\d+_)\d{8}T\d{6}Z(?:_\d+)?(?=\.json)"
                             r"|\b(?P<key>rule_|les_|clm_)[0-9a-f]{10}\b")

    def alias(match):
        family = match.group("gate") or match.group("key")
        seen = aliases.setdefault(family, {})
        return seen.setdefault(match.group(), family + str(len(seen) + 1))

    def read(line):
        line = identifiers.sub(alias, line)
        line = re.sub(r"\b((?:passed|since|last heartbeat) )\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",
                      r"\1<run time>", line)
        return re.sub(r"((?:accepted it|moved it to (?:done|review)) on )\d{4}-\d\d-\d\d", r"\1<run day>", line)

    shaped = copy.deepcopy(record)
    for moment in shaped["moments"]:
        for step in moment["steps"]:
            if "printed" in step:
                step["printed"] = [read(line) for line in step["printed"]]
    # The saved Mac transcript names the network/workspace restrictions enforced there.
    # The separate isolation tests check the restrictions available on the replay host.
    capsule = capsule.replace("with only the files it declared present, and the network and the rest of the workspace closed",
                              "with only the files it declared present")
    return shaped, [read(line) for line in capsule.splitlines()]


def verify_method(root, package):
    saved = read_json(root / "records/method.json")
    replay = json.loads(run(["./taos", "demo", "method", "--json"], package))
    if replay["scene"] != "method" or method_readback(replay) != method_readback(saved):
        raise ValueError("downloaded cluster handoff differs from the commands or observations in records/method.json")
    verify_text_views(root, package, saved)
    for packet, report in (("examples/hpc/campaign.json", "sample-review.json"),
                           ("examples/hpc/gpu/campaign.json", "gpu-review.json")):
        reviewed = json.loads(run(["./taos", "hpc", "review", packet, "--json"], package))
        if reviewed != read_json(root / "hpc" / report):
            raise ValueError(f"the downloaded campaign and hpc/{report} reach different reviews")


def verify_calibration(root, package):
    path = Path("examples/check_span")
    for name in ("observed.json", "histories.json"):
        record = path / "study" / name
        if (package / record).read_bytes() != (root / "source/raw" / record).read_bytes():
            raise ValueError(f"the downloaded and published calibration records differ for {name}")
    case = read_json(package / path / "study/observed.json")["calibration"]
    steps = json.loads(run([sys.executable, "-B", str(path / "demonstrate.py"), "--json"], package))
    expected = [case[key] for key in ("before", "resolved", "reference_revised", "after_remeasure")]
    fields = ("status", "value", "expired", "target_values", "follow_up", "prior_point_witness")
    if len(steps) != len(expected) or any(step.get(key) != saved.get(key)
                                         for step, saved in zip(steps, expected) for key in fields):
        raise ValueError("the downloaded calibration example disagrees with the published observations")
    run([sys.executable, "-B", str(path / "study/reproduce.py")], package)


def verify(root):
    root = root.resolve()
    revision = read_json(root / "release.json")["revision"]
    source = read_json(root / "source/index.json")
    if (not re.fullmatch(r"[0-9a-f]{40}", revision)
            or source["revision"] != revision or source["provenance"] != "commit"):
        raise ValueError("release and source index must name the same Git revision")
    suffix = revision[:12]
    archive_path = root / "source" / f"thesisanalysisos-{suffix}.zip"
    with ZipFile(archive_path) as archive:
        if archive.comment != revision.encode("ascii"):
            raise ValueError("source ZIP belongs to a different Git revision")
    saved = read_json(root / "records/demo.json")
    # Use a normal unzip so the test also checks the executable bit a reader receives.
    with tempfile.TemporaryDirectory(prefix="taos visitor ") as directory:
        temp = Path(directory)
        run(["unzip", "-q", str(archive_path), "-d", str(temp)], temp)
        package = temp / f"ThesisAnalysisOS-{suffix}"
        if not os.access(package / "taos", os.X_OK):
            raise ValueError("the downloaded taos launcher is missing or lacks execute permission")
        welcome = package / "taos_core" / "welcome.py"
        if welcome.is_file():
            template = welcome.with_suffix(".html")
            if not template.is_file() or "__KEY__" not in template.read_text(encoding="utf-8"):
                raise ValueError("the downloaded setup page is missing its interactive template")
        source_record = package / "site/recorded-sessions.json"
        if source_record.is_file():
            sys.path.insert(0, str(package / "evals"))
            from demo_walkthrough import capture_review_session
            replay, fresh_brief = capture_review_session(package)
            proof = read_json(source_record)
            brief = (root / "records/pendulum-capsule.txt").read_text(encoding="utf-8")
            if (saved != proof["pendulum"] or brief != proof["successor_capsule"]
                    or read_json(root / "records/method.json") != proof["method"]):
                raise ValueError("the published sessions differ from their recorded source")
            if pendulum_readback(saved, brief) != pendulum_readback(replay, fresh_brief):
                raise ValueError("the downloaded pendulum transcript or successor brief differs from the recorded session")
        else:
            replay = json.loads(run(["./taos", "demo", "--json"], package))
        if decisions(replay) != decisions(saved):
            raise ValueError("downloaded demo decisions or measurements differ from records/demo.json")
        verify_text_views(root, package, saved)
        version = run([sys.executable, "-c", "from taos_core import __version__; print(__version__)"], package)
        if int(version.split(".")[0]) >= 4:
            verify_method(root, package)
            verify_calibration(root, package)
    return revision, saved["commands"], saved["checked"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="a trusted site built with site/build.py --release")
    args = parser.parse_args()
    try:
        revision, commands, checks = verify(args.directory)
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"Visitor download check failed: {error}\n")
    print(f"{revision[:12]}: downloaded demo matched {commands} commands, {checks} checks and both text views")
    if (args.directory / "records/method.json").is_file():
        print("The downloaded cluster handoff, its complete transcript and both campaign reviews matched the site.")
        print("The calibration example and both reproduced studies matched the published records.")


if __name__ == "__main__":
    main()
