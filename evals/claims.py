#!/usr/bin/env python3
"""Does this repository still stand behind what it says about itself?

`docs/CLAIMS.md` lists every claim with the code that implements it and the
test or the recorded run that checks it. This script reads that file back
against the repository as it is, and answers each row in the words TAOS uses
for any result:

  holds    every named test passed on this checkout, or the recorded number
           agrees with the evidence and its source files still match
  stale    the number was measured on code that has changed since
  fails    a check failed, its reference is invalid, or the quote disagrees
  unknown  the named check was skipped or there is no compatible record

    python3 evals/claims.py             every row; exits 1 only when one fails
    python3 evals/claims.py --strict    exits 1 unless every row holds (CI runs this)
    python3 evals/claims.py --json

The counted row reports collection. It makes no assertion that the suite passed.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import unittest
from decimal import localcontext
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO = Path(__file__).resolve().parents[1]
for entry in (str(REPO), str(REPO / "evals")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import measured  # noqa: E402
import session_footprint  # noqa: E402
from taos_core import basis  # noqa: E402

CLAIMS = REPO / "docs" / "CLAIMS.md"
README = REPO / "README.md"
RESULTS = REPO / "evals" / "results"
SOURCE_MAP_STUDIES = ("measurement_audit", "handoff_audit", "model_evaluation")
AUDITS = SOURCE_MAP_STUDIES + ("hpc_pilot_simulation", "standing_futures")
RUNS = ("at_revision", "mutations", "reuse_frontier", "session_footprint") + AUDITS
TICKED = re.compile(r"`([^`]+)`")
TEST_METHOD = re.compile(r"(tests|evals)/(test_[\w]+)\.py::([A-Za-z_]\w*)::(test_\w+)", re.ASCII)


def recorded(name: str) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads((RESULTS / (name + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def sources(folder: str) -> Dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted((REPO / folder).glob("*.py"))}


def defined(name: str, text: str) -> bool:
    return re.search(r"^\s*(def|class) {0}\b|^{0}\s*[:=]".format(re.escape(name)), text, re.M) is not None


def missing(token: str, code: Dict[str, str]) -> Optional[str]:
    """Check a code or file reference from the implementation column."""
    words = token.split()
    if token.startswith(".taos/") or not words:      # written at run time, not part of the repository
        return None
    if words[0] in ("python3", "./taos", "taos"):
        return next(("{0} is not a file".format(word) for word in words if word.endswith(".py") and not (REPO / word).is_file()), None)
    if "/" in token or token.endswith((".py", ".md", ".json")):
        return None if (REPO / token).exists() else "{0} is not a file".format(token)
    owner, _, name = token.rpartition(".")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9.]*", token):
        return None                                   # prose in ticks, not a name
    if not owner:
        return None if any(defined(name, text) for text in code.values()) else "nothing in taos_core defines {0}".format(name)
    homes = [code[owner + ".py"]] if owner + ".py" in code else [text for text in code.values() if defined(owner, text)]
    return None if any(defined(name, text) for text in homes) else "{0} is not defined".format(token)


class TestOutcomes(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.passed = set()

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.add(test.id())


def execute_named(references):
    """Run exact methods once. Retain each method's outcome, including fixture and subtest errors."""
    sys.path.insert(0, str(REPO / "tests"))
    suite = unittest.TestSuite()
    selected, verdicts = {}, {}
    for ref in sorted(set(references)):
        match = TEST_METHOD.fullmatch(ref)
        if not match:
            verdicts[ref] = basis.verdict(basis.FAILS, "expected file::class::test_method")
            continue
        folder, module, cls, method = match.groups()
        name = ".".join(([module] if folder == "tests" else [folder, module]) + [cls, method])
        try:
            loaded = list(unittest.TestLoader().loadTestsFromName(name))
        except Exception as exc:
            verdicts[ref] = basis.verdict(basis.FAILS, f"could not load test: {type(exc).__name__}: {exc}")
            continue
        source = (REPO / folder / (module + ".py")).resolve()
        if (len(loaded) != 1 or not isinstance(loaded[0], unittest.TestCase) or loaded[0].id() != name
                or Path(sys.modules[loaded[0].__class__.__module__].__file__).resolve() != source):
            verdicts[ref] = basis.verdict(basis.FAILS, "could not collect this exact test method")
            continue
        selected[name] = ref
        suite.addTest(loaded[0])
    result = TestOutcomes()
    suite.run(result)
    for name, ref in selected.items():
        verdicts[ref] = (basis.verdict(basis.HOLDS, "passed") if name in result.passed
                         else basis.verdict(basis.UNKNOWN, "no ordinary pass was observed"))

    def mark(test, state, why):
        name = getattr(test, "test_case", test).id()  # subtest results belong to their parent
        # unittest labels setup and teardown exceptions as "setUpClass (module.Class)", etc.
        fixture = re.fullmatch(r"(?:setUp|tearDown)(?:Class|Module) \(([\w.]+)\)", name)
        affected = [ref for key, ref in selected.items() if key.startswith(fixture[1] + ".")] if fixture else []
        for ref in affected or ([selected[name]] if name in selected else selected.values()):
            verdicts[ref] = basis.verdict(state, why)

    for test, reason in result.skipped:
        mark(test, basis.UNKNOWN, "skipped: " + reason)
    for test, _ in result.expectedFailures:
        mark(test, basis.FAILS, "expected failure")
    for test in result.unexpectedSuccesses:
        mark(test, basis.FAILS, "unexpected success on a test marked as an expected failure")
    for test, detail in result.failures + result.errors:
        mark(test, basis.FAILS, detail.strip().splitlines()[-1])
    return verdicts


def run_named(references):
    """A fresh interpreter loads this checkout. Rows sharing a test share its observed result."""
    refs = sorted(set(references))
    if not refs:
        return {}
    if os.environ.get("TAOS_RUNNING_CLAIM_TESTS"):
        return {ref: basis.verdict(basis.FAILS, "a named test tried to run the claim register recursively") for ref in refs}
    run = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--run-named"],
                         input=json.dumps(refs), capture_output=True, text=True, cwd=REPO,
                         env=dict(os.environ, TAOS_RUNNING_CLAIM_TESTS="1"))
    if run.returncode:
        reason = run.stderr.strip().splitlines()[-1:] or ["no test result"]
        return {ref: basis.verdict(basis.FAILS, "test runner failed: " + reason[0]) for ref in refs}
    try:
        observed = json.loads(run.stdout)
    except ValueError:
        observed = {}
    results = {}
    for ref in refs:
        item = observed.get(ref) if isinstance(observed, dict) else None
        if isinstance(item, dict) and item.get("state") in basis.STATES and item.get("reason"):
            results[ref] = item
        else:
            results[ref] = basis.verdict(basis.FAILS, "the test runner returned no verdict for this method")
    return results


def tested_row(what, how, code, results):
    implementation = TICKED.findall(what)
    if not implementation:
        return basis.verdict(basis.FAILS, "no implementation named")
    gone = [problem for token in implementation for problem in [missing(token, code)] if problem]
    names = TICKED.findall(how)
    if gone or not names or TICKED.sub("", how).strip(" ,"):
        return basis.verdict(basis.FAILS, "; ".join(gone) or "expected exact test methods in backticks")
    states = [results[name]["state"] for name in names]
    return basis.verdict(basis.worst(states), "; ".join(name + ": " + results[name]["reason"] for name in names),
                         tests=names)


def frontier(run: Dict[str, Any]) -> List[Any]:
    """The rows of the reuse experiment the documents quote: finest declaration, age limits, hidden input, the two isolated arms."""
    rows = {row["policy"]: row for row in run["rows"]}
    finest = max((row for row in run["rows"] if "domain(s) declared" in row["policy"]), key=lambda row: int(row["policy"].split()[1]))
    aged = [row for row in run["rows"] if row["policy"].startswith("rerun when older")]
    return [finest, aged, rows["TAOS, each check hides one folder it reads"], rows["TAOS, checks isolated, declared correctly"],
            rows["TAOS, checks isolated, each hides one folder"]]


UPKEEP_LABEL = "Cost of consulting six unchanged checks at three tree sizes"
ISOLATION_LABEL = "Added cost of isolating one check after an edit"
FIT_LABEL = "Fit changes among the declared-input pendulum cases"
CONTROL_LABEL = "Pendulum controls and independent numerical comparison"
HANDOFF_LABEL = "Requests for one pendulum check across three tasks"
MODEL_LABEL = "Faults detected before and after two offsetting score corrections"
MODEL_CHECKS_LABEL = "Checks requested after the four instrument edits"
PILOT_LABEL = "Wrong definite calls in the seeded pilot simulation"
PILOT_CASES_LABEL = "One planning decision per simulated case"
HISTORY_LABEL = "Disagreements with all inputs declared"
OMITTED_HISTORY_LABEL = "Disagreements with incomplete inputs and build records"
RETURNING_HISTORY_LABEL = "Disagreements after restoring an earlier set of files"


def audit_quotes(name, run):
    """Rebuild the headline from its raw record, using the study's independent reader where available."""
    if name == "measurement_audit":
        import review_measurement_audit as review
        with localcontext() as ctx:
            ctx.prec = 52
            totals = review.verify(run, (REPO / "examples/measurement/data/swings.csv").read_bytes())
        if run["absolute_tolerance"] != float(review.TOLERANCE):
            raise ValueError("the recorded tolerance differs from the independent comparison")
        cases = run["cases"]
        declared = [row for row in cases if row["cohort"] == "declared"]
        changed = [row for row in declared if row["estimate_changed"]]
        stale = sum(row["retained"] == "stale" for row in changed)
        passed = sum(row["fresh_exit"] == 0 for row in changed)
        failed = sum(row["fresh_exit"] == 1 for row in changed)
        return {
            FIT_LABEL: (f"{len(changed)} of {len(declared)} changed the fit. {stale} earlier passes became stale. "
                        f"Fresh checks passed in {passed} cases and failed in {failed}"),
            CONTROL_LABEL: (f"{totals['unclassified-input', 'unknown', 1]} unclassified edits returned unknown. "
                            f"{totals['omitted-input', 'holds', 1]} omitted-input edits kept an obsolete pass. "
                            f"All {sum(totals.values())} estimates and standard errors agreed within {run['absolute_tolerance']:g} m/s²"),
        }
    if name == "handoff_audit":
        import review_handoff_audit
        review_handoff_audit.verify(REPO, run)
        counts = run["counts"]
        tasks = {row["task"] for row in run["observations"]}
        return {HANDOFF_LABEL: (f"{counts['gate_requests']} requests from {len(tasks)} tasks, {counts['executions']} executions, "
                                f"{counts['reused']} reuses and {counts['exit_1']} failed check results")}
    if name == "model_evaluation":
        import review_model_evaluation
        summary = review_model_evaluation.verify(REPO / "examples/model_evaluation", run)
        case = next(row for row in run["cases"] if row["id"] == "offsetting-score-corrections")

        def detected(cells):
            return f"{cells['tp']}/{cells['tp'] + cells['fn']}"

        parts = []
        for group in ("pooled", "A", "B"):
            before = dict(zip(run["cell_order"], run["baseline_counts"][group]))
            parts.append(f"{group} {detected(before)} to {detected(case['counts'][group])} ({case['result_after_consultation'][group]})")
        return {MODEL_LABEL: ", ".join(parts), MODEL_CHECKS_LABEL: summary}
    if name == "standing_futures":
        readings = {}
        groups = set(run["regimes"])
        if groups not in ({"careful", "loose"}, {"careful", "loose", "returning"}):
            raise ValueError("the history study is missing a comparison or has an unrecognized condition")
        if "regimes_tested" in run and set(run["regimes_tested"]) != groups:
            raise ValueError("the history counts differ from the conditions tested")
        for key, label in (("careful", HISTORY_LABEL), ("loose", OMITTED_HISTORY_LABEL),
                           ("returning", RETURNING_HISTORY_LABEL)):
            if key not in groups:
                continue
            group = run["regimes"][key]
            histories, steps = group["histories"], group["steps"]
            if (type(histories) is not int or histories != run["parameters"]["histories"]
                    or type(steps) is not int or not 0 < histories <= steps):
                raise ValueError("the history counts differ from the study design")
            count = 0
            for row in group["readings"].values():
                starts, affected, observations = row["times_it_began"], row["histories"], row["task_steps"]
                if (any(type(n) is not int for n in (starts, affected, observations))
                        or not 0 < affected <= histories or not affected <= starts <= observations):
                    raise ValueError("inconsistent counts of repeated disagreements")
                count += observations
            readings[label] = (f"{count:,} task readings across {group['steps']:,} operations "
                               f"in {group['histories']} simulated histories")
        return readings
    import hpc_pilot_simulation as simulation
    simulation.verify_record(run)
    expected_ids = [key for key, _ in simulation.INVARIANTS]
    if [row["id"] for row in run["invariants"]] != expected_ids or run["cases"]["generated"] != run["parameters"]["cases"]:
        raise ValueError("the recorded cases or invariant roster differs from the simulation design")
    policy = next(row for row in run["policies"] if row["policy"] == "taos")
    accepted = run["cases"]["accepted"]
    if (accepted + run["cases"]["rejected"] != run["cases"]["generated"]
            or sum(policy[key] for key in ("right_conclusions", "wrong_conclusions", "no_conclusion")) != accepted):
        raise ValueError("the planning decisions do not account for the accepted cases")
    wrong = next(row for row in run["invariants"] if row["id"] == "a")
    return {
        PILOT_LABEL: (f"{wrong['count']:,} wrong in {wrong['examined']:,} definite calls across "
                      f"{accepted:,} accepted cases, seed {run['parameters']['seed']}"),
        PILOT_CASES_LABEL: (f"{policy['right_conclusions']:,} correct, {policy['wrong_conclusions']:,} wrong "
                            f"and {policy['no_conclusion']:,} unresolved in {accepted:,} cases"),
    }


def source_files(name, run):
    """Sorted repository paths in the experiment's own saved source manifest."""
    if name == "standing_futures":
        core = [path.relative_to(REPO).as_posix() for path in (REPO / "taos_core").glob("*.py")]
        return sorted([*core, "evals/standing_futures.py", "evals/standing_reference.py"])
    files = run["sources"] if name in SOURCE_MAP_STUDIES else run["measured_on"]["files"]["files"]
    return sorted(files)


def run_standing(name, run):
    """Compare the original source declaration, including its native manifest format."""
    if run is None:
        return basis.verdict(basis.UNKNOWN, f"no compatible evals/results/{name}.json")
    try:
        if name == "standing_futures":
            from refresh_results import history_record_reason
            revision = run.get("revision")
            if not isinstance(revision, dict) or not all(revision.get(key) for key in ("taos_core_sha256", "lab_sha256")):
                return basis.verdict(basis.UNKNOWN, "missing history study source fingerprints")
            issue = history_record_reason(run)
            return basis.verdict(basis.STALE, issue) if issue else basis.verdict(basis.HOLDS, "recorded study sources match")
        if name == "hpc_pilot_simulation":
            import hpc_pilot_simulation as simulation
            if run["measured_on"]["patterns"] != sorted(simulation.STANDS_ON):
                raise ValueError("the simulation source declaration differs")
        if name not in SOURCE_MAP_STUDIES:
            return measured.standing(run)
        import handoff_audit
        import measurement_audit
        import refresh_results
        readers = {"measurement_audit": lambda _: measurement_audit.sources(),
                   "handoff_audit": lambda _: handoff_audit.declared_sources(),
                   "model_evaluation": refresh_results.model_sources}
        saved = run.get("sources")
        if not isinstance(saved, dict) or not saved:
            return basis.verdict(basis.UNKNOWN, "no recorded source fingerprints")
        # The handoff and model generators read their relative paths from the checkout root.
        previous = Path.cwd()
        try:
            os.chdir(REPO)
            current = readers[name](saved)
        finally:
            os.chdir(previous)
        for path in sorted(current.keys() | saved.keys()):
            if current.get(path) != saved.get(path):
                return basis.verdict(basis.STALE, "source changed: " + path)
        return basis.verdict(basis.HOLDS, "recorded sources match")
    except (KeyError, TypeError, ValueError, OSError) as exc:
        return basis.verdict(basis.FAILS, "cannot verify recorded sources: " + str(exc))


def audited_result(name, run):
    standing = run_standing(name, run)
    if standing["state"] != basis.HOLDS:
        return standing, {}
    try:
        return standing, audit_quotes(name, run)
    except (KeyError, TypeError, ValueError, OSError, IndexError, StopIteration, ArithmeticError) as exc:
        return basis.verdict(basis.FAILS, "cannot verify recorded evidence: " + str(exc)), {}


def _interval_text(summary: Dict[str, float]) -> str:
    return "{median:.2g}× ({low:.2g} to {high:.2g})".format(**summary)


def timing_claims(run: Dict[str, Any]) -> Dict[str, str]:
    """Two ordered, Markdown-safe rows. Older runs retain the units they actually measured."""
    timing = run.get("timing")
    if timing is None:
        return {}
    sizes = timing["upkeep"]
    if "schema" in timing:
        from reuse_frontier import verify_timing
        verify_timing(run)
        by_size = ", ".join("{:,} files {}".format(size["files"], _interval_text(size["reference_ratio"])) for size in sizes)
        delta = timing["isolating_one_execution"]
        return {UPKEEP_LABEL: by_size + " the uncached check time (paired medians and 95% intervals)",
                ISOLATION_LABEL: _interval_text(delta["added_reference_ratio"]) +
                " the uncached check time (isolated minus open, {} paired edits, 95% interval)".format(delta["pairs"])}
    # Historical records contain absolute-time summaries only. Never infer paired ratios from them.
    by_size = ", ".join("{:,} files {:.1f} ms".format(size["files"], 1000 * size["seconds"]) for size in sizes)
    rows = {UPKEEP_LABEL: by_size + " (historical medians on one machine)"}
    if "isolating_one_execution" in timing:
        added = timing["isolating_one_execution"]
        rows[ISOLATION_LABEL] = ("{:.1f} ms added across {} pairs on one machine "
                                 "(historical median and reported interval {:.1f} to {:.1f} ms)").format(
            1000 * added["median_seconds"], added["pairs"], 1000 * added["low_seconds"], 1000 * added["high_seconds"])
    return rows


def effectiveness_claims(run: Dict[str, Any]) -> List[str]:
    finest, aged, hidden, alone, refused = frontier(run)
    return [
        "{0} executions, {1} wrong, in {2} results relied on".format(finest["executions"], finest["wrong"], run["relied_on"]),
        "{0} executions with {1} wrong".format(", ".join(str(row["executions"]) for row in aged),
                                               ", ".join(str(row["wrong"]) for row in aged)),
        "{0} wrong in {1} when every check hid one folder".format(hidden["wrong"], run["relied_on"]),
        "{0} of {1} runs passed when every check hid one folder and ran isolated; {2} executions, {3} wrong with everything declared".format(
            refused["passed"], refused["executions"], alone["executions"], alone["wrong"]),
    ]


def quoted(name: str, run: Dict[str, Any]) -> List[str]:
    """What a document may quote from a recorded run, rendered from the run and from nothing else."""
    if name == "session_footprint":
        return [session_footprint.quote(run)]
    if name == "at_revision":
        here = run["here"]
        parts = ["{0} of {1} fail at `{2}`".format(there["did_not_pass"], there["ran"], revision)
                 for revision, there in sorted(run["revisions"].items())]
        return ["; ".join(parts + ["{0} of {1} pass here".format(here["ran"] - here["did_not_pass"], here["ran"])])]
    if name == "mutations":
        return ["{0} of {1} seeded faults caught".format(run["caught"], run["faults"])]
    return effectiveness_claims(run) + list(timing_claims(run).values())


def quotable(name: str, run: Optional[Dict[str, Any]]) -> Optional[List[str]]:
    """`quoted`, or None when there is no run, or one written by an older version of its script."""
    try:
        return quoted(name, run) if run is not None else None
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def front_page(runs: Dict[str, Any], tests: int) -> List[str]:
    """The numbers README.md repeats. Each has to be there in these words, or the front page has drifted from the runs."""
    said = ["{0} tests".format(tests)]
    at, faults = [runs.get(name) if quotable(name, runs.get(name)) is not None else None for name in RUNS[:2]]
    reuse = runs.get("reuse_frontier")
    try:
        if reuse:
            effectiveness_claims(reuse)
    except (KeyError, TypeError, ValueError, IndexError):
        reuse = None
    if at:
        said.append(quoted("at_revision", at)[0].replace("; ", ", "))
    if faults:
        said.append("{0} of {1} removals are caught".format(faults["caught"], faults["faults"]))
    if reuse:
        finest, _, hidden, _, refused = frontier(reuse)
        said += ["{0} executions and {1} wrong reuses".format(finest["executions"], finest["wrong"]),
                 "{0} wrong reuses in {1}".format(hidden["wrong"], reuse["relied_on"]),
                 "{0} of {1} runs passed".format(refused["passed"], refused["executions"])]
    return said


def collected_tests() -> int:
    loader = unittest.TestLoader()
    suite = loader.discover(str(REPO / "tests"))
    if loader.errors:
        raise ValueError("Could not collect the complete test suite: " + "\n".join(loader.errors))
    return suite.countTestCases()


def register_rows(lines):
    """The original line and its four claim columns, shared with the site's evidence links."""
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 4 or not cells[0].strip("-: ") or cells[3] == "Status":
            continue
        yield line, cells


def check() -> List[Dict[str, Any]]:
    """One verdict per registered row and per selected README headline."""
    code = sources("taos_core")
    runs = {name: recorded(name) for name in RUNS}
    size = collected_tests()
    out: List[Dict[str, Any]] = []
    rows = [cells for _, cells in register_rows(CLAIMS.read_text(encoding="utf-8").splitlines())]
    observed = run_named(name for _, _, how, status in rows if status.startswith("tested") for name in TICKED.findall(how))
    audits = {}
    run_name = None
    for claim, what, how, status in rows:
        if status == "counted":
            verdict = (basis.verdict(basis.HOLDS, "counted in tests/ by unittest discovery") if size > 0 and what == f"{size} tests"
                       else basis.verdict(basis.FAILS, f"the suite contains {size} collected tests"))
        elif status.startswith("measured"):
            if how != "same":
                run_name = next((name for name in RUNS if f"evals/{name}.py" in how), None)
            if run_name is None:
                out.append(dict(basis.verdict(basis.FAILS, "no recorded study named"), claim=claim, where="docs/CLAIMS.md"))
                continue
            run = runs.get(run_name)
            error = None
            if run_name in AUDITS:
                if run_name not in audits:
                    audits[run_name] = audited_result(run_name, run)
                verdict, values = audits[run_name]
                if verdict["state"] == basis.HOLDS and values.get(claim) != what:
                    verdict = basis.verdict(basis.FAILS, "recorded evidence says: " + values.get(claim, "unknown claim for this study"))
                out.append(dict(verdict, claim=claim, where="docs/CLAIMS.md"))
                continue
            if run_name == "session_footprint" and run is not None:
                try:
                    said = [session_footprint.quote(run)]
                except (KeyError, TypeError, ValueError) as exc:
                    said, error = None, str(exc)
            elif run_name == "reuse_frontier" and run is not None:
                try:
                    if claim in (UPKEEP_LABEL, ISOLATION_LABEL):
                        rows = timing_claims(run)
                        said = [rows[claim]] if claim in rows else None
                    else:
                        said = effectiveness_claims(run)
                except (KeyError, TypeError, ValueError, IndexError) as exc:
                    said, error = None, str(exc)
            else:
                said = quotable(run_name, run)
            if error is not None:
                verdict = basis.verdict(basis.FAILS, "cannot read the recorded evidence: " + error)
            elif said is None:
                verdict = basis.verdict(basis.UNKNOWN, "evals/results/{0}.json holds no run of this script as it is; "
                                        "run it with --write".format(run_name))
            elif what not in said:
                verdict = basis.verdict(basis.FAILS, "the recorded run says: {0}".format(" | ".join(said)))
            else:
                verdict = measured.standing(run)
        elif status.startswith("tested"):
            verdict = tested_row(what, how, code, observed)
        else:
            verdict = basis.verdict(basis.FAILS, "unrecognized claim status: " + status)
        out.append(dict(verdict, claim=claim, where="docs/CLAIMS.md"))
    if not out:
        out.append(dict(basis.verdict(basis.FAILS, "no claim rows were found"), claim="Claim register", where="docs/CLAIMS.md"))
    page = README.read_text(encoding="utf-8") if README.is_file() else None
    if page is not None:
        phrases = [(f"{size} tests", basis.verdict(basis.HOLDS, "counted by unittest discovery"))]
        for name in ("at_revision", "mutations", "reuse_frontier"):
            standing = run_standing(name, runs[name])
            phrases.extend((phrase, standing) for phrase in front_page({name: runs[name]}, size)[1:])
        for phrase, standing in phrases:
            verdict = (standing if re.search(r"(?<!\d)" + re.escape(phrase), page)
                       else basis.verdict(basis.FAILS, "README.md does not contain this evidence-backed headline"))
            out.append(dict(verdict, claim="README.md repeats: {0}".format(phrase), where="README.md"))
    return out


def main(argv: Optional[List[str]] = None) -> int:
    words = list(argv if argv is not None else sys.argv[1:])
    if words == ["--run-named"]:
        with contextlib.redirect_stdout(sys.stderr):
            observed = execute_named(json.load(sys.stdin))
        print(json.dumps(observed))
        return 0
    rows = check()
    if "--json" in words:
        print(json.dumps(rows, indent=2, sort_keys=True))
    else:
        for row in rows:
            claim = row["claim"] if len(row["claim"]) <= 96 else row["claim"][:93] + "..."
            print("  {0:<8} {1}".format(row["state"], claim))
            if row["state"] != basis.HOLDS:
                print("  {0:<8} {1}".format("", row["reason"]))
        tally = ["{0} {1}".format(sum(1 for row in rows if row["state"] == state), state)
                 for state in basis.STATES if any(row["state"] == state for row in rows)]
        print("")
        print("{0} rows: {1}.".format(len(rows), ", ".join(tally)))
    strict = "--strict" in words
    return 1 if any(row["state"] == basis.FAILS or (strict and row["state"] != basis.HOLDS) for row in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
