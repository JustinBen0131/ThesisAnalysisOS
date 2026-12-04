# Claims

<sub><b>Check the evidence · 1 of 6</b> &nbsp;·&nbsp; [← Interface rules](INTERFACE.md) &nbsp;·&nbsp; [All documents](README.md) &nbsp;·&nbsp; [Measurement audit →](MEASUREMENT_AUDIT.md)</sub>

This register connects specific software claims to executable tests and recorded experiments.

**Tested** means every named test method passed on this checkout. The evaluator runs shared methods once and reports the result against each row that cites them. Read the assertions to judge how much of the claim they establish. A missing method or failed assertion produces `fails`. A skipped method produces `unknown`. The test count reports collection separately.

**Measured** means the quoted result agrees with its saved evidence and the recorded source files still match. The pendulum and instrument readers also reconstruct the published quantities from raw observations. A changed source produces `stale`, a missing compatible record produces `unknown`, and a disagreement with the record produces `fails`. The seeded pilot simulation describes generated cases. Its run can be replayed with the command in its row.

Run `python3 evals/claims.py --json --strict` for each row and its reason. Strict mode succeeds when every checked row holds. The evaluator also checks selected headline phrases in the README. The final sections identify observations reported from the private project and the limits of the public evidence.

To inspect an experiment, open its protocol and saved observations.

| Question | Protocol | Observations |
|---|---|---|
| Which edits invalidate a pendulum fit? | [Pendulum measurement](MEASUREMENT_AUDIT.md) | [Per-edit fit, uncertainty and fresh exit](../evals/results/measurement_audit.json) |
| Which fit can a second task reuse? | [Three-task handoff](HANDOFF_AUDIT.md) | [Requests, executions and prior receipts](../evals/results/handoff_audit.json) |
| Can a pooled score conceal a failing instrument? | [Instrument evaluation](MODEL_EVALUATION.md) | [Predictions and confusion counts](../evals/results/model_evaluation.json) |
| How often did a simulated pilot settle the question? | [Pilot study design](../evals/hpc_pilot_simulation.py) | [Hidden outcomes and denominators](../evals/results/hpc_pilot_simulation.json) |
| Can a project still justify an earlier result after many changes? | [History design, earlier findings and limits](STANDING_FUTURES.md) | [Earlier kernel](../evals/results/standing_futures_ac336d4.json) · [Current kernel](../evals/results/standing_futures.json) |

(Leases on work are also called claims here. Those are in
`policies/CLAIMS.md`.)

## What a record stood on

| Claim | Code | Check | Status |
|---|---|---|---|
| A recorded result is answered with its state and reason. A current failure is reported as fails. A never-run check or a change outside the declared domains is unknown | `taos_core/basis.py` | `tests/test_standing.py::TestSharedResult::test_force_reruns_and_a_failure_on_these_bytes_is_shared_too`, `tests/test_standing.py::TestWhy::test_an_open_task_claims_nothing`, `tests/test_standing.py::TestDomains::test_a_change_nobody_declared_is_unknown_and_never_rounded_to_fine` | tested |
| A passed check is reusable on matching recorded inputs. An edit to a recorded input invalidates that earlier pass | `gates.standing` | `tests/test_counterexamples.py::TestAPassIsForWhatItTested::test_a_pass_does_not_cover_a_file_edited_afterwards` | tested |
| The answer names the file that changed | `basis.compare` | `tests/test_standing.py::TestWhy::test_closed_work_stands_until_a_file_changes_and_the_reason_names_the_file` | tested |
| No route moves a task to review or done unless every check holds, or a waiver with a reason is recorded and shown | `TaskStore.transition` | `tests/test_counterexamples.py::TestAPassIsForWhatItTested::test_done_cannot_be_reached_by_a_route_that_skips_the_check`, `tests/test_standing.py::TestWhy::test_a_waived_closure_is_unverified_until_the_check_runs` | tested |
| A result is shared when two tasks ask the same check on identical inputs. The execution counter records one run | `gates._key`, `.taos/gate_results.json` | `tests/test_standing.py::TestSharedResult::test_two_tasks_share_one_verified_result_while_the_files_are_the_same` | tested |
| A change to a file no domain claims is `unknown`; a check naming an undeclared domain is `unknown` | `basis.compare`, `gates.standing` | `tests/test_standing.py::TestDomains::test_a_change_nobody_declared_is_unknown_and_never_rounded_to_fine`, `tests/test_standing.py::TestDomains::test_a_check_that_names_an_undeclared_domain_is_refused_not_trusted_forever` | tested |
| A declared domain holds what its patterns match on disk, so an input git ignores is part of what a check stood on | `basis.on_disk`, `basis.snapshot` | `tests/test_counterexamples.py::TestTheBasisIsWhatWasRead::test_an_input_git_ignores_is_still_part_of_what_a_check_stood_on` | tested |
| A check marked isolated receives verified copies of its selected inputs in a temporary folder. Changes through those copies stay in that folder | `gates._isolated` | `tests/test_counterexamples.py::TestTheBasisIsWhatWasRead::test_a_check_cannot_pass_on_a_file_it_did_not_declare`, `tests/test_standing.py::TestDomains::test_an_isolated_check_sees_only_what_it_declared_and_leaves_nothing_behind` | tested |
| An acceptance records one version of the work. Editing a recorded file makes that acceptance stale even after the check passes again | `TaskStore.accept` | `tests/test_standing.py::TestWhy::test_acceptance_is_of_one_version_and_does_not_carry_over` | tested |
| Changing the goal, completion condition or verification method makes the earlier closure and approval stale. An unchanged file check can still hold | `TaskStore.transition`, `TaskStore.accept`, `standing._review_terms` | `tests/test_standing.py::TestWhy::test_each_reviewed_term_changes_the_decision_without_retiring_an_unchanged_check`, `tests/test_standing.py::TestWhy::test_legacy_decisions_expose_unbound_terms_until_a_fresh_review` | tested |
| A work product is current while its declared inputs are the same bytes; with none declared it is `unknown` | `add_evidence`, `standing._artifacts` | `tests/test_standing.py::TestWhy::test_a_work_product_is_current_while_its_declared_inputs_are_the_same_bytes` | tested |
| A new or lapsed instruction makes work closed under the old ones `stale` | `rules.binding`, `rules.changes_since` | `tests/test_standing.py::TestWhy::test_a_new_instruction_makes_the_closure_stale_and_is_quoted` | tested |

## Instructions, lessons and the other records

| Claim | Code | Check | Status |
|---|---|---|---|
| The instruction that governed a scope on a past day is still answerable after it was replaced | `rules.governing` | `tests/test_counterexamples.py::TestInstructionsKeepTheirTime::test_a_later_replacement_does_not_erase_the_earlier_answer` | tested |
| A replacement governs from its own date, inside its own scope, until it lapses | `rules.displaced_by` | `tests/test_counterexamples.py::TestInstructionsKeepTheirTime::test_a_replacement_dated_in_the_future_does_not_govern_yet`, `tests/test_counterexamples.py::TestInstructionsKeepTheirTime::test_a_narrow_exception_leaves_the_general_rule_in_force_elsewhere`, `tests/test_counterexamples.py::TestInstructionsKeepTheirTime::test_a_temporary_replacement_gives_the_rule_back_when_it_lapses` | tested |
| What governs a task and what was learned reach the agent at start, in the original words | `lifecycle.start`, `capsule_text` | `tests/test_standing.py::TestDelivery::test_start_shows_what_stands_what_was_told_and_what_was_learned` | tested |
| A reminder shown is an exposure; only a judged outcome is a repeat | `lessons.at`, `lessons.outcome`, `lessons.repeats` | `tests/test_counterexamples.py::TestShownIsNotViolated::test_a_reminder_shown_for_correct_work_is_not_a_repeated_mistake` | tested |
| A setup is credited only when it was observed to run | `control.rebuild` | `tests/test_counterexamples.py::TestRecommendedIsNotExecuted::test_an_unobserved_profile_earns_no_credit` | tested |
| A lapsed lease cannot be renewed by its previous owner | `ClaimStore.heartbeat`, `acquire` | `tests/test_counterexamples.py::TestALeaseEnds::test_a_lapsed_owner_cannot_come_back_after_reassignment`, `tests/test_counterexamples.py::TestALeaseEnds::test_a_lapsed_lease_is_over_even_when_nobody_else_took_the_work` | tested |
| A refused start takes nothing | `lifecycle.start` | `tests/test_counterexamples.py::TestALeaseEnds::test_a_refused_start_takes_nothing` | tested |
| A label is read strictly and a missing one is counted apart | `replay.label` | `tests/test_counterexamples.py::TestMissingIsNotFalse::test_the_text_false_is_not_read_as_true`, `tests/test_counterexamples.py::TestMissingIsNotFalse::test_an_unlabelled_case_is_not_counted_as_harmless` | tested |
| A decision-bank run retains the submitted answers, their fingerprint and each group’s score for review | `bank.score` | `tests/test_science.py::TestBank::test_scoring_needs_sealed_lines_and_qualified_reader` | tested |
| A change is not confirmed by a number with no source, and a prediction is written once | `changes.score`, `anchors.predict` | `tests/test_counterexamples.py::TestMissingIsNotFalse::test_a_change_is_not_confirmed_by_a_number_from_nowhere`, `tests/test_counterexamples.py::TestMissingIsNotFalse::test_a_prediction_cannot_be_rewritten_once_made` | tested |

## Research workspaces

| Claim | Code | Check | Status |
|---|---|---|---|

## The repository's own numbers

| Claim | Code | Check | Status |
|---|---|---|---|
| A number quoted here is stale once the code it was measured on changes, and the answer names the file | `evals/measured.py` | `tests/test_evals.py::TestEvals::test_a_recorded_number_goes_stale_when_the_code_it_measured_changes` | tested |
| An isolated check sees a fixed environment. A tuning variable set by the caller is absent from the isolated process | `_fixed_environment` | `tests/test_counterexamples.py::TestTheBasisIsWhatWasRead::test_an_isolated_check_does_not_see_the_environment` | tested |
| Each isolated result records what was closed, found by trying; where the network and the rest of the workspace can be closed they are, and a strict check does not run where they cannot | `closes` | `tests/test_counterexamples.py::TestTheBasisIsWhatWasRead::test_the_record_says_what_was_closed_and_it_was` | tested |
| The setup answers can say which files each check reads | `_config_from` | `tests/test_counterexamples.py::TestTheBasisIsWhatWasRead::test_setup_can_say_what_a_check_reads` | tested |
| No row of this file marked tested can hold without an ordinary pass from each named method | `evals/claims.py` | `evals/test_claims.py::NamedEvidence::test_only_an_ordinary_pass_supports_a_tested_row` | tested |
| The demo runs from a clean copy and prints each idea with real output | `taos_core/demo.py` | `tests/test_demo.py::TestDemo::test_it_runs_from_a_clean_copy_and_shows_each_idea_with_real_output` | tested |
| The first-minute reads run locally on the pendulum demo with networking unavailable. SessionStart, compact status, policy routing, a task capsule and its standing return their expected answers | `hooks/session_start.py`, `taos_core/projections.py`, `taos_core/policy.py`, `taos_core/lifecycle.py`, `taos_core/standing.py` | `tests/test_first_minute.py::LocalReads::test_first_minute_reads_run_without_network_or_external_programs` | tested |

## Cluster examples

| Claim | Code | Check | Status |
|---|---|---|---|
| The sensor review keeps A and B. It identifies C as the only output eligible for a retry after checking the recorded diagnosis | `hpc.review`, `examples/hpc/campaign.json` | `tests/test_hpc_review.py::CampaignReviewTests::test_checked_and_partial_outputs_remain_distinct`, `tests/test_hpc_review.py::CampaignReviewTests::test_changed_or_unreadable_receipts_and_unproved_diagnosis` | tested |
| The scheduler evidence accounts for 220 worker-seconds in the fictional campaign. The proposed batch has a separate estimate | `hpc.review`, `examples/hpc/campaign.json` | `tests/test_progress.py::TestScientificProgress::test_measured_accounting_and_unavailable_are_distinct_from_forecast` | tested |
| In the range-change example, the 14-worker-minute pilot uses references with 37 and 41 readings. The 180-worker-minute repeat exceeds the budget of 60 and leaves two explanations open | `hpc_pilot.plan`, `examples/hpc/pilot/range-change.json` | `evals/test_claims.py::NamedEvidence::test_sensor_pilot_costs_and_reference_counts_match_the_worked_example`, `tests/test_hpc_pilot.py::OperatorWithSixGreenJobs::test_repeating_the_batch_cannot_tell_the_explanations_apart` | tested |
| An earlier recipe and a genuine zero produce different readings in that pilot. A changed receipt or case prevents reuse of the earlier verification | `hpc_pilot.read`, `hpc_pilot.verify` | `tests/test_hpc_pilot.py::LegitimateZero::test_a_real_null_and_a_stale_recipe_reach_different_conclusions`, `tests/test_hpc_pilot.py::IndependentReviewer::test_a_changed_input_check_or_prediction_cannot_reuse_the_old_pass`, `tests/test_hpc_pilot.py::IndependentReviewer::test_an_edited_observation_or_conclusion_is_detected` | tested |
| With the preset plans removed from the six-job example, the planner selects a 14-worker-minute test. Each cheaper combination leaves a required observation missing | `hpc_pilot.design`, `examples/hpc/pilot/range-change.json` | `tests/test_hpc_pilot.py::ComposedTest::test_every_cheaper_combination_was_checked_and_none_settles`, `tests/test_hpc_pilot.py::ComposedTest::test_the_lower_bound_is_three_requirements_a_person_can_add_up` | tested |
| A saved acceptance distinguishes different uses of one finding and evidence cited from different working folders. Changing either use can make the acceptance stale | `standing.finding_marks`, `TaskStore.accept` | `tests/test_standing_findings.py::AcceptanceIsOfTheTestsItRestedOn::test_a_receipt_cited_another_way_later_was_never_accepted`, `tests/test_standing_findings.py::AcceptanceIsOfTheTestsItRestedOn::test_the_same_path_cited_from_two_folders_is_two_uses` | tested |

## Measurements

| Claim | Number | Reproduce | Status |
|---|---|---|---|
| Earlier releases had the counterexample cases: every one at the first, five at the second | 22 of 22 fail at `071a348`; 5 of 22 fail at `89f36ce`; 22 of 22 pass here | `python3 evals/at_revision.py` | measured |
| The tests notice when a protection is removed. The first run, with 16 faults, caught 15; the missing test was added | 40 of 40 seeded faults caught | `python3 evals/mutations.py` | measured |
| Reuse by basis relied on no stale result and executed what an oracle would | 60 executions, 0 wrong, in 360 results relied on | `python3 evals/reuse_frontier.py` | measured, one workload |
| Age limits trade reruns against stale reuse | 180, 90, 48 executions with 30, 83, 161 wrong | same | measured, one workload |
| In the open, under-declared inputs are reused wrongly | 150 wrong in 360 when every check hid one folder | same | measured, one workload |
| Isolated, a check failed on every attempt that required a missing folder in this workload. With all inputs declared, the execution count stayed the same | 0 of 366 runs passed when every check hid one folder and ran isolated; 60 executions, 0 wrong with everything declared | same | measured, one workload |
| Cost of consulting six unchanged checks at three tree sizes | 48 files 1.5× (1.5 to 1.6), 480 files 3.7× (3.4 to 3.8), 4,800 files 26× (24 to 28) the uncached check time (paired medians and 95% intervals) | same | measured, one workload and machine |
| Added cost of isolating one check after an edit | 1.1× (0.93 to 1.2) the uncached check time (isolated minus open, 36 paired edits, 95% interval) | same | measured, one workload and machine |
| Reading one demo session | compact status 470 bytes / 8 lines, PEN-1 capsule 185 bytes / 4 lines, root AGENTS.md 8,181 bytes / 198 lines | `python3 evals/session_footprint.py` | measured, fresh pendulum demo, normalized UTF-8 |
| Fit changes among the declared-input pendulum cases | 27 of 32 changed the fit. 27 earlier passes became stale. Fresh checks passed in 21 cases and failed in 6 | `python3 evals/measurement_audit.py --verify` | measured, one teaching dataset |
| Pendulum controls and independent numerical comparison | 2 unclassified edits returned unknown. 2 omitted-input edits kept an obsolete pass. All 36 estimates and standard errors agreed within 1e-10 m/s² | `python3 evals/measurement_audit.py --verify` | measured, one teaching dataset |
| Requests for one pendulum check across three tasks | 7 requests from 3 tasks, 4 executions, 3 reuses and 2 failed check results | `python3 evals/handoff_audit.py --verify` | measured, one fixture history |
| Faults detected before and after two offsetting score corrections | pooled 6/8 to 6/8 (holds), A 3/4 to 2/4 (fails), B 3/4 to 4/4 (holds) | `python3 evals/model_evaluation.py --verify` | measured, fictional instrument data |
| Checks requested after the four instrument edits | 4 cases, 12 result requests, 8 recorded executions, 4 reuses, 6 failed check results | `python3 evals/model_evaluation.py --verify` | measured, fictional instrument data |
| Wrong definite calls in the seeded pilot simulation | 0 wrong in 3,162 definite calls across 3,000 accepted cases, seed 20261129 | `python3 evals/hpc_pilot_simulation.py --verify` | measured, seeded simulation |
| One planning decision per simulated case | 1,410 correct, 0 wrong and 1,590 unresolved in 3,000 cases | `python3 evals/hpc_pilot_simulation.py --verify` | measured, seeded simulation |
| Disagreements with all inputs declared | 0 task readings across 5,044 operations in 24 simulated histories | `python3 evals/standing_futures.py --verify` | measured, seeded simulation |
| Disagreements with incomplete inputs and build records | 853 task readings across 5,011 operations in 24 simulated histories | `python3 evals/standing_futures.py --verify` | measured, seeded simulation |
| Disagreements after restoring an earlier set of files | 0 task readings across 4,946 operations in 24 simulated histories | `python3 evals/standing_futures.py --verify` | measured, seeded simulation |
| Cases collected by the self-test suite | 598 tests | `./taos selftest`, with Python 3.9 and 3.12 in CI | counted |

## Reported, not reproducible here

The six findings under "What was measured" in `docs/METHOD.md` come from the
private research system this repository was generalized from. They are
counts from small samples of one person's work. The data is not public. Read
them as the reasons the mechanisms exist, not as results you can check.

## Not claimed

- That research done with this system comes out more correct. Nothing here
  measures research outcomes.
- That the cost laws of physical transport networks apply to agent work.
  `docs/METHOD.md` says what is shared with that work (a two-term ledger and
  the question it asks) and what is not (the exponents).
- That the controller in `policies/CONTROL.md` allocates effort optimally. It
  is a bounded one-step rule, and it credits only what it observed.
- That an open check's declaration of what it reads is verified. It is
  trusted, unless the check is marked isolated.
- That an isolated check is a correct check. Isolation makes its result
  depend only on the files it is filed under and a fixed environment. The
  network and the rest of the workspace are closed on macOS only, and a file
  outside the workspace can be read by its absolute path anywhere.
- That anything outside the workspace is seen: the network, the clock, the
  environment, another machine.

<!-- trail: written by docs/trail.py from docs/trail.json. Change the order there, not these lines. -->

---

**Next** · [The experiments behind the claims](../evals/README.md)

<sub>Page 1 of 11 in [Check the evidence](README.md#check-the-evidence) · [Documentation map](README.md) · [Front page](../README.md)</sub>
<!-- /trail -->
