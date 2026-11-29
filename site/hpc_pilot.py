"""The pilot decision on the HPC page. The page carries the same case files the command line reads."""
import json
from html import escape
from pathlib import Path

from taos_core import hpc_pilot as pilot

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("range-change", "station-frost", "dim-cells")
SOURCES = ("taos_core/hpc_pilot.py", "tests/test_hpc_pilot.py", "tests/test_hpc_pilot_browser.py",
           "evals/hpc_pilot_simulation.py", "evals/results/hpc_pilot_simulation.json",
           *(f"examples/hpc/pilot/{name}.json" for name in NAMES))
REPOSITORY = "https://github.com/JustinBen0131/ThesisAnalysisOS"
LEAD = "A batch can finish cleanly and still answer the old question. Try the decision on one case."
COMMANDS = ("./taos hpc pilot plan examples/hpc/pilot/range-change.json",
            "./taos hpc pilot read examples/hpc/pilot/range-change.json --world stale",
            "./taos hpc pilot read examples/hpc/pilot/range-change.json --world true-null")


def cases():
    return [pilot.read_json(ROOT / "examples/hpc/pilot" / f"{name}.json", "case") for name in NAMES]


def readings(case):
    """The plan and each saved return, in the words the command prints."""
    report = pilot.plan(case)
    blocks = [("The plan", pilot.plan_text(case, report))]
    chosen = report["choice"]
    if chosen == pilot.DESIGNED:
        members = report["design"]["probes"]
    else:
        offered = pilot.check_case(case)["pilots"]
        if not chosen:
            if not offered:
                return blocks
            # The cell-count example demonstrates why its last offered pilot is inconclusive.
            chosen = next(reversed(offered))
        members = offered[chosen]["probes"]
    for world in list(case.get("worlds", {}).values())[:2]:
        observed = {key: value for key, value in world["observations"].items() if key in members}
        receipt = pilot.read(case, chosen, observed, report["seal"])
        blocks.append((world["label"], pilot.receipt_text(case, receipt)))
    return blocks


def render(source=None):
    """`source` is the page's link to the archive of the exact commit this page was built from, when one exists.
    A finding then stays reproducible after the main branch moves on."""
    items = cases()
    first = items[0]
    download = (f' <a href="{escape(source)}" data-pilot-source data-source-download download>'
                'Download this exact version (ZIP)</a>' if source else "")
    static = "".join(f"<h3>{escape(title)}</h3><pre>{escape(text)}</pre>" for title, text in readings(first))
    data = json.dumps(items, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f"""<section class="hpc-pilot wrap" id="hpc-case" data-hpc-pilot data-repository="{REPOSITORY}" aria-label="Try a decision">
<div class="pilot-app" data-pilot-app hidden></div>
<div class="pilot-static" data-pilot-static><p class="pilot-kicker pilot-domain">{escape(first.get("domain", "Fictional case"))}</p><h2>{escape(first["title"])}</h2><p>{escape(first["question"])}</p>{static}
<p>Run it yourself in the downloaded project: <code>{escape(COMMANDS[0])}</code>{download}</p></div>
<script type="application/json" id="hpc-pilot-cases">{data}</script></section>"""


def markdown():
    lines = ["## Try a decision", "", LEAD, ""]
    for case in cases():
        lines.extend([f"### {case['title']}", "", case["question"], ""])
        for title, text in readings(case):
            lines.extend([f"**{title}**", "", "```text", text, "```", ""])
    lines.extend(["Reproduce the first case in the downloaded project, with no network:", "", "```sh", *COMMANDS, "```", ""])
    return "\n".join(lines)
