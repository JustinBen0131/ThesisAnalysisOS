# Documentation map

Choose the question you are trying to answer. All of the reproduced studies
below can be read from a checkout. The offline examples require Python 3.9 or
later and use its standard library.

## Start

| I want to… | Start here |
| --- | --- |
| Decide whether to rerun a cluster batch | [Try the six-job decision](../README.md#check-a-compute-campaign). Use the reference file to distinguish a genuine zero from the old settings. Follow the finding through a new challenge with `./taos demo method`. [Run the same case offline](../README.md#run-the-same-case-offline). |
| Review a batch that has already finished | [Trace the target and GPU time across seven attempts](../README.md#after-the-batch). Compare checked, failed, stale and unresolved outputs. [Use a saved scheduler export](../policies/HPC.md#from-a-saved-scheduler-export). |
| Decide if my measurements can identify a signal | [Work through two instruments with a shared offset](../examples/check_span/README.md). Examine the two possible explanations, the independent reference and the effect of changing its calibration. |
| See which results survive an edit | [Check a pendulum fit](../README.md#check-a-measurement-after-an-edit). Compare the failed check after a 5% correction with the passing check after a smaller correction. |
| Record a check in my existing work | [Use one folder](../MANUAL.md#record-a-check-in-your-own-folder). Choose the command, identify its inputs and read its standing after an edit. |
| Set up a long project with an agent | [Set up a private project](../MANUAL.md#2-set-up-a-private-project). The manual covers the workspace links, daily operation and how to remove them. |

## Check the evidence

The claim register identifies what each claim rests on. A study protocol
explains the experiment. A saved run records what happened. Where a second
implementation exists, use it to reconstruct the result. [Claim register](CLAIMS.md)

| Research question | Evidence to inspect |
| --- | --- |
| Can a fit change while the new check still passes? | [Pendulum protocol](MEASUREMENT_AUDIT.md) · [36 cases](../evals/results/measurement_audit.json) · [Independent reconstruction](../evals/review_measurement_audit.py) |
| Can the next task reuse a pass from the wrong copy of the data? | [Handoff audit and wrong-citation control](HANDOFF_AUDIT.md#was-the-cited-run-the-right-one) |
| Can an unchanged pooled score conceal a failure in one instrument? | [Scores, predictions and independent count](MODEL_EVALUATION.md#how-to-check-the-conclusion) |
| Which compute pilot can distinguish competing explanations? | [Compare four rules on the same simulated batches](https://whatstillholds.com/studies/hpc-pilot-simulation/) · [Decision rules and replay command](../policies/HPC.md#check-the-decision-rules) |
| Which results survive many edits, rebuilds and changes of check? | [Read the simulated histories and their limits](https://whatstillholds.com/studies/standing-futures/) · [Replay the changes locally](STANDING_FUTURES.md) |
| When does checking a handoff save work? | [Exchange simulation, costs and assumptions](EXCHANGE_SIMULATION.md) |
| Can I check the history I reviewed before a handoff? | [Verify earlier journal entries and read later appends](../evals/JOURNAL_HISTORY.md#verify-a-journal-after-a-handoff) · [Interruption and scoring experiments](../evals/JOURNAL_HISTORY.md) |
| What survives a change of shift? | [Two-session transit workflow and executable record](TRANSIT_WORKFLOW.md) |

To challenge a finding, name the case and try the observation or alternative
citation that would reverse it. A new report can include a small public or
invented example. [How to contribute a correction](../CONTRIBUTING.md)

## Understand or change the system

[How TAOS decides what still holds](FOUNDATION.md) defines the four outcomes and gives examples of the evidence each requires. [Study designs and their measured results](METHOD.md) explains how the research claims were tested.

- Read the reasoning behind a result and the conditions that can invalidate it. [Method and prior work](METHOD.md#one-error-one-answer) · [Design history](LINEAGE.md)
- Trace an individual result through its saved inputs, check, implementation and tests. [Follow one result](ARCHITECTURE.md#follow-one-result)
- Change the implementation or its screens. [Build specification](SPEC.md) · [Interface rules](INTERFACE.md) · [Contribute code](../CONTRIBUTING.md#code)
- Reproduce the public research site or inspect its source and release checks. [Website build and verification](../site/README.md)
- Cite the software version or reuse its code. [Software citation](../CITATION.cff) · [License](../LICENSE) · [Attribution](../NOTICE)

## Work with AI agents

- Give a planner, builder and reviewer separate names or coordinate sessions that share one tool. [Agent roles](AGENT_ROLES.md)
- Choose what to share with an outside assistant or connect a local client. [Local and web assistants](AGENT_INTERFACES.md) · [Read a project through MCP](MCP.md)
- Establish what a local acceptance records before you share it with someone else. [Scope, identity and shared research records](../SECURITY.md#working-with-a-shared-research-record)

<details>
<summary>Find an operating policy by the decision you face</summary>

- **Choose the work.** Set the objective, place a task and decide how much verification it needs. [Objective](../policies/OBJECTIVE.md) · [Operating loop](../policies/OPERATING_LOOP.md) · [Task decomposition](../policies/DECOMPOSITION.md) · [Verification effort](../policies/CONTROL.md)
- **Coordinate a change.** Find the owner, check for existing work and pass the result to the next person. [Work claims](../policies/CLAIMS.md) · [Duplicate work](../policies/DUPLICATE_WORK.md) · [Handoffs](../policies/HANDOFFS.md)
- **Establish the result.** Decide what can count as evidence, what must run and what requires review. [Evidence](../policies/EVIDENCE.md) · [Check inputs and isolation](../policies/GATES.md) · [Review](../policies/REVIEW.md) · [Science](../policies/SCIENCE.md) · [Compute campaigns](../policies/HPC.md)
- **Work in a shared repository.** Check the boundary between a private record and a collaborator-facing change. [Repository split](../policies/REPO_SPLIT.md) · [Git practices](../policies/GIT.md) · [Hard stops](../policies/HARD_STOPS.md)
- **Keep a project usable.** Find the current instructions, review old corrections and choose what appears on the local screen. [Context](../policies/CONTEXT.md) · [Corrections and retirement](../policies/SELF_ITERATION.md) · [Local panel](../policies/PANEL.md)

</details>

## Research workspaces

Use the [hosted workspace](https://whatstillholds.com/) to prepare an agent handoff. Use the [publication guide](../research/publications/the-primes-remember/README.md) to reproduce the mathematical checks on your own machine.

## If you are an AI agent

When asked to inspect TAOS itself, start with the repository instructions and
use the temporary demo. For an explicit request to set up a private project,
follow the bootstrap interview. [Repository instructions](../AGENTS.md) · [Claude Code notes](../CLAUDE.md) · [Setup interview](../BOOTSTRAP.md) · [Machine-readable site guide](https://whatstillholds.com/llms.txt)

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

<sub>Every page of this repository closes with the page that follows it. The order is in [`docs/trail.json`](trail.json), and the [self-test suite](../tests/test_docs.py) fails when a page cites a file, a heading or a command that is not there. [Front page](../README.md)</sub>
<!-- /trail -->
