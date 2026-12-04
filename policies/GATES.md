# Gates

A gate is a command the human said must pass before work is called
reviewable. They are in `.taos/config.json` under `gates`, defaulted from the
stack at setup, edited by the human since.

## The contract

```bash
taos gate list                                 # what is configured
taos gate run --agent <you> --task <ID>        # run what needs running, record the result
taos gate show --task <ID>                     # per gate: holds, fails, stale or unknown, and why
taos why <ID>                                  # the same, with everything else the task rests on
```

`gate run` executes each command in the task's worktree (or the workspace,
if the worktree does not exist yet), captures the exit code and the last
lines of output, writes `.taos/gates/<ID>_<ts>.json`, and attaches it to the
task as evidence. A completed command can exit with an error because a required
input is missing. Read the saved output to learn whether the program could
evaluate the scientific condition.

**A result belongs to its recorded inputs.** Each result is stored with a
fingerprint of the files selected for the gate. A pass holds while those files are the
same bytes, however old it is, and stops holding the moment one changes,
however recent it is. A gate that already passed on exactly these files is
not run again, whichever task ran it; the record says it was reused, and
`--force` runs it anyway.

**A run that did not finish is not a failure.** A gate may run for
`--timeout` seconds, 1800 unless you say otherwise. When the runner stops a
gate at that limit, the record says so and the gate reads `unknown`, with the
cause. It does not read `fails`, because no test was failed, and it answers
for no other task. A pass or a failure already recorded on exactly these
files keeps its reading. A command that ends by itself with exit status 124
did finish, and that is a failure like any other. A record written before
the runner said which of the two happened reads `unknown` until the gate is
run again.

The same holds for an isolated gate the runner could not start, such as a
strict one on a machine that cannot close the network. The record gives the
reason, the gate reads `unknown`, and nothing is kept for another task. Exit
status 125 from the command itself is a failure.

**Closure is enforced in one place.** A task moves to `review` or `done` only
if every gate holds on the files as they are now. That is true for
`taos finish`, for `taos task transition` and for the panel, because all
three go through the same function.

## Saying what a gate reads

By default, gates share a snapshot of the files TAOS can see in the workspace.
An edit to one of those files retires a pass even when the check never read it.
For a fit that uses data Git ignores, list the data explicitly. This example
names two file groups and tells the fit which group it reads.

```json
"basis": {"domains": {"analysis": ["src/*", "data/*"], "figures": ["figs/*"]}, "ignore": ["*.log"]},
"gates": [{"name": "fit", "command": "python3 check.py", "depends_on": ["analysis"]}]
```

Then an edit under `figs/` leaves `fit` alone, an edit under `src/` makes it
stale, and an edit to a file no domain claims makes it `unknown`, because
nobody said whether that file matters. Two limits to keep in mind:

- In the open, the declaration is trusted. A gate that reads a folder it did
  not name can reuse its earlier pass after that folder changes. Declare
  every input that gives the result its meaning.
- A domain is what its patterns match on disk, tracked by git or not.
  Measured data that git ignores counts once a domain names it. With no
  domains declared, the workspace is what git lists, and an ignored file is
  not seen.
- TAOS sees files in the workspace. A gate that depends on the network, the
  clock or the environment should set `"max_age_hours"`, after which its pass
  is stale whatever the files say.

## Isolating a gate

```json
"gates": [{"name": "fit", "command": "python3 check.py", "depends_on": ["analysis"], "isolated": true}]
```

An isolated gate runs in a temporary folder containing the files in its
declared domains and any workspace file no domain claims. Files belonging
only to other domains are left out of that folder. A failure ends with a
line saying what the command could read.

Suppose a fit uses a calibration file when present and otherwise assumes a
zero correction. If the calibration belongs to an omitted domain, the fit
can pass in isolation using zero. Declare the calibration domain so the
check sees the intended value and a later correction makes its pass stale.

Files are one way to read something undeclared. Three more are closed where
they can be, and each result records which were (`closed` in the record, and
the words `taos why` prints):

- **The environment, everywhere.** The gate sees where programs are, the
  locale and an empty home folder. A variable it needs is written into its
  command (`SEED=7 python3 check.py`), where it is part of what the gate is.
- **The network and the rest of the workspace, on macOS.** A connection, or a
  workspace file reached by its absolute path, is refused. Whether the
  machine can do this is found by trying, once, and never assumed. On other
  systems these two stay open, and the record says so.
- `"isolated": "strict"` does not run on a machine that cannot close them.

Four more things to know:

- What the gate writes is discarded. A gate is a question, not a step that
  produces files.
- Each input is copied into the working folder and checked against its
  recorded fingerprint before the command starts. A command can alter its
  working copy. The original input keeps its contents.
- A gate that needs `.git`, the network, a variable from your shell, or
  more than 2,000 files in one domain cannot run this way.
- A file outside the workspace, reached by its absolute path, can still be
  read. Keep inputs in the workspace, where a domain can name them.

## Rules

- Run the gates as configured. Do not substitute a narrower command because
  it is faster.
- Never edit a gate command to make it pass. Editing a gate makes its earlier
  results stale. If a gate is wrong, propose the change
  (`taos propose --kind policy`) and say why.
- A failing gate is a blocker. Fix it, or finish as `blocked` naming it.
- `--skip-gates` on `finish`, and `--waive "<reason>"` on `task transition`,
  exist for the case where gates genuinely do not apply (a docs-only
  change). The reason is recorded, and `taos why` shows the task as closed
  without a holding check until the gates pass. Using it to dodge a red gate
  is a correction waiting to happen.
- A passing gate is not acceptance. When the human has looked at the result,
  `taos task accept <ID> --by human` records that they accepted that version. An edit
  afterwards does not inherit it.

## Adding gates

Anything the human would run before trusting a change belongs here: tests,
lint, format check, type check, a smoke script. Keep the total under a few
minutes; a gate nobody waits for is a gate nobody runs.
