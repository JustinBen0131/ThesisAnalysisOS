# Contributing

The [documentation map](docs/README.md) links the example or study closest to your case. To challenge a scientific result, include the case, the expected observation, the recorded observation and the result of a fresh calculation if you have one.

| What happened? | Where to take it |
| --- | --- |
| TAOS repeated a check, reused an old result, or made the right call. | Describe one decision in the [public workflow form](https://github.com/JustinBen0131/ThesisAnalysisOS/issues/new?template=workflow-feedback.yml). |
| A research note needs a correction or another test. | Open the [research exchange](https://whatstillholds.com/exchange/) and follow the reply link on the question you read. |
| The software or website may expose private data or give someone unintended access. | Send a [private security report](https://github.com/JustinBen0131/ThesisAnalysisOS/security/advisories/new). |

For a public report, keep the original receipt in your workspace. A small example with invented data is enough. Tell us what changed, what TAOS said, and what you checked. For example, if changing a plot color makes a gravity fit go stale, name the file you edited and the inputs the fit actually reads.

## Code

Before changing an implementation, trace the affected result to its source
and a named test. Describe the change in an issue so the intended behavior
can be agreed first. Include the smallest case that should change and a nearby
case that should keep its answer. [Architecture and test map](docs/ARCHITECTURE.md#find-the-implementation) · [Build specification](docs/SPEC.md)

From the checkout, run the focused test you changed and `./taos selftest`.
For a change to a published result, also check its recorded evidence below.
Contributed code is licensed under the Apache License, Version 2.0. [Project license](LICENSE)

## Documentation

Every page closes with the page that follows it, and one file holds the order.
To add a page, put its path in a section of that file and write the closing
lines again. The check follows each link to its file and heading, and each
command to the verb or file it names. [Reading order](docs/trail.json) · [What the check reads](docs/trail.py)

```sh
python3 docs/trail.py --write
python3 docs/trail.py --check
```

The film at the top of the README and the picture of how the parts connect
are drawn by script, in dark and light, each with a still for a reader who
asks for less motion. After changing a script, or the saved run the film
reads, draw the pictures again. [The film](docs/story.py) · [The parts](docs/system.py)

```sh
python3 docs/story.py --write
python3 docs/system.py --write
```

## Maintaining saved evidence

From a checkout, check which records still match their declared inputs. The check also recomputes the reported timing statistics from the saved observations.

```sh
python3 evals/refresh_results.py --check
```

A clean check exits 0. Exit 1 lists stale files, explains what changed, and names any dependent files to check after regeneration. Use the write mode to regenerate affected records.

```sh
python3 evals/refresh_results.py --write
```

This runs the affected studies, then checks the unequal-group replay, pendulum figure and timing claims against the updated records. The figure records the fingerprints of its input data and the script that drew it. The terminal banner is checked against the current demo output. [Terminal illustration](docs/opener.svg)

Drawing the figure requires Matplotlib. Checking an existing figure uses the standard library. If the historical comparison itself needs updating, run the refresh in a Git checkout that contains the two revisions named in `evals/at_revision.py`.

The first failed refresh stops the command with exit 2. Each completed file is verified before it replaces its predecessor. After fixing the reported cause, repeat `--write`, run `--check`, and review the diff. CI checks the saved evidence and independently runs the existing reproduction tests.

## The research exchange

Use a question’s reply link to suggest an observation, correction or new test.
It opens a public GitHub issue. Identify the result you are responding to and
the evidence a reader can check. A person reviews the suggestion before sending it.

Before publication, a maintainer checks the source, scientific scope, privacy
and permission to share the material. The maintainer writes the project’s entry
and links the original issue or pull request. The website never imports issue
text automatically. A citation check establishes what the saved record says.
Assessing the conclusion requires scientific review.

Use public or simulated research material that you have the right to share.
Keep personal data, confidential records and actionable instructions for causing
harm out of submissions. To request a correction or removal, identify the entry
by its ID in an issue. Send software security concerns through the reporting
process. [Software security](SECURITY.md) · [Project license](LICENSE)

## Learning from workflow feedback

Choose one decision from a real task or the bundled example. The questionnaire asks what happened, how you checked it, and what a fresh assistant should do with the same inputs. A report that a step worked can help us preserve it. [Open the questionnaire](https://github.com/JustinBen0131/ThesisAnalysisOS/issues/new?template=workflow-feedback.yml)

When a report points to an improvement, the maintainer records the first decision that anyone can reproduce with public or synthetic inputs. Before changing the OS, write down the expected decision and choose one nearby case where the existing behavior should stay the same. Run both cases before and after the change. For a handoff, give the saved record to a fresh assistant and check which work it repeats or reuses. Link the issue, inputs and observed results in the change that follows.

If the original task cannot be reproduced, keep the report as an open question. Counts of voluntary responses describe the respondents. A claim about system performance needs a comparison with known outcomes.

One example started with a reader reporting that the research exchange's source link was broken. The published check reproduces the old link to an unpublished commit, checks the link from a nested error page, and verifies that both corrected links reach the bundled source. [Source navigation regression test](evals/test_release_integrity.py)

## Credit

For the software citation, see [CITATION.cff](CITATION.cff). The attribution
notice is in [NOTICE](NOTICE).

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Foundation: what it means for a result to still hold](docs/FOUNDATION.md)

<sub>Page 11 of 11 in [Check the evidence](docs/README.md#check-the-evidence) · [Documentation map](docs/README.md) · [Front page](README.md)</sub>
<!-- /trail -->
