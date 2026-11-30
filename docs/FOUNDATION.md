# Foundation: what it means for a result to still hold

<sub>[All documents](README.md) &nbsp;·&nbsp; [The method, with the measurements](METHOD.md)</sub>

A result is established under conditions. Later, something changes. This project answers one question: which
recorded results still hold, which do not, which cannot be told, and what is the least work that would tell.
This page gives the one definition behind every command, the consequences that follow from it, where each one is
tested, where it fails, and what it owes to earlier work. Nothing here asks to be believed. Each claim names the
file that checks it.

## 1. Five objects

- **State.** Everything a result could depend on: the bytes of files, the definition of a check, the instructions
  in force, the date, and facts no file records, such as which recipe a remote worker really ran.
- **Condition.** A statement about the state that is true or false in any one state. "These files have this
  fingerprint." "The answer to this question is the first explanation." "Today is not after this date."
- **Record.** A claim, an outcome (passed or did not), the conditions under which the outcome was reached, and who
  or what reached it. A check result, a built file, a finding from a test and a person's acceptance are records.
- **Evidence.** Observations of the present state. Each one rules states out.
- **Standing.** What the present evidence says about one named record.

## 2. The definition

What a record said and whether it still applies are kept apart. Let W be the set of states that agree with all the
evidence. When W is empty the evidence contradicts itself, and every record is undetermined. Otherwise a record
applies when its conditions are true in every state in W, and has lapsed when they are false in every state in W.
In every other case it is undetermined.

| Word | Meaning |
|---|---|
| holds | It applies and it passed. |
| fails | It applies and it did not pass. |
| stale | It has lapsed, whatever it said. |
| unknown | Undetermined, or never recorded. |

Unknown is a value. It is never rounded to holds, to stale, to fails or to zero. An old failure is judged the same
way as an old pass: it says nothing about now unless it still applies.

## 3. Three ways to learn about the state

- **Compare.** State that can be addressed is fingerprinted. The fingerprint is the same or it is not.
- **Test.** State that cannot be addressed is described by a question with a finite list of explanations, each
  saying what every available observation would return. An observation rules out the explanations it does not fit.
- **Ask.** A named person accepts one version for one scope. That is a record with conditions of its own, so it
  goes stale when the version or the instructions change.

These are the three the project implements. It does not claim there are no others.

### Can the measurements answer the question?

Two current instruments each read 1. Both measure a signal plus a shared offset,
so the evidence allows both a signal of 1 with zero offset and a signal of 0 with
unit offset. An independent measurement of the offset distinguishes the two.
Under a declared exact linear model, the worked example returns either a
combination of readings that establishes the target, two compatible states
with different targets, or a combination showing that the readings contradict
each other. Withdrawing one calibration can invalidate a particular proof
while other current observations still establish the answer.

For a fixed nonzero linear target, the question of which available readings
suffice is a monotone span program over the rationals. Each available check
contributes its response row. The checks suffice when their rows span the
target. The example uses this established criterion with the measured values,
tests their consistency, and tracks the calibration files that justify each row.
[Karchmer and Wigderson, *On Span Programs* (1993)](https://www.math.ias.edu/~avi/PUBLICATIONS/MYPAPERS/KW93/proc.pdf)

[Run the calibration change and inspect the assumptions](../examples/check_span/README.md)

## 4. Consequences, each with its check

**C1. Carry-over.** If a record applies, the procedure returns the same outcome in every state that meets its
conditions, the procedure is deterministic and the observations are reliable, then running it now would return the
recorded outcome. This is what licenses reuse without a rerun. The first assumption is real. "x is above 0" held at
2 and still holds at 1, and a check for evenness reverses. A condition must be at least as fine as what the
procedure depends on. Fingerprints of everything a check read meet that. A check marked isolated runs with only its
declared files present, in the mode selected and within what the platform can restrict. A check run in the open can
read a path it did not declare. Checked in `tests/test_standing.py` and `tests/test_input_snapshots.py`.

**C2. Safe part by part.** Judging each condition alone and taking the worst never says holds or stale wrongly. It
can say unknown where the truth is stale, when two conditions cannot both be true. Within one question the project
does not judge part by part: a result that holds under a set of explanations holds when every explanation still
standing is in that set, is stale when none is, and is unknown otherwise. Checked in `tests/test_hpc_pilot.py`.

**C3. A rerun cannot tell apart what it was never going to.** If every explanation still standing predicts the
same return for an observation, then a return they predicted rules none of them out. A return none predicted shows
the list was incomplete or a reading was wrong. It never chooses among them. Exit codes do not enter the argument.

**C4. What a test must contain to settle.** If, for every two explanations still standing, a test contains an
observation that no single return can fit under both, then whatever returns, at most one explanation is left. Each
explanation here predicts each observation separately. Under that model the condition is also necessary. An
explanation that predicts a relation between two observations cannot be written in a case, and a test could then
settle with less.

**C5. The least-cost test.** What is minimised is the cost of one fixed batch of observations that meets C4 and
section 5, with the costs the case states. It is the classical test cover problem, solved exactly for at most 16
priced observations by checking every combination. The plan prints the requirements, the chosen observations and a
lower bound a person can check by hand. When the bound equals the cost, nothing cheaper settles. A plan that
adapts after each return can cost less on some paths, and the project does not claim the minimum over those.

The test is chosen to tell the explanations apart. It is not chosen by whether an earlier result depends on the
answer. When every earlier result reads the same under each explanation still standing, the plan says so, and a
test then decides the next step only. A control and a witness belong to every test, even when the case already
holds a reading of them, because they guard the run they are part of.

**C6. What a reading may change.** There are three cases.

- A test that is inadmissible, leaves a changed region uncovered or has not fully returned changes no earlier
  result, whatever has come back so far. The ledger from before the test stands, and the receipt names the
  explanations it was judged over. The control and the witness that make a return trustworthy are part of the same
  test, so a test speaks once, when it is whole. A reading listed in the case is different. It is part of the
  case, and the plan is made after it. `test_a_test_that_cannot_settle_adds_nothing_and_takes_nothing_away`,
  `test_a_receipt_names_the_explanations_its_earlier_results_were_judged_over`,
  `test_the_same_number_counts_as_an_earlier_reading_and_not_as_half_a_test`
- A valid, complete test that leaves more than one explanation still rules out the ones it contradicts. An earlier
  result moves only as far as every explanation left agrees about it.
  `test_a_result_no_standing_explanation_keeps_is_stale_while_the_question_is_open`
- A return that no listed explanation fits, such as a control that moved or a mixed return, withdraws every word.
  Results that held read unknown until the list of explanations is repaired.
  `test_a_moved_control_or_a_partial_effect_is_a_no_call`, `test_when_nothing_fits_nothing_is_said`

In all three cases, two readings of one observation both count. An explanation must fit both the earlier reading
and the new return. If none fits, the receipt reports `no call`. `test_two_readings_of_one_observation_both_count`

These tests are in `tests/test_hpc_pilot.py`. `tests/test_hpc_pilot_browser.py` requires the page and the command
to write the same receipt bytes.

**C7. A reversal is joint and complete.** For each other explanation, a finding lists every observation whose
returned value that explanation does not predict. All of them have to change, and nothing else does: a test that
settles separates that explanation from every remaining one on some observation, whatever value it takes there.
Comparing the predictions alone is not enough. The earlier value and more than zero can both be met, so an
observation that returned some other positive number would be left out. One changed observation alone is a mixed
return and is read on its own. Checked on a reduced case and on seeded cases by `WhatWouldReverseIt` in
`tests/test_hpc_pilot.py`.

**C8. Acceptance binds what it rested on.** A person's acceptance of a task records each finding the task used.
It reads stale when a case or receipt changes, when a use is cited later, or when a use is no longer cited.
Changing the recorded goal, completion condition or verification method also
makes the earlier closure and acceptance stale. Returning to the same wording
restores that part of their basis. A legacy decision with no record of its
terms leaves that part unknown. Checked in `tests/test_standing_findings.py`
and `tests/test_standing.py`.

## 5. What makes a test valid

Checked before any reading. A failed item means no definite call.

- A control: a quantity every explanation expects unchanged, with its earlier value. If it moves, something outside
  the listed explanations changed.
- A positive witness for each changed region: an input known from an independent record to contain what the change
  adds. The command checks that a source is cited. It cannot check that the source is independent. That stays with
  the person who cites it.
- The same recipe, settings and check as the work in question. A reading from another basis is set aside.
- A definite prediction from every explanation still standing, for every observation in the test.
- Predictions fixed before the reading. The command prints a fingerprint of them. The fingerprint shows they were
  not altered afterwards to anyone who recorded it first. It carries no clock and no signature of its own.

## 6. Five questions that are never merged

| Question | What answers it | It does not show |
|---|---|---|
| Did it run? | an exit code | that anything was tested |
| Did the check pass? | a check result bound to fingerprints | that the check measures the claim |
| Does the evidence support it? | every explanation still standing keeps the result | that the list was complete |
| Could the test have told? | the items of section 5, each recorded | that the explanations were the right ones |
| Did a person accept it? | a named person, a version, a scope | that it is true |

These are separate questions, not steps of earned trust. A yes to one never stands in for another, in either
direction. `./taos demo method` walks one question through all five.

## 7. Compute as evidence

Scheduler accounting says what was spent and how each job ended. It cannot say what that spending stands behind
today. A job can end cleanly and its output can fail its check. A result can pass and then go stale when its input
is revised. `./taos hpc review` joins the two. Every output takes one of the four words, the target is every listed
output holding, and every recorded second is placed once under the word of what it was for.

- An attempt that timed out, ran out of memory, was preempted, was cancelled or failed ended without a usable
  output. One still running, queued or held is not yet known.
- Of the attempts that finished, one stands behind the result a return describes. With several candidates and no
  name, their time is unknown.
- A time that was not recorded is reported as not recorded. It is never added as zero.
- Core and GPU seconds are resource time, what was held for an attempt, not how much of it was used.

`./taos hpc account` writes the time record from a saved Slurm, HTCondor, Kubernetes or AWS Batch export and
contacts nothing. Each scheduler keeps its own meaning. Checked in `tests/test_hpc_record.py` and
`tests/test_hpc_account.py`. The example is fictional.

## 8. Where it fails

1. A check reads a file it did not declare. Holds is reported and the truth changed.
2. A check is not deterministic. Holds is reported and a rerun differs.
3. The true explanation was not listed. The test settles on a wrong one unless the control moves.
4. A witness is not independent of the thing tested. A zero is trusted that should not be.
5. A control that could not have moved guards nothing.
6. A reading taken on another build, if counted, gives wrong definite calls. The seeded simulation found this in
   the project's own first engine, and the rule in section 5 came from it.
7. Conditions that exclude each other, judged part by part, read unknown where stale is true.
8. A fingerprint of predictions with no independent clock cannot show the predictions came first.
9. An output check that does not measure the science passes, and its compute time is placed under holds.

## 9. What stays with people

Whether the question is the right one. Whether the list of explanations is complete. Whether a check measures the
property claimed. Whether a cited source is independent. Whether the person accepting is the right person. The
project records these judgments, binds them to what they were about, and reports when that has changed. It does
not make them.

## 10. The ten parts of a method, and where each lives

| Part | Where it lives | What checks it |
|---|---|---|
| Question | the case's question and changed regions | a case is refused unless it names them |
| Hypothesis | the explanations, each with a prediction for every observation | refused unless every prediction is stated |
| Experimental contract | the plan: test, requirements, cost, fingerprint of the predictions | section 5, before any reading |
| Execution | the run, outside the project; the scheduler's saved record | `hpc account`, `hpc review` |
| Evidence | the readings, and those set aside with the reason | whole numbers only; unknown stays absent |
| Verification | replay of a receipt, in a second implementation | reproduced, changed, altered or unreadable |
| Challenge | the return that would have reversed the finding; where no witness reaches | printed with every finding |
| Acceptance | a named person, a version, a scope | stale when what it rested on changes |
| Invalidation | the standing of every earlier result | section 2 |
| Continuity | the records themselves; one command reads them back | a newcomer's reading equals the recorded one |

## 11. Lineage

Every mechanism here is established. [The method](METHOD.md#where-the-idea-comes-from) names the sources for
records that carry their basis, for rebuilding only what a change reached, for two kinds of time, for provenance and
for isolated checks. This list adds the sources for the definition, for tests and for acceptance. Sources marked
"not opened" or "secondary account only" were cited from published abstracts or from other authors' accounts.

- Deciding from dependency hashes that a result is up to date, without rebuilding: the verifying traces of
  Mokhov, Mitchell and Peyton Jones, *Build Systems a la Carte* (ICFP 2018). Reusing a verifier's verdict while
  checksums match: Leino and Wustholz, *Fine-Grained Caching of Verification Results* (CAV 2015). Flagging stale
  notebook cells from lineage: Macke and others (PVLDB 2021).
- True in every completion, false in every completion, otherwise a gap: supervaluation, van Fraassen (1966,
  secondary account only), and certain answers over incomplete databases, Imielinski and Lipski (1984, secondary
  account only). Conclusions that carry the assumptions they rest on: de Kleer's assumption-based truth
  maintenance (1986).
- Choosing an observation whose predicted outcomes differ across candidates: de Kleer and Williams, *Diagnosing
  Multiple Faults* (1987). Experiments that exclude alternatives: Platt, *Strong Inference* (1964, not opened).
- The fewest tests that separate every pair: the test cover problem, Moret and Shapiro (1985, secondary account
  only), with exact methods and lower bounds in De Bontridder and others (2002). An answer that comes with a
  witness a simple checker validates: McConnell, Mehlhorn, Naher and Schweitzer, *Certifying algorithms* (2011,
  secondary account only).
- Fixing predictions before the data by a hash: Mazor, Mazor and Mukamel (2019).
- A human approval dismissed when the content changes: stale review dismissal on protected branches, and the
  signature-to-record linking of 21 CFR 11.70.
- Mukhopadhyay and Nalla bind assurance records to content digests and test when a pipeline can reuse them.
  [Reusing Assurance Evidence in AI Pipelines (2026)](https://arxiv.org/abs/2610.27672)
- Yin and others connect scientific claims to the artifacts and evidence behind them.
  [Artifact-centered Claim-aware Observability for Autonomous Scientific Agents (2026)](https://arxiv.org/abs/2608.18312)
- SciTeX Clew records the status of a verification chain and the state of the evidence for a claim separately.
  [SciTeX Clew's verification contract](https://scitex-clew.readthedocs.io/en/latest/verify-claim-contract.html#two-status-vocabularies)

What this project adds is a combination: one small record format with no dependencies that binds passed checks,
tests with fixed predictions, compute time and a named person's acceptance to what they rested on, and reports the
standing of each in the same four words. Whether that combination changes how research with AI agents is done is
an empirical question. This page does not answer it.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [The method: running agents the way you run an experiment](METHOD.md)

<sub>Page 1 of 9 in [Understand or change the system](README.md#understand-or-change-the-system) · [Documentation map](README.md) · [Front page](../README.md)</sub>
<!-- /trail -->
