# Attacks

This file is written by `tools/docs.py` from `tools/attacks.py` and `benchmarks/results.json`; a test fails if it is edited by hand or if a test named here does not exist.

`agent-calibration` was reviewed blind by AI models: each reviewer got a clone of the repository and no context, and was asked to make the tool give a false answer or to find a claim the code does not keep. Round 1 looked at version 0.1.0 and round 2 at 0.2.0, two reviewers each (A and B below); round 3 looked at 0.4.0. No human statistician has audited it.

Every finding that could change an answer is listed, with what happens today. "Measured size" comes from `python3 benchmarks/false_alarm.py` (5000 seeded logs per row, a tenth of that for rows of 2,000+ forecasts and for repeated looks); the tests the earlier versions used are kept in `benchmarks/retired.py` only so that their size can be measured here.

Status: **fixed** (the attack no longer works), **declared limit** (it still works; the README says so, with its size where there is one), **experimental** (the feature is kept but is outside the verdict guarantee), **open**.

Totals: 23 fixed, 7 declared limit, 4 experimental, 1 open.

## A01 · Calibrated agents were flagged as overconfident

- **Found by:** round 1, A and B (blocking)
- **Attack:** The verdict was a Student t test with the variance estimated from the sample. For probabilities far from 50% that variance collapses: "5%, ten times, nothing happened" printed OVERCONFIDENT, and "90%, twenty times, nothing happened" got no verdict.
- **Today (fixed):** The verdict is the exact Poisson-binomial test implied by the stated probabilities. The first case gets no flag and the second is flagged.
- **Measured size:** Share of calibrated logs flagged. 10 forecasts at 5%: retired test 58.4%, current test 1.4%; 10 forecasts at 5–15%: retired test 34.9%, current test 1.2%; 30 forecasts at 1–10%: retired test 17.8%, current test 1.7%; 30 forecasts at 25–60%: retired test 4.7%, current test 3.2%.
- **Tests:** `test_false_alarm_rate_is_at_most_5_percent`, `test_identical_gaps_still_get_a_verdict`, `test_rare_events_with_no_hits_are_not_flagged`

## A02 · Parallel writers broke the hash chain for good

- **Found by:** round 1, A and B (blocking)
- **Attack:** Two processes appending at once wrote the same sequence number; `verify` then failed forever.
- **Today (fixed):** Each write takes an exclusive file lock around read, check and append.
- **Measured size:** not a rate.
- **Tests:** `test_parallel_processes_keep_the_chain`

## A03 · The "overconfident" verdict could not see an agent that is too extreme, and flipped with wording

- **Found by:** round 1, A (blocking) and B
- **Attack:** An agent saying 90% or 10% on coin flips got "no clear bias"; "tests pass: 90%" and "tests fail: 10%" got opposite labels.
- **Today (fixed):** Two verdicts. Lean is named for what it is and declared to depend on wording. Confidence folds each forecast to the favoured side and does not depend on wording.
- **Measured size:** TOO SURE fired on the too-extreme agent in 91% of logs of 30 forecasts and 100% of logs of 100.
- **Tests:** `test_coin_flips_called_at_90_or_10_are_too_sure`, `test_too_extreme_has_no_lean_but_is_too_sure`, `test_confidence_does_not_depend_on_wording`, `test_rewording_never_changes_the_confidence_cell`

## A04 · `capture` crashed when a reply had no FORECAST line

- **Found by:** round 1, A
- **Attack:** The most common failure printed a Python traceback.
- **Today (fixed):** A one-line error; nothing is recorded.
- **Measured size:** not a rate.
- **Tests:** `test_errors_have_no_traceback`

## A05 · The t table fallback was looser than it said

- **Found by:** round 1, A and B
- **Attack:** For degrees of freedom not in the table the code used a smaller critical value and called it stricter.
- **Today (fixed):** There is no t test and no table in the package.
- **Measured size:** not a rate.
- **Tests:** `test_no_student_t_left_in_the_package`

## A06 · `verify` says OK after lines are cut from the end, or after an edit with the hashes recomputed

- **Found by:** round 1, A and B; round 2, A and B
- **Attack:** Dropping the last resolution and resolving again, or rewriting any line and re-chaining the lines after it with a short script, passes `verify`.
- **Today (declared limit):** Unchanged, and stated in the README: the chain has no key. `agent-cal head` prints SEQ:HASH to save outside the log; `verify --head` then fails on both attacks.
- **Measured size:** not a rate.
- **Tests:** `test_tail_cut_needs_a_saved_head`, `test_rechained_edit_passes_verify_and_fails_a_saved_head`

## A07 · Importing the same file twice doubled the sample

- **Found by:** round 1, A and B
- **Attack:** `import --csv` twice gave twice the forecasts with no warning; a `said_at` in the future was accepted.
- **Today (experimental):** A row already in the log is left alone and counted in the summary; future times are refused. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_import_twice_adds_nothing`, `test_future_said_at_refused`

## A08 · `import --seal` could stop half way, and imported hidden seals

- **Found by:** round 1, A
- **Attack:** A seal entry without a time left a partial import and a traceback; a hidden seal with a claim file was imported; a tag given as one string became one tag per letter.
- **Today (experimental):** Every record is validated before anything is written; visibility is checked; each claim file is checked against its seal commitment. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_bad_sealbook_imports_nothing`, `test_seal_hidden_with_claim_file_and_string_tags`, `test_seal_claim_not_matching_its_commitment_is_refused`, `test_sample_sealbook_written_by_seal`

## A09 · Tracebacks on bad input

- **Found by:** round 1, A and B; round 2, B
- **Attack:** A CSV row with an extra field, a missing folder for `--out`, an unreadable log, hand-edited log lines, bad bytes on standard input and a closed pipe all printed tracebacks.
- **Today (fixed):** Each prints a one-line error.
- **Measured size:** not a rate.
- **Tests:** `test_extra_field_is_a_clear_error`, `test_file_system_errors_are_clear`, `test_malformed_lines_give_errors_not_tracebacks`, `test_bad_due_date_edited_by_hand`, `test_bad_bytes_on_stdin_and_broken_pipe`

## A10 · The README points at repositories nobody can see

- **Found by:** round 1, A; round 2, A and B
- **Attack:** The clone URL, the plugin marketplace path and the sibling tool `seal` were not public.
- **Today (open):** Still true until this repository is published; the README says so under Known limits. `examples/seal-sample/` holds a sealbook written by `seal`, so the import can be checked here.
- **Measured size:** not a rate.
- **Tests:** `test_sample_sealbook_written_by_seal`

## A11 · `--cluster` silently changed what the bias column meant

- **Found by:** round 1, B
- **Attack:** With clusters, bias became a mean of cluster means and could change sign against the columns next to it.
- **Today (fixed):** Bias and every other column are per forecast with or without `--cluster`.
- **Measured size:** not a rate.
- **Tests:** `test_cluster_keeps_bias_per_forecast`

## A12 · `capture` skipped forecasts written as list items, headings or table cells

- **Found by:** round 1, B
- **Attack:** Seven of eight FORECAST lines in ordinary model formatting were dropped with exit code 0.
- **Today (fixed):** Those shapes are read. Any line that looks like an attempt and cannot be read stops the capture with the line listed, and nothing is recorded.
- **Measured size:** not a rate.
- **Tests:** `test_formats`, `test_unreadable_forecast_lines_are_reported`

## A13 · `capture` wrote some lines and then failed

- **Found by:** round 1, A and B
- **Attack:** A bad line late in a reply left the earlier lines recorded; a retry duplicated them.
- **Today (fixed):** Every line is validated first; all are written under one lock or none are.
- **Measured size:** not a rate.
- **Tests:** `test_cli_capture_is_all_or_nothing`, `test_add_many_is_all_or_nothing`

## A14 · A bare `1` was recorded as 100%

- **Found by:** round 1, A and B
- **Attack:** `agent-cal add 1 ...` meant as 1% became certainty; `1,000` and `1_0%` were also accepted, and digits from other scripts were read as numbers.
- **Today (fixed):** A bare whole number is refused, and so is anything that is not ASCII digits with a point or a percent sign.
- **Measured size:** not a rate.
- **Tests:** `test_refused_forms`

## A15 · The demo did not regenerate the same bytes; the README test checked two lines

- **Found by:** round 1, A and B
- **Attack:** Running the example rewrote the tracked file with new ids, and only two README rows were compared.
- **Today (fixed):** Ids are seeded; the whole demo report in the README is pasted by a script and compared by a test.
- **Measured size:** not a rate.
- **Tests:** `test_demo_regenerates_byte_for_byte`, `test_generated_blocks_match_the_scripts`

## A16 · An honest log failed `verify` when the clock stepped back

- **Found by:** round 1, A and B
- **Attack:** A time correction between two writes made every later `verify` fail.
- **Today (fixed):** `verify` does not compare times between lines.
- **Measured size:** not a rate.
- **Tests:** `test_clock_stepping_back_does_not_break_verify`

## A17 · `--cluster` flagged calibrated agents too often, and gave verdicts from two batches

- **Found by:** round 2, B (blocking) and A
- **Attack:** The clustered test was a normal approximation over a handful of batches, in the case it exists for.
- **Today (experimental):** The clustered p-value is the larger of two exact ones (independent, and every batch decided by one draw); no verdict under 10 batches. It can only remove flags. It is marked experimental, because between those two cases the bound is not proven.
- **Measured size:** Share of calibrated, fully linked logs flagged. 4 batches × 10 at 30%, fully linked: retired test 8.8%, current test 0.0%; 5 batches × 10 at 10%, fully linked: retired test 8.1%, current test 0.0%; 10 batches × 3 at 30%, fully linked: retired test 7.2%, current test 1.1%; 2 batches × 5 at 5%, fully linked: retired test 9.7%, current test 0.0%. Worst current row with a verdict: fully linked 3.8%, half linked 0.2%.
- **Tests:** `test_clustered_false_alarms_in_the_reviewers_setups`, `test_cluster_verdict_needs_ten_clusters`, `test_cluster_never_adds_a_flag`

## A18 · Above 2,000 forecasts the "exact" test was a normal approximation

- **Found by:** round 2, A and B
- **Attack:** Rows above that size switched method without saying so and went over the stated rate for rare events.
- **Today (fixed):** The exact distribution is used at every size.
- **Measured size:** Share of calibrated logs flagged. 2001 forecasts at 0.2%: retired test 8.4%, current test 4.4%; 3000 forecasts at 0.3%: retired test 6.8%, current test 4.8%.
- **Tests:** `test_large_logs_stay_exact`, `test_trimmed_distribution_matches_the_full_one`

## A19 · The confidence test is weak against textbook overconfidence

- **Found by:** round 2, A
- **Attack:** The README showed the test's best case. Against a log-odds slope below 1 with probabilities spread out, it misses most too-sure agents in small logs.
- **Today (declared limit):** Unchanged test. The report no longer prints anything that reads as "calibrated": no flag is "no flag at this sample size", and the measured power is printed under the first table.
- **Measured size:** Against the textbook too-sure agent (slope 0.5), TOO SURE fired in 18% of logs of 30 forecasts, 53% of 100 and 95% of 300; against slope 0.7, in 8%, 21% and 53%.
- **Tests:** `test_report_states_power_and_never_says_calibrated`

## A20 · `import` dropped repeated rows and never recorded later outcomes

- **Found by:** round 2, A and B
- **Attack:** Two identical rows in one file imported as one; re-importing a file with outcomes filled in changed nothing; both were reported as "already imported".
- **Today (experimental):** Identical rows are all kept; a row matching an open imported forecast records its outcome; the summary says which was which. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_identical_rows_in_one_file_are_all_kept`, `test_reimport_with_outcomes_resolves_open_forecasts`, `test_quoted_newline_and_future_resolution_are_refused`, `test_repeated_column_refused`, `test_semicolons_in_text_do_not_fool_the_delimiter`

## A21 · `capture` turned ">90%" into 90%

- **Found by:** round 2, A and B
- **Attack:** `>90%`, `<10%`, `~40%` and `-40%` were recorded as point probabilities; two forecasts on one line became one.
- **Today (fixed):** All are refused with the line listed. A seeded fuzz test checks that whatever is recorded is exactly the single number written between the word and the first `|`.
- **Measured size:** not a rate.
- **Tests:** `test_hedged_or_double_forecasts_are_refused`, `test_capture_records_only_what_the_line_states`

## A22 · One torn line made the whole log unreadable

- **Found by:** round 2, A and B
- **Attack:** A partial last line (full disk, crash) made every command exit with a parse error.
- **Today (fixed):** `report`, `list` and `head` read up to the first unreadable line and say so; `verify` lists the problem; writes stay refused; `salvage` copies the readable forecasts to a new log.
- **Measured size:** not a rate.
- **Tests:** `test_torn_line_keeps_the_readable_prefix`, `test_salvage_copies_the_readable_part_into_a_new_log`, `test_writes_refused_on_a_broken_log`

## A23 · Every report printed a literal `%%`

- **Found by:** round 2, A and B
- **Attack:** One line of "How to read this" was never formatted, and the README test did not look at that section.
- **Today (fixed):** Fixed; the README holds the whole report, pasted by a script.
- **Measured size:** not a rate.
- **Tests:** `test_report_has_no_doubled_percent_sign`

## A24 · Reading the report after every resolution is not covered by the bound

- **Found by:** round 2, B
- **Attack:** A calibrated agent checked again and again is flagged at some point far more often than once in twenty.
- **Today (declared limit):** Unchanged, declared in the README and in the skill, which asks for fixed points to look.
- **Measured size:** up to 50 forecasts, looking every resolution: lean 13%, confidence 13%; up to 100 forecasts, looking every resolution: lean 17%, confidence 21%; up to 300 forecasts, looking every 10 resolutions: lean 20%, confidence 23% (share of calibrated logs flagged at least once).
- **Tests:** `test_known_limits_carry_their_measured_size`

## A25 · The lean test fires on agents that do not lean

- **Found by:** round 2, B
- **Attack:** A too-extreme agent with no lean is flagged LEANS YES or LEANS NO; the direction is then arbitrary.
- **Today (declared limit):** When the same row is TOO SURE, the lean label says that this trips the test without any lean.
- **Measured size:** On the too-extreme agent the lean test fired in 18% of logs of 30 forecasts and 22% of logs of 100.
- **Tests:** `test_lean_flag_next_to_too_sure_carries_a_caveat`

## A26 · No way to fix a wrong outcome or carry forecasts out of a broken log

- **Found by:** round 2, B
- **Attack:** A mistyped resolution was permanent; a log that failed `verify` stranded its open forecasts.
- **Today (fixed):** `correct` appends a correction with a note; `salvage` writes a new log.
- **Measured size:** not a rate.
- **Tests:** `test_correct_keeps_the_first_outcome_and_is_counted`, `test_correct_needs_a_resolution`, `test_salvage_copies_the_readable_part_into_a_new_log`

## A27 · Retrying a command that worked duplicated forecasts

- **Found by:** round 2, B
- **Attack:** Running the same `capture` twice doubled n and made flags easier to get.
- **Today (fixed):** A forecast identical to one still open is refused unless `--again`.
- **Measured size:** not a rate.
- **Tests:** `test_retrying_add_or_capture_does_not_duplicate`

## A28 · A calibrated row shows some flag more often than each test's rate

- **Found by:** round 2, A and B
- **Attack:** Each row gets two tests; readers act on any flag.
- **Today (declared limit):** Unchanged, printed in every report with the worst measured row.
- **Measured size:** Worst measured row (300 forecasts stated at 5–95%): 8.4% of calibrated logs showed at least one flag; one test alone, worst row 4.4%.
- **Tests:** `test_report_states_power_and_never_says_calibrated`

## A29 · A 100% forecast that failed was not called out

- **Found by:** round 2, A
- **Attack:** Only the total count is tested, so a row with an impossible miss could read LEANS NO.
- **Today (fixed):** The report opens with a warning counting forecasts that said 0% or 100% and were wrong.
- **Measured size:** not a rate.
- **Tests:** `test_certain_and_wrong_is_called_out`

## A30 · Probabilities were silently rounded

- **Found by:** round 2, B
- **Attack:** 0.9999999 was stored as 1.0, and one miss then gave p = 0.
- **Today (fixed):** A probability with more decimal places than the log stores is refused.
- **Measured size:** not a rate.
- **Tests:** `test_probabilities_are_never_rounded`

## A31 · "FORECASTS:" and "My forecast:" lines were ignored without a word

- **Found by:** round 2, A and B
- **Attack:** Plausible agent output outside the documented shape was skipped silently.
- **Today (fixed):** A line holding the word forecast or forecasts in any case and a digit, with a `|` or with a colon or equals sign right after the word, is treated as an attempt: it is recorded if it reads as one point probability, and stops the capture otherwise. Prose that mentions a forecast without those marks is still ignored.
- **Measured size:** not a rate.
- **Tests:** `test_near_miss_forecast_lines_are_not_skipped`

## A32 · The confidence verdict is an average over probability bands

- **Found by:** round 2, B
- **Attack:** An agent too sure above 80% and not sure enough below it is flagged about as often as a calibrated one.
- **Today (declared limit):** Unchanged and declared under "What it is not". Its size is not measured in this repository.
- **Measured size:** not a rate.
- **Tests:** none.

## A33 · `verify` never read the format number

- **Found by:** round 2, B
- **Attack:** A line with another `fmt` value passed.
- **Today (fixed):** `verify` reports any line whose format is not the one this version reads.
- **Measured size:** not a rate.
- **Tests:** `test_unknown_format_number_fails_verify`

## A34 · Smaller findings

- **Found by:** round 2, A and B
- **Attack:** `resolve` on a missing log created an empty file; control characters in claims reached the terminal; the launcher failed through a symlink; `--log` after the command was rejected.
- **Today (fixed):** Each is fixed.
- **Measured size:** not a rate.
- **Tests:** `test_resolve_on_a_missing_log_creates_nothing`, `test_control_characters_in_claims_refused`, `test_launcher_through_a_symlink`, `test_log_option_after_the_command`

## A35 · What no code can fix

- **Found by:** rounds 1 and 2, A and B
- **Attack:** The clock is the writer's; the resolver is the oracle; nothing shows a forecast was blind; misses can be left unresolved; the base-rate Brier uses hindsight; every write re-reads the whole log; Windows locking is untested.
- **Today (declared limit):** Each is stated in the README under "What it is not" or "Known limits". Open forecasts past their due date are counted in every report.
- **Measured size:** not a rate.
- **Tests:** `test_void_and_open_not_scored_and_past_due_warned`
