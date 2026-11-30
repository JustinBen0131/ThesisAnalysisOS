# Architecture

[Documentation](README.md#understand-or-change-the-system) · [Method and assumptions](METHOD.md#one-error-one-answer) · [Build specification](SPEC.md)

## Reading this repository cold

TAOS saves a result with the check that produced it and the inputs that check declared. On a later reading it compares those inputs with the record. A passing check on the same inputs `holds`. An executed check can return `fails`. A changed input makes an earlier check `stale`. Missing evidence can leave the answer `unknown`.

## Follow one result

An operator approved a fictional Monday report at 16 on-time departures out of 20. A later correction changes one trip. The saved recording lets you ask four different questions about the same edit.

| Question | What you can establish |
|---|---|
| What evidence exists? | The timetable and dispatch rows identify each trip. The independent counter gives 17/20 after the correction. [Counter](../examples/transit/count.py) |
| Does the old check still hold? | The recorded check names its inputs. Changing one makes its earlier pass stale. Checking the old 16/20 report against the corrected data fails. The rebuilt 17/20 report passes. [Recording](../examples/transit/workflow.json) |
| What counted as finished? | The handoff was judged under the instructions in force for that task. A newly applicable instruction can make an earlier closure stale even with identical files. [Closure and instruction tests](../tests/test_standing.py) |
| Which version did a person accept? | The scripted operator accepted the 16/20 version. The corrected report needs a new review. The receipt records the supplied reviewer label and version. [Acceptance implementation](../taos_core/tasks.py) |

Reproduce the recorded commands from the repository root with `python3 evals/transit_workflow.py --verify`. The replay uses temporary files and Python’s standard library. A missing input declaration can still make a stale result look reusable. [Worked example](TRANSIT_WORKFLOW.md) · [Measured missing-input case](CLAIMS.md)

On a cluster, a successful job can still have run the old recipe. The HPC example asks which affordable pilot could distinguish a real zero from a range that was never counted. Its receipt carries the predictions and observations for someone else to verify. [Try the decision](https://whatstillholds.com/hpc/#hpc-case) · [Case file](../examples/hpc/pilot/range-change.json) · [Decision code](../taos_core/hpc_pilot.py)

## Find the implementation

| To understand | Read | Its tests |
|---|---|---|
| Comparing a record with current inputs | [Basis](../taos_core/basis.py) | [Standing](../tests/test_standing.py) |
| Running and reusing checks | [Gates](../taos_core/gates.py) | [Counterexamples](../tests/test_counterexamples.py) |
| Task closure and acceptance | [TaskStore.transition and TaskStore.accept](../taos_core/tasks.py) | [Closure](../tests/test_closure.py), [version-specific acceptance](../tests/test_standing.py) |
| Instructions by date and scope | [Rules](../taos_core/rules.py) | [Counterexamples](../tests/test_counterexamples.py) |
| What an agent receives at the start | [Lifecycle](../taos_core/lifecycle.py) | [Standing](../tests/test_standing.py) |
| The `taos why` explanation | [Standing](../taos_core/standing.py) | [Standing tests](../tests/test_standing.py) |
| Published claims and historical failures | [Claims](CLAIMS.md), [counterexamples](../tests/test_counterexamples.py) | [Claims audit](../evals/claims.py), [revision replay](../evals/at_revision.py) |

**Verify, cheapest first.**

The historical replay requires a Git checkout containing the revisions named by the study. The local CLI and saved-evidence checks also work in the source ZIP.

```sh
./taos demo                      # the idea working on a small measurement, in a throwaway folder
./taos selftest                  # the whole suite, about a minute
python3 evals/claims.py          # every claim in docs/CLAIMS.md against the code as it is
python3 evals/at_revision.py     # today's counterexamples against the two earlier releases
python3 evals/reuse_frontier.py  # the reuse experiment, about two minutes
python3 evals/mutations.py       # removes each protection in turn, about three minutes
```

**For a program.** `taos why [TASK] --json` and `taos gate show --task ID
--json` return the verdicts as data, `taos why --check` exits 1 when
something does not hold, and `python3 evals/claims.py --json --strict` does the same
for the repository's own claims.

**Changing it.**

- Run `python3 evals/refresh_results.py --check` to see which measurements depend on your edits. Use `--write` to regenerate those records, review the changes, then run `python3 evals/claims.py --strict`. [Contributor instructions](../CONTRIBUTING.md)
- A new protection gets a case in `tests/test_counterexamples.py` and an
  entry in `evals/mutations.py`, so that removing it is noticed.
- A new claim gets a row in `docs/CLAIMS.md`, or is not made.
- `docs/SPEC.md` is binding. Section 11c covers the basis.
- The root `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/` and `hooks/` are
  part of the product: the contract and the guard a constructed OS gives its
  agents. They are live in this checkout too, so the guard will refuse an
  agent's edit to the hooks or the settings themselves.

## The moving parts

```text
 human ──── taos panel on ───► http://127.0.0.1:4331  (projection)
   │                                   ▲
   │  taos brief / status / doctor     │ reads
   ▼                                   │
 ┌──────────────── .taos/ ─────────────┴────────────────┐
 │ tasks.json   allocator.json   claims.json            │  canonical
 │ events.jsonl (append-only)    decisions.json         │  written only by `taos`
 │ handoffs/    gates/    proposals/    telemetry/      │
 └──────────────────────────────────────────────────────┘
   ▲                          ▲
   │ taos start/finish/…      │ taos start/finish/…
 ┌─┴────────┐             ┌───┴──────┐
 │  codex   │             │  claude  │   peers; same contract (AGENTS.md)
 └─┬────────┘             └───┬──────┘
   │ PreToolUse ─► hooks/guard.py ◄─ PreToolUse │   one guard for both
   │ SessionStart ─► status --compact           │
   │ Stop ─► episode label                      │
   ▼                                            ▼
 workspace (worktree per task, or a reserved lane per agent)
```

## Flow of one task

Run the commands from a configured TAOS home with an existing task `AZ-7`.

1. The human asks Codex to work on AZ-7.
2. Codex starts the task.

   ```sh
   ./taos start --agent codex --task AZ-7 --session "AZ-7 | prepare result"
   ```

   The store maps the session and claims the task and any configured
   branch or worktree. It marks the task active and hot, refreshes the
   projections and prints the capsule with the workspace commands.
3. Codex works in the worktree. Evidence and comments land on the task.
4. Codex runs the checks. TAOS saves the check record in `.taos/gates/`
   and adds it to the task's evidence.

   ```sh
   ./taos gate run --agent codex --task AZ-7
   ```

5. Codex generates the handoff and fills in `h.md` before finishing.

   ```sh
   ./taos handoff template AZ-7 --from codex --to claude --session "AZ-7 | prepare result" > h.md
   ```

   After the checks pass, this validates and saves the handoff, moves the
   task to review and releases the claims.

   ```sh
   ./taos finish --agent codex --task AZ-7 --state review --session "AZ-7 | prepare result" \
     --reason "Checks passed. Ready for review." --handoff-file h.md --to claude
   ```

6. Claude starts the same task and sees the handoff in the capsule.

   ```sh
   ./taos start --agent claude --task AZ-7 --session "AZ-7 | review result"
   ```

7. The human sees the task move in the panel and answers any queued decision.

## Modules

| Module | Owns |
|---|---|
| `paths` | where everything lives; discovery from env, cwd, or `.taos-link.json` |
| `store` | atomic writes, jsonl, one lock, hashing, time |
| `config` | the constructed config, defaults, the dials |
| `events` | the append-only log |
| `tasks` | the task store and every task mutation |
| `claims` | scope-local leases |
| `lifecycle` | `start`, `finish`, `capsule`, lanes |
| `basis` | the one comparison: a recorded result against what it stood on (`holds`, `fails`, `stale`, `unknown`) |
| `gates` | run the must-pass commands; file each result under the check and the bytes it read |
| `standing` | `taos why`: every record a task rests on, read back against the present |
| `rules`, `lessons`, `changes`, `replay`, `bank`, `anchors` | the science layer (`docs/METHOD.md`) |
| `demo` | `taos demo`, and the scratch home the evaluations use |
| `page` | how a run is written for a person: the opener, plain in a pipe, shaded on a terminal |
| `handoff` | template, validate, write, wrapper |
| `decisions`, `proposals` | the human queues |
| `telemetry` | sanitized labels |
| `projections`, `brief` | derived views, the daily brief, retro |
| `kernels`, `atoms`, `burn`, `doctor` | the self-iteration and health layer |
| `panel` | the loopback server and the single-file UI |
| `bootstrap` | ten answers → a constructed OS; workspace linking |
| `cli` | aggregation only |

Feature modules register their commands. The CLI assembles their parsers and
groups the commands in its help output.

## Invariants the tests hold

- Ids are monotonic across concurrent creators.
- `done` needs evidence; `blocked` needs a blocker.
- Overlapping live claims by different agents conflict; same-agent re-acquire
  refreshes; takeover needs stale plus reason.
- A handoff without the header or a section is refused.
- Moving a task to `review` or `done` requires checks that hold on the
  current inputs or a recorded waiver. The task’s standing shows the waiver.
- `unknown` is never reported as `holds`, as `fails` or as zero.
- A declared domain is read from the disk, so an input git ignores is part of
  what a check stood on.
- An isolated check runs in a temporary folder with verified copies of its
  declared inputs and a fixed environment. Its record lists the restrictions
  tested on the host. An absolute path outside the workspace may still be
  readable. [Isolation limits](CLAIMS.md#not-claimed)
- The guard denies secret reads, force pushes, store edits, cage edits, and
  writes into the other agent's lane; asks on push; allows `ls`; never crashes.
- Panel writes without the token are 403; path traversal on handoffs is 404.
- Construct is idempotent and never truncates a workspace's existing docs.
- A burn restores byte for byte before it deletes.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [The engine](../taos_core/README.md)

<sub>Page 3 of 9 in [Understand or change the system](README.md#understand-or-change-the-system) · [Documentation map](README.md) · [Front page](../README.md)</sub>
<!-- /trail -->
