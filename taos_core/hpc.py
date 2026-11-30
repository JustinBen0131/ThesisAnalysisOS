"""Review a finite compute campaign from local evidence. The site renders these same findings."""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path

from .util import TaosError

EVIDENCE = "taos.hpc.evidence.v1"
REPORT = "taos.hpc.review.v1"
BASIS = ("input", "recipe", "settings", "check")
SETTINGS = {
    "htcondor": ("HTCondor", "Use the saved submit description, job history and output-transfer receipts."),
    "slurm": ("Slurm", "Use the saved job script, accounting record and output checks."),
    "kubernetes": ("Kubernetes", "Match each saved pod to its Job and output check. Record its resource requests and observed start and finish times."),
    "aws": ("AWS Batch", "Use the saved job definition, attempt status, object checks and budget in one currency."),
    "local": ("Workstation", "Use the command record, worker exit status, peak usage and output checks."),
    "other": ("Other environment", "Name the execution record, the resource owner and the independent output check."),
}
EXPORT_REVIEW = "./taos hpc review campaign.json --json > review.json"
BRIEF = f"""Research question
{{question}}

Environment: {{setting}}. {{guidance}}

Inspect the records already available to you. List the expected output IDs from the input manifest before looking at what returned. For each ID compare the input, recipe, settings and independent check with the recorded attempt. Record its backend state, expected and observed counts, and a small checked file or audit receipt with its recorded SHA-256. Preserve unknowns. If an attempt might still exist, reconcile its identity before suggesting another.

When saved accounting is available, include its local file and SHA-256. For each distinct attempt record its output ID, how it ended and elapsed worker-seconds, including failed attempts. Add core-seconds and GPU-seconds when the scheduler reports them. ./taos hpc account writes this record from a saved Slurm, HTCondor, Kubernetes or AWS Batch export. Keep missing durations unknown.

For a larger run, identify a checked pilot with the same workload profile, including unusually heavy inputs. Use measured wall time, memory, temporary and retained bytes, file counts and permitted concurrency. Include a spending limit and the cost per job for cloud work. Name who can authorize the proposed scope.

Use examples/hpc/campaign.json in the downloaded project as the input format. Save the local evidence as campaign.json and run:
{EXPORT_REVIEW}

Return review.json and the references behind its first unresolved item. Read the saved records locally. Leave submission, retries, transfers, deletion and spending to the resource owner."""
LIMIT = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_ROWS = 10000
LABELS = {"keep": "Reuse", "wait": "Already in flight", "inspect": "Inspect evidence",
          "retry": "Review a targeted retry", "pilot": "Plan unstarted work"}
WORDS = ("holds", "fails", "stale", "unknown")
ENDED = ("failed", "timed_out", "out_of_memory", "preempted", "cancelled")
OPEN = ("running", "queued", "held")
STATES = ("finished",) + ENDED + OPEN
KINDS = (("worker_seconds", "worker-seconds"), ("core_seconds", "core-seconds"), ("gpu_seconds", "GPU-seconds"))
BOUGHT = {"holds": "Behind outputs that hold", "fails": "Ended without a usable output",
          "stale": "Behind results since replaced or made for an earlier basis", "unknown": "Not yet known"}
SCOPE = ("The reviewer compares a local manifest with retained checks and hashes the cited files. "
         "The project supplies the scientific test and observations. The resource owner decides what runs.")


def brief(question, setting):
    if not _text(question) or setting not in SETTINGS:
        raise TaosError("Enter a research question and choose a supported environment.")
    label, guidance = SETTINGS[setting]
    return BRIEF.format(question=question.strip(), setting=label, guidance=guidance)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _count(value, minimum=0):
    return type(value) is int and minimum <= value <= 2**53 - 1


def _index(rows, label, *, private_ids=False):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise TaosError(f"{label} must be a list with at most {MAX_ROWS} entries.")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get("id")):
            raise TaosError(f"Each entry in {label} needs an output ID.")
        key = row["id"]
        if key != key.strip() or key in result:
            if private_ids:
                raise TaosError(f"Conflicting or untrimmed ID in {label}.")
            raise TaosError(f"Conflicting or untrimmed output ID in {label}: {key!r}.")
        result[key] = row
    return result


class EvidenceFiles:
    """Only open regular files inside the selected packet. Large results can cite small audit receipts."""
    def __init__(self, root):
        self.root = root.resolve()
        self.digests = {}
        self.retained = {}
        self.used = 0

    def check(self, name, expected, retain=False):
        if not _text(name) or not isinstance(expected, str) or len(expected) != 64 or any(
            c not in "0123456789abcdef" for c in expected
        ):
            return "Record a local output or audit receipt and its original SHA-256."
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            return "Choose a file inside this evidence packet."
        try:
            path = (self.root / path).resolve()
            if not path.is_relative_to(self.root):
                return "Choose a file inside this evidence packet."
            if path not in self.digests or (retain and name not in self.retained):
                info = path.stat()
                if not stat.S_ISREG(info.st_mode):
                    return "The cited evidence must be a regular file."
                if info.st_size > LIMIT or self.used + info.st_size > MAX_TOTAL:
                    return "Use a small retained audit receipt for this output."
                with path.open("rb") as stream:
                    data = stream.read(min(LIMIT, MAX_TOTAL - self.used) + 1)
                if len(data) != info.st_size:
                    return "The evidence file changed size. Read a stable receipt."
                self.used += len(data)
                self.digests[path] = hashlib.sha256(data).hexdigest()
                if retain:
                    self.retained[name] = data
            return "" if self.digests[path] == expected else "The bytes differ from the recorded SHA-256."
        except (OSError, RuntimeError, ValueError):
            return "The cited local output or audit receipt could not be read."


def _row(plan, actual, files):
    state = actual.get("state", "unknown")
    evidence = actual.get("source") if _text(actual.get("source")) else ""
    def finding(action, reason, ref=evidence, standing="unknown"):
        receipt = actual.get("receipt")
        count = receipt.get("count") if isinstance(receipt, dict) else None
        basis = plan.get("basis") or {}
        recorded = receipt.get("basis") if isinstance(receipt, dict) else None
        return {"id": plan["id"], "action": action, "standing": standing, "reason": reason, "reference": ref,
                "basis": {key: basis[key] for key in BASIS if _text(basis.get(key))},
                "recorded_basis": {key: recorded[key] for key in BASIS if _text(recorded.get(key))}
                                  if isinstance(recorded, dict) else {},
                "receipt_sha256": receipt.get("sha256") if isinstance(receipt, dict) and _text(receipt.get("sha256")) else None,
                "expected_count": plan.get("count") if _count(plan.get("count")) else None,
                "reported_count": count if _count(count) else None}

    if not evidence or state == "unknown":
        return finding("inspect", "Reconcile the attempt with the saved submission or execution record.")
    if state in ("queued", "running"):
        return finding("wait", "An existing attempt is in flight. Read its next scheduled progress or output record.")
    if state == "unstarted":
        if actual.get("receipt") is not None:
            return finding("inspect", "An output receipt conflicts with the unstarted execution state.")
        return finding("pilot", "The execution record confirms this item has never started.")
    if state not in ("finished", "failed"):
        raise TaosError(f"Unrecognized execution state for {plan['id']}: {state!r}.")

    def affected(reason):
        diagnosis = actual.get("diagnosis")
        if isinstance(diagnosis, dict) and all(_text(diagnosis.get(k)) for k in ("cause", "reference")):
            problem = files.check(diagnosis["reference"], diagnosis.get("sha256"))
            if problem:
                return finding("inspect", reason + " Check the diagnosis evidence. " + problem, diagnosis["reference"], "fails")
            return finding("retry", reason + " Recorded cause: " + diagnosis["cause"], diagnosis["reference"], "fails")
        return finding("inspect", reason + " Identify the cause before proposing a retry.", standing="fails")

    if state == "failed":
        return affected("The execution record reports a terminal failure.")
    receipt = actual.get("receipt")
    if not isinstance(receipt, dict):
        return finding("inspect", "The job finished. Its independent output check is missing.")
    pinned = receipt.get("basis")
    target = plan.get("basis")
    if not isinstance(pinned, dict) or not isinstance(target, dict) or any(
        not _text(values.get(k)) for values in (pinned, target) for k in BASIS
    ):
        return finding("inspect", "The input, recipe, settings or independent check has no recorded identity.")
    changed = [k for k in BASIS if pinned[k] != target[k]]
    if changed:
        details = ". ".join(f"{k.capitalize()} when checked: {pinned[k]}. Requested now: {target[k]}" for k in changed)
        return finding("inspect", details + ". Scope the affected work.", standing="stale")
    problem = files.check(receipt.get("file"), receipt.get("sha256"))
    if problem:
        return finding("inspect", problem)
    ref = receipt["file"]
    if not _count(receipt.get("count")) or not _count(plan.get("count")) or type(receipt.get("passed")) is not bool:
        return finding("inspect", "Supply both counts and the result of the independent check.", ref)
    if receipt["count"] != plan["count"]:
        return affected(f"The receipt reports {receipt['count']} of {plan['count']} expected records.")
    if not receipt["passed"]:
        return affected("The independent output check failed.")
    return finding("keep", f"The recorded basis, {plan['count']} expected records, independent check and file hash agree.", ref, "holds")


def _batch(request, plan, findings, setting):
    if request is None:
        return None
    if not isinstance(request, dict):
        raise TaosError("batch must be an object.")
    ids = request.get("ids")
    if not isinstance(ids, list) or not ids or any(not _text(i) for i in ids) or len(set(ids)) != len(ids):
        raise TaosError("Give the proposed batch a nonempty list of distinct output IDs.")
    issues = []
    result = {"ids": ids, "state": "hold", "issues": issues, "warnings": [], "estimates": {}, "owner": ""}
    if any(i not in plan or findings[i]["action"] not in ("pilot", "retry") for i in ids):
        issues.append("Limit the batch to confirmed unstarted items or diagnosed terminal failures.")
    pilot_id = request.get("pilot_id")
    pilot = plan.get(pilot_id) if _text(pilot_id) else None
    if not pilot or findings[pilot_id]["action"] != "keep":
        issues.append("Identify a pilot with a checked output on the current recipe.")
    else:
        profile = pilot.get("profile")
        if not _text(profile) or any(plan.get(i, {}).get("profile") != profile or any(
            (plan.get(i, {}).get("basis") or {}).get(k) != pilot["basis"][k] for k in ("recipe", "settings", "check")
        ) for i in ids):
            issues.append("Use a checked pilot for each workload profile, recipe, settings and output check.")
    for item in ids:
        candidate = plan.get(item, {})
        basis = candidate.get("basis") or {}
        if not _count(candidate.get("count")) or any(not _text(basis.get(key)) for key in BASIS):
            issues.append(f"Complete the expected count and basis for {item}.")
    for key, message in (("representative", "Record why the pilot covers the proposed inputs, including the heavy case."),
                         ("measurement_ref", "Cite the measurements used for the estimate."),
                         ("limits_ref", "Cite the current resource limits for this proposal."),
                         ("owner", "Name the person or group that can approve the batch.")):
        if not _text(request.get(key)):
            issues.append(message)
    result["owner"] = request.get("owner") if _text(request.get("owner")) else ""
    measured, limits = request.get("measured"), request.get("limits")
    if not isinstance(measured, dict) or not isinstance(limits, dict):
        issues.append("Supply measured pilot usage and current resource limits.")
        return result
    job_fields = ("wall_seconds", "memory_mib", "output_mib", "scratch_mib", "output_files", "scratch_files")
    cap_fields = ("wall_seconds", "memory_mib", "free_mib", "free_files", "parallel")
    invalid = [f"measured.{key}" for key in job_fields if not _count(measured.get(key), int(key in job_fields[:2]))]
    invalid += [f"limits.{key}" for key in cap_fields if not _count(limits.get(key))]
    if not _count(request.get("parallel"), 1):
        invalid.append("parallel")
    if "min_job_seconds" in limits and not _count(limits["min_job_seconds"]):
        invalid.append("limits.min_job_seconds")
    invalid += [f"measured.{kind}" for kind, _ in KINDS[1:]
                if (kind in measured or kind in limits) and not _count(measured.get(kind))]
    invalid += [f"limits.{kind}" for kind, _ in KINDS if kind in limits and not _count(limits[kind])]
    priced = setting == "aws" or any(k in limits for k in ("budget_minor", "currency")) or "cost_minor" in measured
    if priced:
        if not _count(measured.get("cost_minor")) or not _count(limits.get("budget_minor")) or not _text(limits.get("currency")):
            invalid.append("measured.cost_minor / limits.budget_minor / limits.currency")
    shared_memory = setting == "local" or "shared_memory_mib" in limits
    if shared_memory and not _count(limits.get("shared_memory_mib")):
        invalid.append("limits.shared_memory_mib")
    if invalid:
        issues.append("Supply valid whole units for " + ", ".join(invalid) + ".")
        return result
    count = len(ids)
    live = min(request["parallel"], count)
    waves = (count + live - 1) // live
    space = count * measured["output_mib"] + live * measured["scratch_mib"]
    files = count * measured["output_files"] + live * measured["scratch_files"]
    result["estimates"] = {"jobs": count, "concurrent": live, "waves": waves,
                           "elapsed_seconds": waves * measured["wall_seconds"],
                           "worker_seconds": count * measured["wall_seconds"], "space_mib": space, "files": files}
    comparisons = [(live, limits["parallel"], "concurrent jobs"), (space, limits["free_mib"], "MiB of storage"),
                   (files, limits["free_files"], "file slots"), (measured["memory_mib"], limits["memory_mib"], "MiB of memory per job"),
                   (measured["wall_seconds"], limits["wall_seconds"], "seconds per job")]
    for kind, unit in KINDS:
        if kind != "worker_seconds" and kind in measured:
            result["estimates"][kind] = count * measured[kind]
        if kind in limits:
            comparisons.append((result["estimates"][kind], limits[kind], unit))
    if shared_memory:
        memory = live * measured["memory_mib"]
        result["estimates"]["shared_memory_mib"] = memory
        comparisons.append((memory, limits["shared_memory_mib"], "MiB of shared memory"))
    if measured["wall_seconds"] < limits.get("min_job_seconds", 0):
        issues.append("Group short jobs or reduce dispatch pressure under this site's minimum job length.")
    if priced and "currency" in measured and measured["currency"] != limits["currency"]:
        issues.append("The measured cost and the available budget use different currencies. Supply both in one currency.")
    elif priced:
        spend = count * measured["cost_minor"]
        result["estimates"].update(cost_minor=spend, currency=limits["currency"])
        comparisons.append((spend, limits["budget_minor"], "minor currency units"))
    issues.extend(f"The proposal needs {need} {unit}. The available limit is {cap}." for need, cap, unit in comparisons if need > cap)
    for need, cap, unit in comparisons:
        if need == cap and need > 0 and unit != "concurrent jobs":
            result["warnings"].append(f"The estimate uses all {cap} {unit}. Allow headroom for variation.")
    if not issues:
        result["state"] = "owner_review"
    return result


def review(packet, root):
    if not isinstance(packet, dict) or packet.get("format") != EVIDENCE:
        raise TaosError(f"Expected a {EVIDENCE} packet.")
    question, setting = packet.get("question"), packet.get("setting")
    if not _text(question) or not isinstance(setting, str) or setting not in SETTINGS:
        raise TaosError("Name the research question and one supported setting.")
    plan = _index(packet.get("expected"), "expected")
    attempts = _index(packet.get("returns", []), "returns")
    if not plan:
        raise TaosError("List at least one expected output from the input manifest.")
    for key, row in plan.items():
        if row.get("basis") is not None and not isinstance(row["basis"], dict):
            raise TaosError(f"The basis for {key} must be an object.")
    manifest = packet.get("manifest")
    inventory = ""
    if not isinstance(manifest, dict) or not _text(manifest.get("reference")) or not _count(manifest.get("total"), 1):
        inventory = "Cite the source manifest and its independent count of expected outputs."
    elif manifest["total"] != len(plan):
        inventory = f"The manifest declares {manifest['total']} expected outputs. The packet names {len(plan)}."
    files = EvidenceFiles(Path(root))
    rows = {key: _row(output, attempts.get(key, {}), files) for key, output in plan.items()}
    accounting = _accounting(packet.get("accounting"), files, plan, rows, attempts)
    unexpected = sorted(set(attempts) - set(plan))
    target = {word: sum(row["standing"] == word for row in rows.values()) for word in WORDS}
    target.update(listed=len(plan), reached=target["holds"] == len(plan) and not inventory and not unexpected)
    batch = _batch(packet.get("batch"), plan, rows, setting)
    if batch is not None and inventory:
        batch["state"] = "hold"
        batch["issues"].append(inventory)
    if batch is not None and unexpected:
        batch["state"] = "hold"
        batch["issues"].append("Reconcile returns outside the manifest before expanding this batch.")
    if inventory:
        next_step = inventory
    elif unexpected:
        next_step = "Reconcile returns outside the manifest: " + ", ".join(unexpected) + "."
    else:
        next_step = ""
        for action in ("inspect", "wait", "retry"):
            first = next((r for r in rows.values() if r["action"] == action), None)
            if first:
                next_step = f"{first['id']}: {first['reason']}"
                break
        if not next_step:
            if batch:
                next_step = batch["issues"][0] if batch["issues"] else f"Take this exact batch to {batch['owner']} for approval."
            elif all(r["action"] == "keep" for r in rows.values()):
                next_step = "Reuse the checked outputs listed below."
            else:
                next_step = "Define one representative pilot and its limits with the resource owner."
    canonical = json.dumps(packet, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    report = {"format": REPORT, "question": question, "setting": setting, "next": next_step,
              "packet_sha256": hashlib.sha256(canonical).hexdigest(),
              "reviewer_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "accounting": accounting, "target": target, "outputs": list(rows.values()), "manifest_issue": inventory,
              "unexpected": unexpected, "batch": batch, "scope": SCOPE}
    report["record"] = time_lines(report) + target_lines(report)
    return report


def _decode(data):
    def unique_keys(pairs):
        fields = {}
        for key, value in pairs:
            if key in fields:
                raise TaosError(f"Conflicting duplicate JSON field: {key!r}.")
            fields[key] = value
        return fields

    def invalid_number(value):
        raise TaosError(f"Expected a finite JSON value, received {value}.")

    return json.loads(data, object_pairs_hook=unique_keys, parse_constant=invalid_number)


def read_packet(path):
    try:
        if not path.is_file() or path.stat().st_size > LIMIT:
            raise TaosError("Choose a local JSON packet of at most 16 MiB.")
        return _decode(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise TaosError(f"Could not read the evidence JSON: {exc}") from exc


def _accounting(reference, files, plan, rows, returns):
    """Sum time from distinct attempts in the hash-checked record, and place it by the standing of what it was for."""
    result = {"worker_seconds": None, "attempts": None, "outputs": None, "sha256": None, "core_seconds": None,
              "gpu_seconds": None, "recorded": None, "states": None, "bought": None, "unplaced": None,
              "resource_time": None, "reason": "This packet has no retained worker accounting."}
    if reference is None:
        return result
    if not isinstance(reference, dict):
        return dict(result, reason="Supply a local accounting file and its SHA-256.")
    name = reference.get("file")
    problem = files.check(name, reference.get("sha256"), retain=True)
    if problem:
        return dict(result, reason=problem)
    try:
        record = _decode(files.retained[name].decode("utf-8"))
        if not isinstance(record, dict) or record.get("format") != "taos.hpc.accounting.v1":
            raise TaosError("Expected a taos.hpc.accounting.v1 record.")
        attempts = _index(record.get("attempts"), "accounting attempts", private_ids=True)
        if not attempts:
            raise TaosError("The accounting file has no observed attempts.")
        stated = record.get("resource_time")
        if stated is not None and (not _text(stated) or len(stated) > 400 or "\n" in stated):
            raise TaosError("resource_time is one line of text saying where core and GPU time come from.")
        groups = {}
        recorded = dict.fromkeys(("state", "core_seconds", "gpu_seconds"), 0)
        states = {}
        for ident, attempt in attempts.items():
            output = attempt.get("output")
            if not _text(output) or output not in plan or not _count(attempt.get("worker_seconds")):
                raise TaosError("Each attempt needs a listed output and nonnegative whole worker seconds.")
            state = attempt.get("state")
            if state is not None:
                if not isinstance(state, str) or state not in STATES:
                    raise TaosError("An attempt's final state is one of " + ", ".join(STATES) + ".")
                recorded["state"] += 1
                states[state] = states.get(state, 0) + 1
            for kind in ("core_seconds", "gpu_seconds"):
                if kind in attempt:
                    if not _count(attempt[kind]):
                        raise TaosError("Core and GPU time are nonnegative whole seconds.")
                    recorded[kind] += 1
            groups.setdefault(output, []).append((ident, attempt))
        bought = {word: {"standing": word, "attempts": 0, "worker_seconds": 0, "core_seconds": None, "gpu_seconds": None,
                         "recorded": {"core_seconds": 0, "gpu_seconds": 0}} for word in WORDS}
        unplaced = []
        for output, group in groups.items():
            # One attempt stands behind the result a return describes. Without its name, several candidates stay unknown.
            behind = [ident for ident, attempt in group if attempt.get("state") in (None, "finished")]
            named = returns.get(output, {}).get("attempt")
            if named is None:
                chosen = behind[0] if len(behind) == 1 else None
            else:
                chosen = named if isinstance(named, str) and named in behind else None
            if behind and chosen is None:
                unplaced.append(output)
            for ident, attempt in group:
                state = attempt.get("state")
                if state in ENDED:
                    word = "fails"
                elif state in OPEN or chosen is None:
                    word = "unknown"
                else:
                    word = rows[output]["standing"] if ident == chosen else "stale"
                bought[word]["attempts"] += 1
                bought[word]["worker_seconds"] += attempt["worker_seconds"]
                for kind in bought[word]["recorded"]:
                    if kind in attempt:  # a missing time stays missing: it is never added as a zero
                        bought[word][kind] = (bought[word][kind] or 0) + attempt[kind]
                        bought[word]["recorded"][kind] += 1
        totals = {kind: sum(bought[word][kind] or 0 for word in WORDS) for kind, _ in KINDS}
        if not all(_count(value) for value in totals.values()):
            raise TaosError("The sum exceeds the supported whole-second range.")
    except (TaosError, ValueError, RecursionError) as exc:
        return dict(result, reason=f"Cannot use the accounting record. {exc}")
    return {"worker_seconds": totals["worker_seconds"], "attempts": len(attempts), "outputs": len(groups),
            "sha256": reference["sha256"],
            "core_seconds": totals["core_seconds"] if recorded["core_seconds"] else None,
            "gpu_seconds": totals["gpu_seconds"] if recorded["gpu_seconds"] else None,
            "recorded": recorded, "states": states, "bought": [bought[word] for word in WORDS],
            "unplaced": sorted(unplaced), "resource_time": stated, "reason": ""}


def _and(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _named(ids, limit=5):
    return _and(ids[:limit] + ([f"{len(ids) - limit:,} more"] if len(ids) > limit else []))


def target_lines(report):
    """Where the campaign stands against its target, every listed output holding, and what reaches it."""
    target, rows, batch = report["target"], report["outputs"], report["batch"]
    listed = target["listed"]
    if target["reached"]:
        return [f"Target reached: all {listed:,} listed outputs hold."]
    short = [f'{target[word]:,} {one if target[word] == 1 else many}'
             for word, one, many in (("fails", "fails", "fail"), ("stale", "is stale", "are stale"),
                                     ("unknown", "is unknown", "are unknown")) if target[word]]
    line = f'Target: all {listed:,} listed outputs hold. Now {target["holds"]:,} of {listed:,} hold.'
    line += f" {_and(short).capitalize()}." if short else " The manifest still needs reconciling."
    lines = [line]
    steps = [phrase + " " + _named(ids) for action, phrase in
             (("inspect", "inspect"), ("wait", "wait for"), ("retry", "review a retry of"), ("pilot", "plan the unstarted"))
             for ids in [[row["id"] for row in rows if row["action"] == action]] if ids]
    if steps:
        lines.append("To reach it: " + "; ".join(steps) + ".")
    runnable = {row["id"] for row in rows if row["action"] in ("retry", "pilot")}
    if batch and batch["estimates"] and runnable:
        covered = len(runnable & set(batch["ids"]))
        use = _and([f'{batch["estimates"][kind]:,} {unit}' for kind, unit in KINDS if kind in batch["estimates"]])
        scope = "every output that needs a run" if covered == len(runnable) else \
            f"{covered:,} of {len(runnable):,} outputs that need a run"
        lines.append(f"The proposed batch covers {scope}: about {use}." + (" It is on hold." if batch["state"] == "hold" else ""))
    return lines


def time_lines(report):
    """What the recorded time bought, by the standing of what each attempt was for."""
    measured = report["accounting"]
    if not measured.get("bought"):
        return []
    lines = ["What the recorded time bought:"]
    for bucket in measured["bought"]:
        if bucket["attempts"]:
            use, notes, held = [f'{bucket["worker_seconds"]:,} worker-seconds'], [], bucket["attempts"]
            for kind, unit in KINDS[1:]:
                known, label = bucket["recorded"][kind], ("Core" if kind == "core_seconds" else "GPU")
                if known == held:
                    use.append(f"{bucket[kind]:,} {unit}")
                elif known:
                    use.append(f"at least {bucket[kind]:,} {unit}")
                    notes.append(f" {label} time recorded for {known:,} of {held:,}.")
                elif measured["recorded"][kind]:
                    notes.append(f" {label} time not recorded.")
            lines.append(f'  {BOUGHT[bucket["standing"]]}: {_and(use)} across {held:,} '
                         f'attempt{"" if held == 1 else "s"}.' + "".join(notes))
    count = measured["attempts"]
    if measured["states"]:
        ended = [f'{measured["states"][state]:,} {state.replace("_", " ")}' for state in STATES if state in measured["states"]]
        missing = count - measured["recorded"]["state"]
        lines.append("Final states: " + _and(ended) + "." + (f" {missing:,} not recorded." if missing else ""))
    for kind, label in (("core_seconds", "Core"), ("gpu_seconds", "GPU")):
        if 0 < measured["recorded"][kind] < count:
            lines.append(f'{label} time was recorded for {measured["recorded"][kind]:,} of {count:,} attempts.')
    if measured["recorded"]["core_seconds"] or measured["recorded"]["gpu_seconds"]:
        lines.append("Core and GPU seconds are resource time: what was held for an attempt, not how much of it was used.")
        if measured.get("resource_time"):   # the record's own words, so a reader can tell a request from an allocation
            lines.append(f'The time record states where they come from: “{measured["resource_time"]}”')
    if measured["unplaced"]:
        lines.append(f'More than one attempt could stand behind {_named(measured["unplaced"])}. '
                     "Name the attempt in each return to place their time.")
    return lines


def accounting_line(measured, expected):
    if measured["worker_seconds"] is None:
        return "Worker time unknown. " + measured["reason"]
    return (f'{measured["worker_seconds"]:,} recorded worker-seconds across {measured["attempts"]} '
            f'attempt(s) covering {measured["outputs"]} of {expected} listed outputs.')


def register(verbs):
    parser = verbs.add_parser("hpc", help="inspect a compute campaign before choosing what to run")
    sub = parser.add_subparsers(dest="hpc_action", required=True)
    prompt = sub.add_parser("brief", help="give your agent a read-only inspection brief")
    prompt.add_argument("--question", required=True)
    prompt.add_argument("--setting", choices=SETTINGS, required=True)
    prompt.set_defaults(func=lambda args, paths: print(brief(args.question, args.setting)))
    inspect = sub.add_parser("review", help="compare the planned outputs with a local evidence packet")
    inspect.add_argument("packet", type=Path)
    inspect.add_argument("--json", action="store_true", help="return a report the HPC page can open")
    inspect.add_argument("--task", help="record the checked summary on this project task")
    inspect.add_argument("--campaign", help="stable campaign name within the task (default: primary)")
    inspect.add_argument("--agent", help="project actor filing this review (default: human)")
    inspect.set_defaults(func=_command)
    from . import hpc_account, hpc_pilot

    hpc_account.register(sub)
    hpc_pilot.register(sub)


def _command(args, paths):
    report = review(read_packet(args.packet), args.packet.parent)
    if args.task:
        from . import progress

        progress.record(paths, args.task, args.campaign or "primary", args.agent or "human", report)
    elif args.campaign is not None or args.agent is not None:
        raise TaosError("Give --task to associate a campaign or actor with a project task.")
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print(report["next"])
    for row in report["outputs"]:
        print(f"  {row['id']}  {LABELS[row['action']]}  {row['reason']}  {row['reference']}")
    if report["unexpected"]:
        print("Unlisted returns: " + ", ".join(report["unexpected"]))
    batch = report["batch"]
    if batch:
        print("Batch: " + ("Hold" if batch["state"] == "hold" else "Ready for owner review"))
        for issue in batch["issues"] + batch["warnings"]:
            print("  " + issue)
        if batch["estimates"]:
            print("  Estimated batch use: " + ", ".join(f"{key}={value}" for key, value in batch["estimates"].items()))
    print(accounting_line(report["accounting"], len(report["outputs"])))
    for line in report["record"]:
        print(line)
    if args.task:
        print(f"Project progress: ./taos usage progress --task {args.task}")
    print("Evidence packet SHA-256: " + report["packet_sha256"])
    print(report["scope"])
