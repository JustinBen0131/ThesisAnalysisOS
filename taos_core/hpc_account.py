"""Turn a saved scheduler export into the attempts record `taos hpc review` reads. It reads files and contacts nothing."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path

from . import hpc
from .util import TaosError

FORMAT = "taos.hpc.accounting.v1"
SLURM = {"COMPLETED": "finished", "FAILED": "failed", "NODE_FAIL": "failed", "BOOT_FAIL": "failed", "DEADLINE": "failed",
         "TIMEOUT": "timed_out", "OUT_OF_MEMORY": "out_of_memory", "PREEMPTED": "preempted", "CANCELLED": "cancelled",
         "REVOKED": "cancelled", "RUNNING": "running", "RESIZING": "running", "PENDING": "queued", "REQUEUED": "queued",
         "SUSPENDED": "held"}
CONDOR = {1: ("Idle", "queued"), 2: ("Running", "running"), 3: ("Removed", "cancelled"), 4: ("Completed", None),
          5: ("Held", "held"), 6: ("Transferring Output", "running"), 7: ("Suspended", "held")}
PODS = {"Succeeded": "finished", "Failed": "failed", "Running": "running", "Pending": "queued"}
SOURCES = {
    "slurm": ("Slurm", "sacct -X --parsable2 --format=JobID,JobName,State,ElapsedRaw,CPUTimeRAW,AllocTRES",
              "allocated by the scheduler"),
    "htcondor": ("HTCondor", "condor_history -json", "provisioned where the job record says so, otherwise requested"),
    "kubernetes": ("Kubernetes", "kubectl get pods -o json", "requested by the pod"),   # never a limit alone
    "aws": ("AWS Batch", "aws batch describe-jobs --jobs ID ...", "required by the job"),
}


# What two rows for one job id can disagree about, in the words a reader is told.
FIELDS = (("name", "job name"), ("state", "final state"), ("reported", "reported state"),
          ("worker_seconds", "elapsed time"), ("core_seconds", "core time"), ("gpu_seconds", "GPU time"))


def _whole(value):
    """Seconds as a whole number, rounded up. None when the export has no usable number."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return math.ceil(number) if math.isfinite(number) and 0 <= number <= 2**53 - 1 else None


def _amount(value):
    """A count of cores or devices. Kubernetes writes a part of a core as thousandths, for example 500m."""
    if isinstance(value, str) and value.endswith("m"):
        part = _whole(value[:-1])
        return None if part is None else part / 1000
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _times(row, seconds, cores, devices):
    row["worker_seconds"] = seconds
    for kind, amount in (("core_seconds", cores), ("gpu_seconds", devices)):
        if seconds is not None and amount is not None:
            row[kind] = math.ceil(amount * seconds)
    return row


def _slurm(text):
    lines = [line for line in text.splitlines() if line.strip()]
    header = lines[0].split("|") if lines else []
    if any(field not in header for field in ("JobID", "JobName", "State", "ElapsedRaw")):
        raise TaosError("Save the export with " + SOURCES["slurm"][1] + ".")
    rows, steps = [], 0
    for line in lines[1:]:
        cells = dict(zip(header, line.split("|")))
        if "." in cells.get("JobID", ""):
            steps += 1  # a step inside a job; the job's own row already carries its time
            continue
        reported = (cells.get("State", "").split() or [""])[0].rstrip("+")
        seconds = _whole(cells.get("ElapsedRaw"))
        row = {"id": cells.get("JobID", ""), "name": cells.get("JobName", ""), "state": SLURM.get(reported), "reported": reported}
        allocated = cells.get("AllocTRES", "")
        counts = dict(part.split("=", 1) for part in allocated.split(",") if "=" in part)
        devices = None
        if "gres/gpu" in counts:
            devices = _amount(counts["gres/gpu"])
        elif counts:  # a readable list is the whole allocation, so no GPU entry in it is a measured zero
            typed = [_amount(value) for key, value in counts.items() if key.startswith("gres/gpu:")]
            devices = None if any(value is None for value in typed) else sum(typed)
        _times(row, seconds, None, devices)
        if seconds is not None and _whole(cells.get("CPUTimeRAW")) is not None:
            row["core_seconds"] = _whole(cells["CPUTimeRAW"])
        rows.append(row)
    return rows, ({"job steps": steps} if steps else {})


def _json(text, key=None):
    try:
        data = hpc._decode(text)
    except (ValueError, RecursionError) as exc:
        raise TaosError(f"The export is not readable JSON: {exc}") from exc
    if key is not None:
        data = data.get(key) if isinstance(data, dict) else None
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise TaosError("The export does not hold the list of jobs this reader expects.")
    return data


def _htcondor(text):
    rows = []
    for ad in _json(text):
        label, state = CONDOR.get(ad.get("JobStatus") if type(ad.get("JobStatus")) is int else None, ("", None))
        if label == "Completed":
            signal, code = ad.get("ExitBySignal"), ad.get("ExitCode")
            if signal is True or (type(code) is int and code != 0):
                state = "failed"
            elif signal is False and type(code) is int:
                state = "finished"
        if label == "Held" and type(ad.get("HoldReasonCode")) is int:
            label += f', code {ad["HoldReasonCode"]}'
        row = {"id": f'{ad.get("ClusterId", "")}.{ad.get("ProcId", "")}', "name": ad.get("JobBatchName", ""),
               "state": state, "reported": label}
        cores = _amount(ad.get("CpusProvisioned", ad.get("RequestCpus")))
        devices = _amount(ad.get("GPUsProvisioned", ad.get("RequestGPUs")))
        rows.append(_times(row, _whole(ad.get("RemoteWallClockTime")), cores, devices))
    return rows, {}


def _moment(value):
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def _kubernetes(text):
    rows = []
    for pod in _json(text, "items"):
        meta, status, spec = (pod.get(key) if isinstance(pod.get(key), dict) else {} for key in ("metadata", "status", "spec"))
        labels = meta.get("labels") if isinstance(meta.get("labels"), dict) else {}
        ended = [box["state"]["terminated"] for box in status.get("containerStatuses") or []
                 if isinstance(box, dict) and isinstance(box.get("state"), dict) and isinstance(box["state"].get("terminated"), dict)]
        reported = status.get("phase") if isinstance(status.get("phase"), str) else ""
        state = PODS.get(reported)
        if state == "failed" and any(end.get("reason") == "OOMKilled" for end in ended):
            state, reported = "out_of_memory", "Failed, OOMKilled"
        elif state == "failed" and status.get("reason") == "DeadlineExceeded":
            state, reported = "timed_out", "Failed, DeadlineExceeded"
        start = _moment(status.get("startTime"))
        stops = [_moment(end.get("finishedAt")) for end in ended]
        seconds = None
        if start and stops and all(stops) and state not in ("running", "queued"):
            seconds = _whole((max(stops) - start).total_seconds())
        cores = devices = None
        for box in spec.get("containers") or []:
            wanted = box.get("resources") if isinstance(box, dict) and isinstance(box.get("resources"), dict) else {}
            asked = wanted.get("requests") if isinstance(wanted.get("requests"), dict) else {}  # a limit is a cap, not a hold
            if _amount(asked.get("cpu")) is not None:
                cores = (cores or 0) + _amount(asked["cpu"])
            for name, value in asked.items():
                if name.endswith("/gpu") and _amount(value) is not None:
                    devices = (devices or 0) + _amount(value)
        row = {"id": meta.get("name", ""), "state": state, "reported": reported,
               "name": labels.get("batch.kubernetes.io/job-name") or labels.get("job-name") or meta.get("name", "")}
        rows.append(_times(row, seconds, cores, devices))
    return rows, {}


def _aws(text):
    rows, unstarted = [], 0
    for job in _json(text, "jobs"):
        container = job.get("container") if isinstance(job.get("container"), dict) else {}
        asked = {item.get("type"): item.get("value") for item in container.get("resourceRequirements") or [] if isinstance(item, dict)}
        attempts = [item for item in job.get("attempts") or [] if isinstance(item, dict)]
        unstarted += not attempts
        job_id = job.get("jobId")
        for index, attempt in enumerate(attempts, 1):
            ran = attempt.get("container") if isinstance(attempt.get("container"), dict) else {}
            code, why = ran.get("exitCode"), attempt.get("statusReason")
            start, stop = attempt.get("startedAt"), attempt.get("stoppedAt")
            seconds = None
            if type(start) is int and type(stop) is int and stop >= start:
                seconds = _whole((stop - start) / 1000)
            if seconds is None:
                state, reported = "running", "no stop time"
            elif code == 0:
                state, reported = "finished", "exit 0"
            elif isinstance(why, str) and why.startswith("Host EC2"):
                state, reported = "preempted", "host ended"
            elif type(code) is int:
                state, reported = "failed", f"exit {code}"
            else:
                state, reported = None, "no exit code"
            attempt_id = f"{job_id}#{index}" if hpc._text(job_id) and job_id == job_id.strip() else ""
            row = {"id": attempt_id, "job_id": job_id, "name": job.get("jobName", ""), "state": state, "reported": reported}
            rows.append(_times(row, seconds, _amount(asked.get("VCPU", container.get("vcpus"))), _amount(asked.get("GPU"))))
    return rows, ({"jobs with no attempt yet": unstarted} if unstarted else {})


READERS = {"slurm": _slurm, "htcondor": _htcondor, "kubernetes": _kubernetes, "aws": _aws}


def convert(source, text, listed=None, names=None):
    """Rows of one export as attempts. `names` maps a job id or job name to an output id; the job name is the default."""
    if source not in READERS:
        raise TaosError("Choose one of " + ", ".join(READERS) + ".")
    rows, left = READERS[source](text)
    names = names or {}
    attempts, groups = [], {}
    for row in rows:
        groups.setdefault(row["id"] if isinstance(row["id"], str) else None, []).append(row)

    # What the rows for one job id disagree about, worked out once for each id so that reading stays proportional
    # to the size of the export.
    differs = {}
    for ident, group in groups.items():
        if len(group) > 1:
            differ = [label for key, label in FIELDS if any(other.get(key) != group[0].get(key) for other in group[1:])]
            if "final state" in differ and "reported state" in differ:
                differ.remove("reported state")
            differs[ident] = differ

    def leave(reason):
        left[reason] = left.get(reason, 0) + 1

    for row in rows:
        ident, name = row["id"], row["name"]
        if not hpc._text(ident) or ident != ident.strip():
            leave("no job id")
            continue
        output = names.get(ident, names.get(row.get("job_id"), names.get(name, name)))
        # The same row saved twice is one attempt. Rows that disagree are all left out, because nothing in the
        # export says which is right, and the order they were saved in must not decide a final state.
        differ = differs.get(ident)
        if differ:
            leave("job id repeated with a different " + hpc._and(differ))
        elif groups[ident][0] is not row:
            leave("identical repeat of a row already read")
        elif row["worker_seconds"] is None:
            leave("no elapsed time in the export")
        elif not hpc._text(output) or (listed is not None and output not in listed):
            leave("not an output in the packet" if listed is not None else "no job name to match an output")
        else:
            attempt = {"id": ident, "output": output}
            if row["state"]:
                attempt["state"] = row["state"]
            if row["reported"]:
                attempt["reported"] = row["reported"]
            attempt.update({kind: row[kind] for kind, _ in hpc.KINDS if kind in row})
            attempts.append(attempt)
    if len(attempts) > hpc.MAX_ROWS:
        raise TaosError(f"The export holds more than {hpc.MAX_ROWS:,} attempts. Split it by campaign.")
    record = {"format": FORMAT, "source": f"{SOURCES[source][0]} export read by taos hpc account",
              "export_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
              "resource_time": "Core and GPU seconds are cores and GPUs " + SOURCES[source][2]
                               + ", times elapsed seconds. They are not a measure of use."
                               + (" A limit without a request is not counted." if source == "kubernetes" else ""),
              "attempts": attempts}
    return {"record": record, "read": len(rows) + sum(count for reason, count in left.items() if reason == "job steps"),
            "left_out": left}


def _read(path, what):
    try:
        if not path.is_file() or path.stat().st_size > hpc.LIMIT:
            raise TaosError(f"Choose {what} of at most 16 MiB.")
        return path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise TaosError(f"Could not read {what}: {exc}") from exc


def command(args, paths):
    listed = names = None
    if args.packet:
        packet = hpc.read_packet(args.packet)
        listed = set(hpc._index(packet.get("expected") if isinstance(packet, dict) else None, "expected"))
    if args.names:
        names = hpc._decode(_read(args.names, "a names file"))
        if not isinstance(names, dict) or any(not hpc._text(value) for value in names.values()):
            raise TaosError("The names file maps each job id or job name to one output id.")
    result = convert(args.source, _read(args.export, "a saved export"), listed, names)
    record = result["record"]
    text = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    if not record["attempts"]:
        raise TaosError("No row of the export became an attempt. " + _left(result) + " Save it with " + SOURCES[args.source][1] + ".")
    if not args.out:
        print(text, end="")
        return
    try:    # created only if it is not there, in one step, so a file another writer just made is never replaced
        with open(args.out, "x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError:
        raise TaosError(f"{args.out} already exists. Choose a new file name.") from None
    except OSError as exc:
        raise TaosError(f"Could not write {args.out}: {exc}") from exc
    outputs = len({attempt["output"] for attempt in record["attempts"]})
    print(f'Read {result["read"]:,} rows from the {SOURCES[args.source][0]} export. '
          f'Kept {len(record["attempts"]):,} attempts for {outputs:,} outputs.')
    if result["left_out"]:
        print(_left(result))
    cited = args.out
    if args.packet:
        try:
            cited = args.out.resolve().relative_to(args.packet.resolve().parent)
        except ValueError:
            print("Move the record inside the packet folder before citing it.")
    print(f"Wrote {args.out}. Cite it in the packet:")
    citation = {"file": cited.as_posix(), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    print('  "accounting": ' + json.dumps(citation, ensure_ascii=False))   # valid JSON whatever the file is called


def _left(result):
    return "Left out: " + hpc._and([f"{count:,} {reason}" for reason, count in result["left_out"].items()]) + "." \
        if result["left_out"] else "The export has no rows."


def register(sub):
    parser = sub.add_parser("account", help="turn a saved scheduler export into the attempts record a review reads")
    parser.add_argument("export", type=Path, help="the saved export file")
    parser.add_argument("--from", dest="source", choices=READERS, required=True, help="which scheduler wrote the export")
    parser.add_argument("--packet", type=Path, help="keep only attempts for outputs this packet lists")
    parser.add_argument("--names", type=Path, help="map an attempt ID, AWS child job ID or job name to an output ID")
    parser.add_argument("--out", type=Path, help="write the record here and print the lines that cite it")
    parser.set_defaults(func=command)
