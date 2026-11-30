"""A worked measurement question, read from the study's retained observations."""
import hashlib
from html import escape
import json


DIRECTORY = "examples/check_span/"
ROUTE = "evidence/check-span/"
TITLE = "Can two passing instruments tell you the signal?"
SOURCES = tuple(DIRECTORY + name for name in (
    "README.md", "check_span.py", "model.json", "demonstrate.py", "study/reproduce.py",
    "study/observed.json", "study/histories.json", "study/PREDICTIONS_HISTORIES.md",
))
DEMO = "python3 -B examples/check_span/demonstrate.py"
REPLAY = "python3 -B examples/check_span/study/reproduce.py"


def pages(repo):
    folder = repo / DIRECTORY
    observed = json.loads((folder / "study/observed.json").read_bytes())
    histories = json.loads((folder / "study/histories.json").read_bytes())
    checker = hashlib.sha256((folder / "check_span.py").read_bytes()).hexdigest()
    if not all(record["pass"] and record["checker_sha256"] == checker for record in (observed, histories)):
        raise ValueError("The calibration study needs a replay against the current checker.")
    case = observed["calibration"]
    pair = case["worlds"]
    summary = histories["summary"]
    if (not case["correct"] or len(pair) != 2 or pair[0]["channels"] != pair[1]["channels"]
            or pair[0]["signal"] == pair[1]["signal"] or case["before"]["status"] != "underdetermined"
            or case["resolved"]["status"] != "identified"
            or case["reference_revised"]["expired"] != ["offset_reference"]
            or case["after_remeasure"]["follow_up"]["status"] != "no resolving batch"):
        raise ValueError("The observations no longer establish the published calibration comparison.")
    readings = pair[0]["channels"]
    lead = (f"Channel A reads {readings[0]}. Channel B reads {readings[1]}. "
            "Both instruments measure the signal plus the same unknown offset. "
            "Which part of either reading came from the signal?")
    column_names = ("Signal", "Shared offset", "Channel A", "Channel B")
    rows = [(row["signal"], row["offset"], *row["channels"]) for row in pair]
    first = next(row for row in pair if str(row["signal"]) == case["resolved"]["value"])
    reference = (f"An independent reference measures only the offset. It reads {first['reference']}. "
                 f"Subtract that offset from either channel and the signal is {first['signal']}.")
    change = ("Now the reference is recalibrated to measure signal plus offset too. Its old reading expires. "
              "Taking a fresh reading with the revised reference still leaves both explanations possible.")
    outcomes = (f"The study followed {len(histories['cases'])} synthetic histories. In every case the original "
                f"readings were current and mutually consistent. In {summary['all_current_unsupported']} histories, "
                "those readings still left the target unresolved. "
                f"After a calibration change, {summary['identified_after_withdrawal']} histories still determined "
                f"the target, {summary['identifiable_only_after_reacquisition']} needed another measurement, and in "
                f"{summary['no_resolving_batch_even_with_all_rows']} no allowed measurement could settle it.")
    surviving = (f"In {summary['old_witness_gone_but_target_survives']} of the {summary['identified_after_withdrawal']} "
                 "that still determined the target, the original proof expired. Other readings already on file "
                 "established the same answer.")
    comparison = (f"Across the {summary['comparable_histories']} achievable histories, remeasuring every stale "
                  f"check cost {summary['rerun_all_cost_on_comparable']} simulated units. The checker and a "
                  f"separate solver given the same information both found batches totaling "
                  f"{summary['minimum_cost_on_comparable']} units.")
    miss = case["out_of_model"]
    limit = (f"The model assumes exact linear responses to a single fixed state. In a control with an "
             f"unlisted instrument bias, the model determined a signal of {miss['declared_model_value']}. "
             f"The simulated signal was {miss['actual_signal']}. The person using the result still has to "
             "justify the model and the calibration.")
    sections = (("Measure the offset", (reference, change)), ("After the calibration changed", (outcomes, surviving, comparison)),
                ("When the model is wrong", (limit,)))
    raw = "../../source/raw/" + DIRECTORY
    source = "../../source/files/" + DIRECTORY
    links = (("Read the assumptions", source + "README.md.html"),
             ("Inspect the calibration results", raw + "study/observed.json"),
             ("Inspect all paired histories", raw + "study/histories.json"),
             ("Read the predictions made before testing", source + "study/PREDICTIONS_HISTORIES.md.html"))
    body = (f'<section class="hero slim"><div class="wrap"><p class="kicker">Measurement and calibration</p>'
            f'<h1>{TITLE}</h1><p class="lead">{escape(lead)}</p></div></section>'
            '<section><div class="wrap prose"><h2>Two explanations fit the readings</h2>'
            '<table class="claims"><thead><tr>'
            + "".join(f'<th scope="col">{column}</th>' for column in column_names)
            + '</tr></thead><tbody>'
            + "".join('<tr>' + ''.join(f'<td>{escape(str(value))}</td>' for value in row) + '</tr>' for row in rows)
            + '</tbody></table>')
    markdown = ["# " + TITLE, "", lead, "", "## Two explanations fit the readings", "",
                "| " + " | ".join(column_names) + " |", "| --- | --- | --- | --- |",
                *["| " + " | ".join(map(str, row)) + " |" for row in rows], ""]
    for heading, paragraphs in sections:
        body += f'<h2>{escape(heading)}</h2>' + ''.join(f'<p>{escape(text)}</p>' for text in paragraphs)
        markdown += ["## " + heading, ""]
        for text in paragraphs:
            markdown += [text, ""]
    body += ('<h2>Reproduce it</h2><p>From the top of the <a href="../../source/">source checkout</a>, '
             'run the calibration change or replay every case.</p>'
             f'<pre class="shell"><code>{DEMO}\n{REPLAY}</code></pre><p>'
             + ' · '.join(f'<a href="{href}">{label}</a>' for label, href in links)
             + '</p><p><a href="../../hpc/#hpc-case">Choose a reference for a cluster batch</a></p></div></section>')
    markdown += ["## Reproduce it", "", "From the top of the [source checkout](../../source/), run the calibration "
                 "change or replay every case.", "", "```sh", DEMO, REPLAY, "```", "",
                 " · ".join(f"[{label}]({href})" for label, href in links), "",
                 "[Choose a reference for a cluster batch](../../hpc/#hpc-case)", ""]
    return body, "\n".join(markdown)
