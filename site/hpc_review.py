"""Researcher intake and report reading for the same local reviewer used by the CLI."""
import csv
from html import escape
from pathlib import Path

from taos_core import hpc

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/hpc/campaign.json"
GPU_EXAMPLE = ROOT / "examples/hpc/gpu/campaign.json"
SOURCES = ("policies/HPC.md", "taos_core/hpc.py", "tests/test_hpc_review.py", "examples/hpc/campaign.json",
           "examples/hpc/returns/A.json", "examples/hpc/returns/B.json", "examples/hpc/returns/C.json",
           "examples/hpc/returns/C-transfer.txt", "examples/hpc/returns/worker-accounting.json", "taos_core/progress.py",
           "taos_core/hpc_account.py", "tests/test_hpc_record.py", "tests/test_hpc_account.py",
           "examples/hpc/gpu/campaign.json", "examples/hpc/gpu/returns/accounting.json", "examples/hpc/gpu/exports/sacct.txt",
           "examples/hpc/gpu/returns/stack-01.json", "examples/hpc/gpu/returns/stack-02.json",
           "examples/hpc/gpu/returns/stack-03.json", "examples/hpc/gpu/returns/stack-04-memory.txt")
BLANK = "Which outputs can I reuse, and what still needs a run?"
BRIEF_LINK = "inspection-brief.txt"
REPORT_LINK = "sample-review.json"
GPU_REPORT_LINK = "gpu-review.json"


def sample_review():
    return hpc.review(hpc.read_packet(EXAMPLE), EXAMPLE.parent)


def gpu_review(packet=None):
    if packet is None:
        packet = hpc.read_packet(GPU_EXAMPLE)
    return hpc.review(packet, GPU_EXAMPLE.parent)


GPU_OUTCOMES = (("holds", "Usable outputs"), ("fails", "Failed attempts"),
                ("stale", "Earlier results"), ("unknown", "Unresolved attempts"))


def gpu_table(buckets=()):
    amounts = {}
    for bucket in buckets:
        attempts, known = bucket["attempts"], bucket["recorded"]["gpu_seconds"]
        if not attempts:
            amount = "No attempts"
        elif not known:
            amount = "Unreported"
        elif known < attempts:
            amount = f"At least {bucket['gpu_seconds']:,} ({known} of {attempts} reported)"
        else:
            amount = f"{bucket['gpu_seconds']:,}"
        amounts[bucket["standing"]] = amount
    rows = "".join(f'<tr data-standing="{word}"><th scope="row">{label}</th>'
                   f'<td>{escape(amounts.get(word, ""))}</td></tr>' for word, label in GPU_OUTCOMES)
    return ('<table class="compute-time"><caption>Where the recorded GPU time went</caption>'
            '<thead><tr><th scope="col">Attempt outcome</th><th scope="col">GPU-seconds</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')


def gpu_outputs(packet, report):
    """Pair each displayed decision with the original evidence in this published example."""
    returns = {row["id"]: row for row in packet["returns"]}
    export = "exports/sacct.txt"
    with (GPU_EXAMPLE.parent / export).open(encoding="utf-8", newline="") as source:
        records = csv.DictReader(source, delimiter="|")
        jobs = [(row["JobName"], row["JobID"], records.line_num) for row in records]
    items = []
    for output in report["outputs"]:
        name = output["id"]
        returned = returns[name]
        anchor = ""
        if "receipt" in returned:
            path = returned["receipt"]["file"]
            label = "Read the earlier output check" if output["standing"] == "stale" else "Read the output check"
        elif "diagnosis" in returned:
            path = returned["diagnosis"]["reference"]
            label = "Read the failure note"
        else:
            attempt = returned.get("attempt")
            matches = [(job, line) for stack, job, line in jobs if stack == name and (attempt is None or job == attempt)]
            if len(matches) != 1:
                raise ValueError(f"The review must identify one scheduler record for {name}.")
            job, line = matches[0]
            path = export
            anchor = f"#L{line}"
            label = f"See job {job} in the Slurm export"
        source_path = f"examples/hpc/gpu/{path}"
        if source_path not in SOURCES:
            raise ValueError(f"The GPU example links to an unpublished source: {source_path}")
        link = f"../source/files/{escape(source_path, quote=True)}.html{anchor}"
        action = escape(hpc.LABELS[output["action"]])
        items.append(f'<li data-output-id="{escape(name, quote=True)}"><strong>{escape(name)} · {action}</strong>'
                     f'<p>{escape(output["reason"])}</p><a href="{link}">{escape(label)}</a></li>')
    return ('<details class="compute-output-list"><summary>Inspect each output</summary>'
            '<ul class="compute-rows" id="gpu-outputs">' + "".join(items) + '</ul></details>')


def record_block(report, outputs=""):
    target, usage = report["target"], report["accounting"]
    counts = " · ".join(f"{target[word]} {label}" for word, label in
                        (("fails", "failed"), ("stale", "stale"), ("unknown", "unknown")) if target[word])
    if not counts:
        counts = "Every listed output passed its current check." if target["reached"] else "The manifest needs reconciling."
    keep = [row["id"] for row in report["outputs"] if row["action"] == "keep"]
    names = " and ".join(keep) if len(keep) < 3 else ", ".join(keep)
    reuse = f"Reuse {names}. " if keep else ""
    table = gpu_table(usage["bought"]) if usage.get("bought") and usage["recorded"]["gpu_seconds"] else ""
    rows = "".join(f"<p>{escape(line.strip())}</p>" for line in report["record"])
    return (f'<div class="compute-decision"><p class="compute-target" data-campaign-target>'
            f'{target["holds"]} of {target["listed"]} hold</p><p class="compute-counts">{escape(reuse)}{counts}</p>{table}{outputs}'
            f'<details class="compute-transcript"><summary>Read the full command output</summary>'
            f'<div class="compute-record" data-campaign-record>{rows}</div></details></div>')


def default_brief():
    return hpc.brief(BLANK, "other")


def reading():
    return (f"## Review your own run\n\nStart with your research question and the expected outputs. "
            f"[Download the inspection brief]({BRIEF_LINK}) and give it to your agent. "
            "It works from your local manifest, run records and output checks. "
            f"Run `{hpc.EXPORT_REVIEW}` in the downloaded project and open `review.json` on the page. "
            "For recorded worker time and output coverage, run `./taos usage progress --packet campaign.json`. "
            "[Inspect the decision and source for each image stack](./#gpu-outputs) or "
            f"[download the six-stack GPU review]({GPU_REPORT_LINK}). "
            f"[Read the fictional three-sample report]({REPORT_LINK}) or "
            "[inspect its three recorded run times](../source/files/examples/hpc/returns/worker-accounting.json.html).\n\n")


def render():
    report = sample_review()
    gpu_packet = hpc.read_packet(GPU_EXAMPLE)
    gpu = gpu_review(gpu_packet)
    settings = "".join(f'<option value="{key}" data-guidance="{escape(guidance, quote=True)}">{escape(label)}</option>'
                       for key, (label, guidance) in hpc.SETTINGS.items())
    example_rows = "".join(f'<li><strong>{escape(row["id"])} · {escape(hpc.LABELS[row["action"]])}</strong>'
                           f'<p>{escape(row["reason"])}</p><small>{escape(row["reference"])}</small></li>'
                           for row in report["outputs"])
    return f"""<div class="compute-intake" data-compute-intake data-format="{hpc.REPORT}" data-packet-format="{hpc.EVIDENCE}">
<p class="hpc-section-intro">Which results can you keep? Give your agent a question and bring back a review of the files it found.</p>
<fieldset class="pilot-form" data-question-panel aria-label="Prepare an agent brief" hidden>
<label class="pilot-field"><span>Your research question</span><input name="question" maxlength="500" required placeholder="Which samples need another run after the transfer?"></label>
<label class="pilot-field"><span>Where does the work run?</span><select name="platform"><option value="">Choose an environment</option>{settings}</select></label>
<button type="button" class="pilot-primary" data-make-brief>Prepare my agent brief</button>
<p role="status" data-brief-status></p>
<div class="pilot-result" data-brief-result hidden><h3 tabindex="-1">Your inspection brief</h3>
<p>Give these instructions to the agent that can read your project folder. It will return a review you can open below.</p>
<div class="pilot-export"><button type="button" data-copy-brief>Copy brief</button>
<button type="button" data-save-brief>Save as text</button></div>
<details class="pilot-plain"><summary>Read the instructions</summary><pre data-brief-body></pre></details></div></fieldset>
<template data-brief-template>{escape(hpc.BRIEF)}</template>
<p class="pilot-local"><a href="{BRIEF_LINK}" download>Download a blank inspection brief</a> · <a href="../source/files/policies/HPC.md.html">Read the policy</a> · <a href="../source/">Get the matching project source</a></p>
<div class="pilot-form compute-read">
<h3 id="campaign-review" tabindex="-1">Review a finished batch</h3><p>Try the six-stack example or open a review from your own project. Your file stays in this browser.</p>
<template data-gpu-table>{gpu_table()}</template>
<label class="pilot-field" data-import-label hidden><span>Open a review file (.json)</span><input type="file" data-review-file accept=".json,application/json"></label>
<p role="status" data-report-status></p><div aria-live="polite" data-imported></div>
<details class="compute-example" data-review-command data-reader-v4-cli><summary>Make a review from my campaign packet</summary>
<p>In your TAOS folder, replace <code>campaign.json</code> with the path to your packet. Choose the resulting <code>review.json</code> above.</p>
<pre><code>{escape(hpc.EXPORT_REVIEW)}</code></pre></details>
<details class="compute-example" data-record-example><summary>Inspect the six-stack GPU campaign</summary>
<p id="gpu-campaign">Seven attempts ran across six image stacks in this fictional Slurm batch.</p>
{record_block(gpu, gpu_outputs(gpu_packet, gpu))}
<p><a href="../source/files/examples/hpc/gpu/campaign.json.html">Read the campaign packet</a> · <a href="../source/files/examples/hpc/gpu/exports/sacct.txt.html">See the saved scheduler export behind its time record</a></p>
<p><a href="{GPU_REPORT_LINK}" download>Download this GPU review (JSON)</a></p></details>
<details class="compute-example"><summary>Read the fictional three-sample review</summary>
<p>{escape(hpc.accounting_line(report["accounting"], len(report["outputs"])))} <a href="../source/files/examples/hpc/returns/worker-accounting.json.html">See the three recorded run times</a>.</p>
<p>{escape(report["next"])}</p>{record_block(report)}<ul class="compute-rows">{example_rows}</ul>
<p><a href="{REPORT_LINK}" download>Download this review (JSON)</a></p></details>
<p>In your project, use <code>./taos hpc review campaign.json --task TASK-ID</code> to file your review. Open <code>./taos usage progress --task TASK-ID</code> to see it beside your checks and approvals.</p>
<p class="pilot-local">A shared review includes your research question, output labels, evidence paths and check settings.</p>
<noscript><p>Read the example here. For your own project, the command prints every finding in plain text.</p></noscript>
</div></div>"""
