# What Still Holds

<a name="who-it-is-for"></a>
<a name="the-idea"></a>

**When your data or code changes, which results can you still use?** What Still Holds
keeps each result with the inputs and checks it depended on. You or your research agent can
see what still holds, what went stale, what failed and where the evidence is missing.

[Open What Still Holds](https://whatstillholds.com/) · [Start a research workspace](#shape-a-research-workspace) · [First task for an agent](https://whatstillholds.com/hpc/workspace/FIRST_TASK.md)

**Work locally or in the browser.** This repository contains the Python research engine, worked examples, and replayable evidence. In the web workspace, choose **Compile** to organize a question into tasks and prepare a handoff for your agent.

**Explore a real study.** In *The Primes Remember*, trace a mathematical claim to its computation and change one input in the example. Check what one prime contributes to the bound with `python3 research/publications/the-primes-remember/replay.py --check one-prime`. [Paper, source and claim map](research/publications/the-primes-remember/README.md) · [Publication board](research/publications/README.md)

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/story-dark-still.svg">
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/story-light-still.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/story-dark.svg">
    <img src="docs/story-light.svg" width="880" alt="A twenty-second film. Day 19: nineteen pieces of work each say finished. Back on day 1 an AI agent changed one setting, and with no record nothing says which of the nineteen stood on it, so all nineteen are in question. The same day with What Still Holds: asked why, the engine answers that the result is stale because model/settings.json changed, and says what to run next.">
  </picture>
</p>

<sub>The terminal lines in the film are what the engine printed in a [saved run](evals/results/followups/setting-change.json) of this story. [`docs/story.py`](docs/story.py) draws the film from that record, and the self-test suite fails if the two disagree.</sub>

| I want to… | On this page |
| --- | --- |
| Decide whether to rerun a cluster batch | [Check a compute campaign](#check-a-compute-campaign) |
| See which results survive an edit | [Check a measurement after an edit](#check-a-measurement-after-an-edit) |
| Reproduce a published result, or challenge one | [Reproduce or challenge a result](#reproduce-or-challenge-a-result) |
| Read the rule that decides, in the code | [Follow the record into the code](#follow-the-record-into-the-code) |
| Record a check in my existing work | [Use What Still Holds on your project](#use-what-still-holds-on-your-project) |
| Let another person or agent pick up where I stopped | [Shape a research workspace](#shape-a-research-workspace) |
| Find my way around the files | [What is in this repository](#what-is-in-this-repository) |

## Check a compute campaign

**Six jobs finished. Did the wider range actually run?** In this fictional
survey, the accepted range widened from 0–60 to 0–80. The six files still
returned 480 readings below 60 and none in either new interval. The files
might genuinely be empty there. Running the old recipe would give the same
zeros.

| What would you try? | What it can tell you |
| --- | --- |
| Repeat all six jobs · **180 worker-minutes** | Both explanations predict the same zeros again. The budget is 60 worker-minutes. |
| Test both ranges of one reference file beside a control · **14 worker-minutes** | The wider recipe counts 37 and 41 in the two new intervals. The old recipe counts zero in both. The control should still return 82. |

[Try the HPC decision](https://whatstillholds.com/hpc/#hpc-case) · [Inspect its inputs](examples/hpc/pilot/range-change.json) · [Review a finished batch](#after-the-batch)

<a name="decide-it-in-a-terminal"></a>

### Run the same case offline

Download and unzip the repository, or open an existing clone. From its top-level folder,
run the example with Python 3.9 or later. It creates a temporary research project.
[Download ZIP from GitHub](https://github.com/JustinBen0131/ThesisAnalysisOS/archive/refs/heads/main.zip) · [Get the exact source behind the live example](https://whatstillholds.com/source/)

```sh
./taos demo method
```

Follow the finding into the next research session. The job check passes, the
reference file reveals the old settings, and a simulated reviewer accepts the
finding. When another explanation is added, both the finding and that approval
become stale. The revised case calls for a 15-worker-minute test. All costs in
this example are simulated. [Read the command transcript](https://whatstillholds.com/records/method-transcript.txt) · [Six-job dataset and its check](examples/hpc/batch/README.md)

To inspect the original plan and its finding separately, run

```sh
./taos hpc pilot plan examples/hpc/pilot/range-change.json
./taos hpc pilot read examples/hpc/pilot/range-change.json --world stale
```

In the displayed return the reference counts are 0 and 0 and the control
returns 82. **Keep the 480 original-range readings.** Find and fix the old
recipe, then repeat the added-range counts. For the outcome in which the
zeros are real, replace `stale` with `true-null`. [Design a pilot for your campaign](policies/HPC.md#decide-before-a-rerun)

<details>
<summary>Inspect the finding and the observations that would reverse it</summary>

```text
Decided · One production file and both reference ranges

  Control: original range, one production file: 82
  Witness: range 60–70, reference file: 0
  Witness: range 70–80, reference file: 0

Every observation fits “The earlier recipe ran, so nothing above 60 was ever counted” and no other listed explanation.
Next: Find why the earlier recipe ran. After the fix, run the witness again, then rerun the added ranges for the six files. Keep the original-range results.

What still holds
  holds    Original-range counts from the six jobs (480 records)
  stale    Added-range zeros from the six jobs · run again after the fix

What would have reversed this
  All of these together would point to “The wider range ran and these six files hold nothing above 60”:
    Witness: range 60–70, reference file returning 37, as before
    Witness: range 70–80, reference file returning 41, as before
  One of them alone would not. A mixed return is read on its own.

Receipt SHA-256: 4c412016e34aeb4f0161d3b3377ba97704df2ffcc0953c7db58157968cdd2c81
```

To share a finding, save
the output from `read --json` as `receipt.json`. In a second checkout, run
`./taos hpc pilot verify receipt.json --case examples/hpc/pilot/range-change.json`.
For a receipt saved from v3, run the same command on its original case in the [v3 source download](https://whatstillholds.com/source/thesisanalysisos-ac336d41f7b7.zip).

If the budget cannot cover a test that separates the listed explanations,
the planner returns `no call`. [Example with insufficient budget](examples/hpc/pilot/dim-cells.json)

The finding depends on the explanations and predictions in the case. A source
field identifies the evidence offered for a reference value. The reviewer
judges its independence.

</details>

<a name="after-the-batch"></a>

### What did the finished batch deliver?

Four attempts finished in the six-stack GPU example. **Two of six outputs are ready to use.** One was checked against an earlier input, one exceeded its memory request, one is still running, and one finished without its output check.

```sh
./taos hpc review examples/hpc/gpu/campaign.json
```

The saved Slurm export accounts for **4,150 GPU-seconds of allocation** across seven attempts. The report places 1,300 behind reusable outputs, 1,200 in failed attempts, 600 behind an older result and 1,050 against outputs whose status is still unknown. Each interval is counted once. A device utilization measurement requires separate telemetry. [Inspect the GPU campaign](https://whatstillholds.com/hpc/#gpu-campaign) · [Check the decision for each stack](https://whatstillholds.com/hpc/#gpu-outputs) · [Read the Slurm export](examples/hpc/gpu/exports/sacct.txt) · [Convert a saved scheduler export](policies/HPC.md#from-a-saved-scheduler-export)

<details>
<summary>Try a three-job campaign with an empty input</summary>

Three sensor jobs used **220 worker-seconds**. Two outputs passed. The third returned zero of two expected readings. The transfer record identifies its empty input. Keep A and B and take C alone to the operator for a retry.

```sh
./taos usage progress --packet examples/hpc/campaign.json
```

Use `./taos hpc review examples/hpc/campaign.json` to trace each decision to the output and compare the recorded time with the retry estimate. [Campaign packet](examples/hpc/campaign.json) · [Recorded worker time](examples/hpc/returns/worker-accounting.json) · [Review your own batch](policies/HPC.md#evidence-format)

</details>

<a name="see-it-in-a-minute"></a>
<a name="run-the-offline-example"></a>

## Check a measurement after an edit

**Six pendulum swings gave 9.82 m/s².** The fit passed the study’s check. In
the audit, increasing the sixth period by 5% changed what a researcher could
carry forward.

| What changed? | What the record establishes |
| --- | --- |
| Only the plot style | The fit **holds**. The check never read that file. |
| The sixth period, from 2.19 to 2.2995 s | The old pass is **stale**. The measured input changed. |
| The fit ran on the revised data | **9.44 m/s²** falls below the 9.6 m/s² lower limit. The fresh check **fails**. |

[Recorded case `row-6-1.05`](evals/results/measurement_audit.json#L1374) · [Study design](docs/MEASUREMENT_AUDIT.md#fixed-design)

Run this named case locally in a temporary project. Its JSON records both the
standing of the earlier pass and the exit status of the fresh check.

```sh
python3 evals/measurement_audit.py --case row-6-1.05
```

The terminal demo makes a **smaller edit to the same swing**, from 2.19 to
2.21 s. Here the revised fit gives **9.75 ± 0.02 m/s²** and the fresh check
passes. In both examples What Still Holds flags the old pass as soon as its input changes.

```sh
./taos demo
```

Use `./taos demo --full` to see the commands, `--json` for their machine-readable
record, or `--keep` to change another reading yourself. You can also follow the
experiment in a browser. [Inspect the six readings](https://whatstillholds.com/evidence/pendulum/#readings-row-6-1.05)

<details>
<summary>Inspect the terminal record from the six-swing example</summary>

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  ┏━┓ ┏━┓ ┏━┓ ┏━┓   What Still Holds 5.0.0rc1             whatstillholds.com  │
│  ┃✓┃ ┃~┃ ┃×┃ ┃?┃   Every result is kept with what it stood on.               │
│  ┗━┛ ┗━┛ ┗━┛ ┗━┛   Ask it later: holds, stale, fails or unknown, and why.    │
└──────────────────────────────────────────────────────────────────────────────┘
Here: six pendulum swings, a fit for g, and a check that g is 9.6 to 10.0.

1  A result holds until what it stood on changes
   holds   the fit passes its check and the task closes: g = 9.82 +/- 0.02
   holds   the plot style is edited, which the check never read
   stale   one swing is measured again: data/swings.csv changed

2  A pass belongs to the files, not to the task
   holds   the check runs again on the new swing: g = 9.75 +/- 0.02
   holds   a second task asks the same check of the same files: not run twice

3  An instruction keeps its date
           February 10: "Use the tape-measured lengths" is in force
           March 2: "Use the laser-measured lengths" is in force
   stale   the task closed with neither on record, and its closure says so

4  Acceptance is of one version
           a person reads the fit and accepts the result
   stale   the code is edited afterwards: the acceptance was of the old version

5  A reminder shown is not a mistake repeated
           a new agent starts and is told the lesson in the person's own words
           asked later: 0 repeated, 0 followed, 1 not judged, of 1 times shown

6  A check passes only on what it declared
   fails   a check reads figures/style.txt but declared only the analysis
   holds   the declaration is corrected and the same check passes

18 commands ran in 0.5 s, and the record gave all 26 answers expected of it.
Each row is a real command and its answer. See them all: ./taos demo --full
Nothing of yours was touched. `./taos demo --keep` leaves the folder in place.
```

The check requires at least five swings, a fitted acceleration strictly between
9.6 and 10.0 m/s², and a standard error of at most 0.2 m/s². [Measurement inputs](examples/measurement/README.md) · [Read the check](examples/measurement/analysis/check.py)

</details>

<details>
<summary>Get a copy with Git</summary>

```sh
git clone https://github.com/JustinBen0131/ThesisAnalysisOS.git
cd ThesisAnalysisOS
./taos demo
```

</details>

<a name="try-the-decision-here"></a>

A separate example asks whether a simulated detector should reproduce an input
of 1,000 units or the real detector’s reading of 970. The check passes at both
settings. The reference measurement distinguishes them. The numbers illustrate
a decision drawn from dated project notes. [Try the decision](https://whatstillholds.com/decision/) · [Reproduce the stand-in](examples/instrument_setting/README.md)

<a name="three-studies-each-one-command"></a>

## Reproduce or challenge a result

**Can two passing instruments determine the signal?** Both read 1. They share an
unknown offset, so either a signal of 1 or a signal of 0 fits the readings.
Measure the offset independently and one explanation survives. Change what
that reference measures and watch its earlier proof expire.

```sh
python3 -B examples/check_span/demonstrate.py
```

[Follow the calibration change](https://whatstillholds.com/evidence/check-span/) · [Inspect the model and replay all 64 histories](examples/check_span/README.md#reproduce-the-experiments)

<a name="audit-a-measurement"></a>

**When does a changed fit need another check?** In the pendulum audit, all 27
edits that changed the fitted result made the old pass stale when the inputs
were fully declared. Fresh checks passed in 21 of those cases and failed in
six. When the input list omitted a data group, the old pass survived both
tested edits even though the fresh checks failed. These are selected edits
of one teaching dataset. [Study design and limits](docs/MEASUREMENT_AUDIT.md) · [Case-level observations](evals/results/measurement_audit.json)

```sh
python3 evals/measurement_audit.py --verify
python3 evals/review_measurement_audit.py
```

The first command reruns the cases. The second reconstructs the edits, fits
and uncertainties from the raw records with a separately written calculation.

<details>
<summary>See how the 24 single-period edits moved the fitted acceleration</summary>

![Change in fitted gravity when one of the six measured periods is shortened or lengthened. The 5% increase has its largest effect for the 1.2 m pendulum and brings the new fit below the lower limit.](site/assets/pendulum-sensitivity.png)

Each line follows one fractional edit across the six swing lengths. The dotted
limits apply to the fitted value. The check also limits its standard error.
[Inputs and observations for each case](evals/results/measurement_audit.json)

</details>

<a name="what-the-next-task-can-reuse"></a>

**Can a second task inherit the first fit?** In the handoff audit, restoring the
original bytes restored the original pass. Writing the same reading with
different decimals required a new pass. The verifier can reject a citation to
the wrong run even when its fitted value matches. [Handoff study and independent check](docs/HANDOFF_AUDIT.md)

<a name="can-two-corrections-conceal-a-failure"></a>

**Can a pooled score hide a failure?** In 16 invented instrument readings, the
pooled score stayed at six of eight known faults detected. One instrument fell
to two of four and failed its own check. The original scores, fixed predictions
and independent count are linked from the study. [Instrument comparison](docs/MODEL_EVALUATION.md)

<a name="the-measured-trade-off"></a>
<a name="what-is-tested"></a>

<details>
<summary>Inspect the software evidence, including the cost of an omitted input</summary>

| Experiment | Recorded result | Repeat |
| --- | --- | --- |
| Compare 22 historical counterexamples | 22 of 22 fail at `071a348`, 5 of 22 fail at `89f36ce`, 22 of 22 pass here | `python3 evals/at_revision.py` |
| Remove 40 protections individually | 40 of 40 removals are caught by the tests | `python3 evals/mutations.py` |
| Request six results after each of 60 edits | With all inputs declared, 60 executions and 0 wrong reuses. Rerunning every check took 360 executions. | `python3 evals/reuse_frontier.py` |
| Omit one input from each check | 150 wrong reuses in 360 requests in the open run. With inputs isolated, 0 of 366 runs passed, including the six initial runs. | Same reuse experiment |
| Cases in the self-test suite | 598 tests. CI exercises Python 3.9 and 3.12 on Linux and macOS. | `./taos selftest` |

Age limits on the same workload used 48–180 executions and relied on stale
results 30–161 times. These counts describe the constructed workload. Timing
depends on the checks, inputs and machine. [Reuse study](https://whatstillholds.com/studies/reuse-frontier/) · [Claim register and recorded timings](docs/CLAIMS.md)

</details>

`python3 evals/claims.py` checks the public claim register against the named
evidence. To challenge a result, identify the case, what the record says and an
observation that would change the conclusion. [Report a counterexample](CONTRIBUTING.md)

Ask a question or share an idea with other researchers in the [What Still Holds community discussion](https://github.com/JustinBen0131/ThesisAnalysisOS/discussions/18).

<a name="what-it-does-not-do"></a>

### What a verdict means

| Verdict | What the reader knows |
| --- | --- |
| `holds` | The recorded pass applies to the inputs and check as recorded. |
| `stale` | A condition the result depended on changed. A fresh check can pass or fail. |
| `fails` | The applicable check ran and failed. |
| `unknown` | The available evidence cannot establish the standing of the earlier result. |

In open mode a check can read a file it omitted from its declaration. Include
ignored data in a declared input group. For time-varying dependencies outside
the workspace, a maximum age bounds reuse. Isolated checks run on copies of
their declared inputs. The record identifies which filesystem and network
restrictions the machine could enforce. The researcher still judges the
scientific adequacy of the check. Human acceptance records a supplied reviewer
label for a particular version. [Input and isolation policy](policies/GATES.md) · [Scope of a shared review](SECURITY.md#working-with-a-shared-research-record)

<a name="reading-this-repository"></a>
<a name="the-parts"></a>
<a name="the-science-layer"></a>

## Follow the record into the code

Start at the comparison that gives a result its standing, follow it through one
task, and inspect a case designed to break it. For other questions the
documentation map groups the evidence, operating guides and specifications by
task. [Definition and limits of standing](docs/FOUNDATION.md) · [Trace one result](docs/ARCHITECTURE.md#follow-one-result) · [Counterexamples](tests/test_counterexamples.py) · [Documentation map](docs/README.md)

<a name="use-it-for-your-own-work"></a>
<a name="what-a-day-looks-like"></a>

## Use What Still Holds on your project

From your What Still Holds checkout, name your work folder, a check you trust, and the files it reads.
In this example the check reads the code under `analysis/` and the measurements under
`data/`. Include both, even when the data is ignored by Git.

```sh
./taos use ~/my-analysis --check "python3 analysis/check.py" --reads analysis --reads data
./taos why
./taos status
```

Change a measurement and run `./taos why` again. The earlier pass names the changed file.
Use the gate command printed at setup to check the new result.

What Still Holds keeps the task record in this copy’s Git-ignored `.taos/` directory.
In the work folder it adds marked instructions to `AGENTS.md` and `CLAUDE.md`
and a `.taos-link.json` pointer. It prints the command to unlink them.
[Work with one folder](MANUAL.md#record-a-check-in-your-own-folder) · [Daily commands](MANUAL.md#4-the-daily-loop) · [Register a prediction and grade it from observations](MANUAL.md#8a-changing-the-system-like-an-experiment)

<a name="shape-a-research-workspace"></a>

## Shape a research workspace

In the [web workspace](https://whatstillholds.com/), describe an investigation and choose **Compile**. The guest board stays in your browser. Open a task to prepare context for your agent, then review its contribution before applying it.

For a local project, use the commands in the [manual](MANUAL.md). The public software includes the [workspace configuration schema](taos_core/workspace_assets/workspace.schema.json) and the [reviewed pilot evidence](examples/hpc/aws_array/reviewed_pilot.json).

<a name="the-full-setup-with-an-agent"></a>

<details>
<summary>Set up a private project with an agent</summary>

Create a private copy using the [setup instructions](MANUAL.md#2-set-up-a-private-project).
Open that copy in Codex or Claude Code and send this first message.

```text
Read BOOTSTRAP.md in this repo and follow it exactly. Ask me the ten bootstrap questions in one message, then construct the OS from my answers. Do not touch anything outside this directory until I have answered.
```

The agent validates the answers, constructs the project and runs the doctor.
To review What Still Holds, start with the [agent instructions](AGENTS.md) and run
the temporary demo directly.

</details>

## What is in this repository

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/system-dark-still.svg">
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/system-light-still.svg">
    <source media="(prefers-color-scheme: dark)" srcset="docs/system-dark.svg">
    <img src="docs/system-light.svg" width="880" alt="How the parts connect. One rule for your results, the same rule for its own claims. A result in your project: you or your agent run taos, the command, which calls taos_core, the engine, which keeps the record in .taos, which answers holds, stale, fails or unknown. A claim in this repository: the public page built from site shows docs/CLAIMS.md, where every claim is one row. Each claim rests on an experiment and its saved run in evals, and tests fail when the two disagree. Around them: examples you can run offline, exchange notes cited by content address, the policies an assistant works under, and docs.">
  </picture>
</p>

<sub>The claim check gives each row of the [claim register](docs/CLAIMS.md) a verdict in the words the engine uses for your results. [`docs/system.py`](docs/system.py) draws the picture, and the self-test suite fails if a part it names is not in the tree.</sub>

| Path | What it is |
| --- | --- |
| [`taos`](taos) | The command. Everything below is reached through it. |
| [`taos_core/`](taos_core/README.md) | The engine: Python 3.9 or later, standard library only. |
| [`examples/`](examples/README.md) | Worked cases you can run offline. |
| [`docs/`](docs/README.md) | The documentation map, the method, the specification and each study. |
| [`evals/`](evals/README.md) | The experiments you can run again, with their saved results. The [claim register](docs/CLAIMS.md) keeps them apart from the findings it marks [reported, not reproducible here](docs/CLAIMS.md#reported-not-reproducible-here). |
| [`tests/`](tests/README.md) | The self-test suite. |
| [`site/`](site/README.md) | The public examples and the renderer for the standalone research site. |
| [`policies/`](policies/) | The rules an assistant works under, one topic per file. [`ROUTING.yaml`](policies/ROUTING.yaml) says which to read first. |
| [`kernels/`](kernels/), [`atoms/`](atoms/) | What an assistant reads first, and the corrections it keeps, each with a check a machine can run. |
| [`bootstrap/`](bootstrap/) | What [`BOOTSTRAP.md`](BOOTSTRAP.md) asks and reads when it sets up a private copy. |
| [`exchange/`](exchange/README.md) | Research notes that cite each other by content address. |
| [`AGENTS.md`](AGENTS.md) | The one instruction every assistant reads: the contract a set-up copy gives it. |
| [`CLAUDE.md`](CLAUDE.md) | Imports `AGENTS.md` for Claude Code and adds only what is specific to that runtime. |
| [`.claude/`](.claude/), [`.codex/`](.codex/), [`.agents/`](.agents/), [`hooks/`](hooks/) | The settings, skills and guard those assistants run under. They are live in this checkout too. |
| [`.github/`](.github/) | The checks run on every push and pull request, starting with the self-test suite and the claim check. A separate workflow publishes the reviewed website. |

## Lineage

This independent research prototype grew out of work coordinating AI agents
during a physics thesis. The method draws on established work in build
systems and truth maintenance. The controlled studies test mechanisms in
specified cases. Whether using the system improves scientific outcomes remains
an empirical question. [Method](docs/METHOD.md) · [Design history](docs/LINEAGE.md)

To cite a study, include its saved result and the full commit printed by
`git rev-parse HEAD` in the clean checkout you used. The tagged software
release has its own citation. [Citation metadata](CITATION.cff)

## License

You can use, modify and redistribute this software, including commercially,
under the Apache License 2.0. Redistributors must include the license, retain
applicable notices and mark files they change. [License](LICENSE) · [Attribution notice](NOTICE)

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [Worked examples](examples/README.md)

<sub>[Documentation map](docs/README.md)</sub>
<!-- /trail -->
