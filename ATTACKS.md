# Attacks

This file is written by `tools/docs.py` from `tools/attacks.py` and `benchmarks/results.json`; a test fails if it is edited by hand or if a test named here does not exist.

`agent-calibration` was reviewed blind by AI models: each reviewer got a clone of the repository and no context, and was asked to make the tool give a false answer or to find a claim the code does not keep. Round 1 looked at version 0.1.0 and round 2 at 0.2.0, two reviewers each (A and B below); rounds 3 and 4 (one reviewer each, C and D) looked at the first and second commits of 0.4.0, and their findings are answered in the same version. Rounds 3 and 4 found three blocking defects, all in `capture`, `salvage` and in sentences wider than the code; after round 4 those commands were marked experimental and the sentences about the core were cut down to what a generated test walks. Round 5 (reviewer E) then found three more: one in the core (A60, a race introduced by a fix of round 4), one in `salvage` (A61) and one in the statistics (A59, a condition the bound needs and the documents did not state). The answers to round 5 have not been reviewed blind. No human statistician has audited it.

The findings that could change an answer are listed, with what happens today; small ones are grouped. "Measured size" comes from `python3 benchmarks/false_alarm.py` (5000 seeded logs per row, a tenth of that for rows of 1,000+ forecasts and for repeated looks); the tests the earlier versions used are kept in `benchmarks/retired.py` only so that their size can be measured here. Each row has its own seed, so a setup that appears in two tables has two slightly different figures. Descriptions of what a review did are in words, not figures.

Status: **fixed** is used only for the core (`add`, `resolve`, `correct`, `report`, `verify`, `list`, `head`): the reproduction the review gave no longer works and the tests named check it. **known limit, experimental feature** is used for everything about `capture`, `salvage`, `import` and `--cluster`: the entry says what happens today in the cases its tests cover, and nothing more is promised, because each fix there was reopened by a variation in the next review. **declared limit** (it still works; the README says so, with its size where there is one), **experimental** (the feature is kept but is outside the verdict guarantee), **open**.

Totals: 25 fixed, 14 declared limit, 23 known limit, experimental feature, 1 open.

## A01 · Calibrated agents were flagged as overconfident

- **Found by:** round 1, A and B (blocking)
- **Attack:** The verdict was a Student t test with the variance estimated from the sample. For probabilities far from 50% that variance collapses: "5%, ten times, nothing happened" printed OVERCONFIDENT, and "90%, twenty times, nothing happened" got no verdict.
- **Today (fixed):** The verdict is the exact Poisson-binomial test implied by the stated probabilities. The first case gets no flag and the second is flagged.
- **Measured size:** Share of calibrated logs flagged. 10 forecasts at 5%: retired test 58.4%, current test 1.4%; 10 forecasts at 5–15%: retired test 34.9%, current test 1.2%; 30 forecasts at 1–10%: retired test 17.8%, current test 1.7%; 30 forecasts at 25–60%: retired test 4.7%, current test 3.2%.
- **Tests:** `test_exact_size_of_both_tests_never_exceeds_the_rate`, `test_false_alarm_rate_is_at_most_5_percent`, `test_identical_gaps_still_get_a_verdict`, `test_rare_events_with_no_hits_are_not_flagged`

## A02 · Parallel writers broke the hash chain for good

- **Found by:** round 1, A and B (blocking)
- **Attack:** Two processes appending at once wrote the same sequence number; `verify` then failed forever.
- **Today (fixed):** Each write takes an exclusive file lock around read, check and append.
- **Measured size:** not a rate.
- **Tests:** `test_parallel_processes_keep_the_chain`, `test_the_log_only_grows`

## A03 · The "overconfident" verdict could not see an agent that is too extreme, and flipped with wording

- **Found by:** round 1, A (blocking) and B
- **Attack:** An agent saying 90% or 10% on coin flips got "no clear bias"; "tests pass: 90%" and "tests fail: 10%" got opposite labels.
- **Today (fixed):** Two verdicts. Lean is named for what it is and declared to depend on wording. Confidence folds each forecast to the favoured side and does not depend on wording.
- **Measured size:** TOO SURE fired on the too-extreme agent in 91% of logs of 30 forecasts and 100% of logs of 100.
- **Tests:** `test_coin_flips_called_at_90_or_10_are_too_sure`, `test_too_extreme_has_no_lean_but_is_too_sure`, `test_confidence_does_not_depend_on_wording`, `test_rewording_never_changes_the_confidence_cell`

## A04 · `capture` crashed when a reply had no FORECAST line

- **Found by:** round 1, A
- **Attack:** The most common failure printed a Python traceback.
- **Today, in the cases its tests cover (known limit, experimental feature):** A one-line error; nothing is recorded.
- **Measured size:** not a rate.
- **Tests:** `test_cli_capture_is_all_or_nothing`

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
- **Today, in the cases its tests cover (known limit, experimental feature):** A row already in the log is left alone and counted in the summary; future times are refused. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_import_twice_adds_nothing`, `test_future_said_at_refused`

## A08 · `import --seal` could stop half way, and imported hidden seals

- **Found by:** round 1, A
- **Attack:** A seal entry without a time left a partial import and a traceback; a hidden seal with a claim file was imported; a tag given as one string became one tag per letter.
- **Today, in the cases its tests cover (known limit, experimental feature):** Every record is validated before anything is written; visibility is checked; each claim file is checked against its seal commitment. Import is experimental.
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
- **Attack:** Most FORECAST lines in ordinary model formatting were dropped, with a zero exit code.
- **Today, in the cases its tests cover (known limit, experimental feature):** Those shapes are read. Any line that looks like an attempt and cannot be read stops the capture with the line listed, and nothing is recorded.
- **Measured size:** not a rate.
- **Tests:** `test_formats`, `test_unreadable_forecast_lines_are_reported`

## A13 · `capture` wrote some lines and then failed

- **Found by:** round 1, A and B
- **Attack:** A bad line late in a reply left the earlier lines recorded; a retry duplicated them.
- **Today, in the cases its tests cover (known limit, experimental feature):** Every line is validated first; all are written under one lock or none are.
- **Measured size:** not a rate.
- **Tests:** `test_cli_capture_is_all_or_nothing`, `test_add_many_is_all_or_nothing`

## A14 · A bare `1` was recorded as 100%

- **Found by:** round 1, A and B
- **Attack:** `agent-cal add 1 ...` meant as 1% became certainty; `1,000` and `1_0%` were also accepted, and digits from other scripts were read as numbers.
- **Today (fixed):** A bare whole number is refused, and so is anything that is not ASCII digits with a point or a percent sign.
- **Measured size:** not a rate.
- **Tests:** `test_refused_forms`, `test_no_probability_is_rounded_however_close`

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
- **Today, in the cases its tests cover (known limit, experimental feature):** The clustered p-value is the larger of two exact ones (independent, and every batch decided by one draw); no verdict under 10 batches. It can only remove flags. It is marked experimental, because between those two cases the bound is not proven.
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
- **Today, in the cases its tests cover (known limit, experimental feature):** Identical rows are all kept; a row matching an open imported forecast records its outcome; the summary says which was which. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_identical_rows_in_one_file_are_all_kept`, `test_reimport_with_outcomes_resolves_open_forecasts`, `test_quoted_newline_and_future_resolution_are_refused`, `test_repeated_column_refused`, `test_semicolons_in_text_do_not_fool_the_delimiter`

## A21 · `capture` turned ">90%" into 90%

- **Found by:** round 2, A and B
- **Attack:** `>90%`, `<10%`, `~40%` and `-40%` were recorded as point probabilities; two forecasts on one line became one.
- **Today, in the cases its tests cover (known limit, experimental feature):** All are refused with the line listed. A seeded fuzz test checks that whatever is recorded is exactly the single number written between the word and the first `|`.
- **Measured size:** not a rate.
- **Tests:** `test_hedged_or_double_forecasts_are_refused`, `test_capture_records_only_what_the_line_states`

## A22 · One torn line made the whole log unreadable

- **Found by:** round 2, A and B
- **Attack:** A partial last line (full disk, crash) made every command exit with a parse error.
- **Today (fixed):** `report` and `list` read up to the first unreadable line and say so; `verify` lists the problem; `head` and every write are refused; `salvage` copies the readable forecasts to a new log. (Round 3 found that `list` and `head` did not say so: A36.)
- **Measured size:** not a rate.
- **Tests:** `test_verify_catches_every_change_made_without_rehashing`, `test_torn_line_keeps_the_readable_prefix`, `test_writes_refused_on_a_broken_log`, `test_list_and_head_say_when_the_log_was_cut`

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
- **Today (fixed):** `correct` appends a correction with a note; `salvage` writes a new log. (Round 4 found that `salvage` lost intact lines and could refuse an honest log: A48, A49.)
- **Measured size:** not a rate.
- **Tests:** `test_correct_keeps_the_first_outcome_and_is_counted`, `test_correct_needs_a_resolution`, `test_salvage_copies_the_readable_part_into_a_new_log`

## A27 · Retrying a command that worked duplicated forecasts

- **Found by:** round 2, B
- **Attack:** Running the same `capture` twice doubled n and made flags easier to get.
- **Today (fixed):** A forecast identical to one still open is refused unless `--again`, in a salvaged log too (A50). Only an exact repeat is caught: the same agent, text and probability.
- **Measured size:** not a rate.
- **Tests:** `test_retrying_add_or_capture_does_not_duplicate`, `test_retry_after_salvage_is_still_refused`

## A28 · A calibrated row shows some flag more often than each test's rate

- **Found by:** round 2, A and B
- **Attack:** Each row gets two tests; readers act on any flag.
- **Today (declared limit):** Unchanged, printed in every report with the worst measured row.
- **Measured size:** Worst measured row (300 forecasts stated at 5–95%): 8.4% of calibrated logs showed at least one flag; one test alone, worst row 5.0%.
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
- **Today (fixed):** A probability with more decimal places than the log stores is refused. (Round 4 found a tolerance in that check: A47.)
- **Measured size:** not a rate.
- **Tests:** `test_probabilities_are_never_rounded`, `test_no_probability_is_rounded_however_close`

## A31 · "FORECASTS:" and "My forecast:" lines were ignored without a word

- **Found by:** round 2, A and B
- **Attack:** Plausible agent output outside the documented shape was skipped silently.
- **Today, in the cases its tests cover (known limit, experimental feature):** A line holding the word forecast or forecasts in any case and a digit, with a `|` or with a colon or equals sign right after the word, is treated as an attempt: it is recorded if it reads as one point probability, and stops the capture otherwise. Prose that mentions a forecast without those marks is still ignored.
- **Measured size:** not a rate.
- **Tests:** `test_near_miss_forecast_lines_are_not_skipped`

## A32 · The confidence verdict is an average over probability bands

- **Found by:** round 2, B
- **Attack:** An agent too sure above 80% and not sure enough below it is flagged about as often as a calibrated one.
- **Today (declared limit):** Unchanged and declared under "What it is not" and Known limits, with its size.
- **Measured size:** Such an agent (15 points each way) showed a confidence flag in 6.5% of logs of 100 forecasts and 6.4% of logs of 300.
- **Tests:** `test_known_limits_carry_their_measured_size`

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

## A36 · `list` and `head` did not say that the log was cut

- **Found by:** round 3, C (blocking)
- **Attack:** On a log with an unreadable line, `list --open` showed the forecasts before it with no warning, and `head` printed a SEQ:HASH of that prefix with the advice to save it. This file said both "say so"; the test checked only `report`.
- **Today (fixed):** `list` prints a warning on standard error naming the first problem; `head` refuses. A test applies a generated change to generated logs and checks both each time.
- **Measured size:** not a rate.
- **Tests:** `test_verify_catches_every_change_made_without_rehashing`, `test_list_and_head_say_when_the_log_was_cut`

## A37 · A forecast restated in a reply's summary was recorded twice

- **Found by:** round 3, C
- **Attack:** `capture` recorded each copy; the copies are fully linked and double n.
- **Today, in the cases its tests cover (known limit, experimental feature):** The same claim twice in one capture stops it with nothing recorded, unless `--again`. Claims are compared without case, spacing, markup and final punctuation, whatever their probabilities (A53). A reworded restatement is not caught.
- **Measured size:** not a rate.
- **Tests:** `test_a_forecast_repeated_inside_one_reply_is_refused`, `test_restated_quoted_and_withdrawn_lines_stop_the_capture`

## A38 · A claim that wrapped onto a second line was cut

- **Found by:** round 3, C
- **Attack:** `capture` read physical lines, so a hard-wrapped claim lost its end; a Unicode line separator inside a claim cut it too.
- **Today, in the cases its tests cover (known limit, experimental feature):** A forecast line followed by any indented line that is not itself a FORECAST line stops the capture (A51 widened this). Only a newline ends a line; other separators inside a claim are refused. A continuation line that is not indented is still not seen: the README and the skill say so.
- **Measured size:** not a rate.
- **Tests:** `test_wrapped_or_split_claims_are_refused`, `test_any_indented_line_after_a_forecast_stops_the_capture`

## A39 · "Forecasting: 60% | b" was skipped next to a valid line

- **Found by:** round 3, C
- **Attack:** The README said any line that looks like an attempt stops the capture; only the words forecast and forecasts did. A word written with a look-alike or invisible character is also skipped.
- **Today, in the cases its tests cover (known limit, experimental feature):** Any word starting with "forecast" counts. Look-alike and invisible characters are not detected; the README says so.
- **Measured size:** not a rate.
- **Tests:** `test_other_spellings_of_the_word_stop_the_capture`

## A40 · `salvage` carried hand-edited lines into a log that then verified

- **Found by:** round 3, C
- **Attack:** An outcome edited by hand failed `verify`; after `salvage` the edited outcome was scored in a new log whose chain was intact.
- **Today, in the cases its tests cover (known limit, experimental feature):** `salvage` leaves out every line that does not match its own hash and says how many. It still cannot see deleted lines or lines edited and re-hashed, and says that too.
- **Measured size:** not a rate.
- **Tests:** `test_salvage_leaves_out_lines_that_fail_their_own_hash`

## A41 · Re-importing a file with a changed outcome kept the old one silently

- **Found by:** round 3, C
- **Attack:** The row was counted as already in the log, with nothing to show the outcomes differed.
- **Today, in the cases its tests cover (known limit, experimental feature):** Nothing is changed, and a warning lists the ids whose outcome differs and points to `correct`. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_reimport_with_a_changed_outcome_is_reported`

## A42 · A closed pipe still printed an exception

- **Found by:** round 3, C
- **Attack:** `agent-cal list | true` printed "Exception ignored ... BrokenPipeError" and exited non-zero, though this file listed it as fixed.
- **Today (fixed):** Output is flushed inside the error handler; the command is silent and keeps its own exit code (A56).
- **Measured size:** not a rate.
- **Tests:** `test_closed_pipe_is_quiet`, `test_bad_bytes_on_stdin_and_broken_pipe`

## A43 · Edges of the Python interface and of the seal import

- **Found by:** round 3, C
- **Attack:** A tag passed as one string became one tag per letter; `resolve(id, True)` raised an AttributeError; a sealbook probability written as a bare 1 was read as certainty.
- **Today (fixed):** One string is one tag; a non-text outcome is a clear error; a bare whole number is refused in a sealbook as everywhere else.
- **Measured size:** not a rate.
- **Tests:** `test_api_edges`

## A44 · The worst measured row understated how often a calibrated row shows a flag

- **Found by:** round 3, C
- **Attack:** Every report printed only the worst measured figure; with forecasts at two opposite values in equal shares the two tests are nearly independent and the share approaches twice one test's rate.
- **Today (declared limit):** The report and the README give the ceiling (twice the rate of one test) next to the worst measured row, and the benchmark has rows of that shape.
- **Measured size:** 300 forecasts at 10% or 90%: 7.0%; 1000 forecasts at 10% or 90%: 7.4% of calibrated logs with at least one flag; worst row of the table 8.4%.
- **Tests:** `test_report_states_power_and_never_says_calibrated`

## A45 · Linked outcomes and `--cluster`: sizes were missing

- **Found by:** round 3, C
- **Attack:** The README said linked outcomes break the bound and that the power of `--cluster` was not measured, without a size for either.
- **Today (declared limit):** Both are measured and printed: in the README, and the cost of `--cluster` in its own banner.
- **Measured size:** calibrated agent, 10 × 3 linked full: plain 30.2%, with --cluster 0.9%; calibrated agent, 30 × 10 linked half: plain 27.1%, with --cluster 0.0%; calibrated agent, 30 × 10 linked full: plain 56.8%, with --cluster 2.6%; too sure agent, 10 × 3 independent: plain 19.6%, with --cluster 3.1%; too sure agent, 30 × 10 independent: plain 95.1%, with --cluster 8.1%; too sure agent, 100 × 3 independent: plain 94.7%, with --cluster 74.3%; calibrated agent, 5 × 10 linked full: plain 100.0%, with --cluster 0.0%; calibrated agent, 4 × 10 linked full: plain 59.0%, with --cluster 0.0% (calibrated: any flag; too sure: confidence flag).
- **Tests:** `test_known_limits_carry_their_measured_size`, `test_cluster_never_adds_a_flag`

## A46 · Reports on very large logs are slow

- **Found by:** round 3, C
- **Attack:** The exact distribution is quadratic in the number of forecasts; a report on tens of thousands of forecasts takes a long time, and every write re-reads the log.
- **Today (declared limit):** Unchanged; the README says so under Known limits. No timing is quoted because it depends on the machine.
- **Measured size:** not a rate.
- **Tests:** none.

## A47 · A probability very close to a stored value was rounded to it

- **Found by:** round 4, D (blocking)
- **Attack:** The check added for A30 had a tolerance: a number with thirteen nines was stored as certainty and printed back as "said 100%", though this file said such numbers are refused.
- **Today (fixed):** The check counts the decimal places of the text that was written, in exact decimal arithmetic with no tolerance (a Python float is taken as its shortest decimal form). A test generates thousands of strings and checks that what is accepted equals the text.
- **Measured size:** not a rate.
- **Tests:** `test_probability_text_is_stored_exactly_or_refused`, `test_no_probability_is_rounded_however_close`

## A48 · `salvage` dropped every line after the first unreadable one, without a count

- **Found by:** round 4, D (blocking)
- **Attack:** A junk line in the middle of a log made `salvage` copy only what came before it; intact forecasts and outcomes after it were lost, the command exited zero and the new log verified. In the review's reproduction four of six forecasts and all six outcomes were lost.
- **Today, in the cases its tests cover (known limit, experimental feature):** `salvage` judges each line on its own, keeps the lines that are readable and match their own hash, prints how many lines of each kind it left out, and exits with a non-zero code when it left out any. What was on those lines is still lost.
- **Measured size:** not a rate.
- **Tests:** `test_salvage_keeps_intact_lines_after_a_bad_one_and_counts_what_it_drops`

## A49 · `salvage` refused a log whose clock had stepped back, and crashed on an odd note

- **Found by:** round 4, D
- **Attack:** One outcome dated before its forecast blocked the whole salvage, stranding the open forecasts; a re-hashed line with a note that is not text printed a traceback.
- **Today, in the cases its tests cover (known limit, experimental feature):** Such an outcome is kept without its time, and counted; a note that is not text is dropped.
- **Measured size:** not a rate.
- **Tests:** `test_salvage_after_the_clock_stepped_back_and_with_odd_notes`

## A50 · Retrying a capture after `salvage` duplicated every forecast

- **Found by:** round 4, D
- **Attack:** The duplicate guard looked only at forecasts logged live; `salvage` marks all of them as imported.
- **Today, in the cases its tests cover (known limit, experimental feature):** The guard covers every open forecast.
- **Measured size:** not a rate.
- **Tests:** `test_retry_after_salvage_is_still_refused`

## A51 · A wrapped claim was still cut when its continuation looked like something else

- **Found by:** round 4, D
- **Attack:** An indented continuation that began like a list item or a quote, held the word forecast, or was indented with other space characters let the cut claim through: six of the eight wrap shapes the review tried were recorded cut.
- **Today, in the cases its tests cover (known limit, experimental feature):** Any indented, non-empty line after a forecast line stops the capture unless it is itself a FORECAST line. Notes under a forecast must not be indented. An unindented continuation is still not seen (A38).
- **Measured size:** not a rate.
- **Tests:** `test_any_indented_line_after_a_forecast_stops_the_capture`

## A52 · `capture` trimmed characters from the end of a claim

- **Found by:** round 4, D
- **Attack:** Trailing underscores, asterisks, backticks and pipes were removed, so a claim ending in a name with underscores, a glob or inline code was stored changed: all four such claims the review tried.
- **Today, in the cases its tests cover (known limit, experimental feature):** The claim is stored as written. Only markup that wraps the whole line is removed, and in a table row the claim is its own cell.
- **Measured size:** not a rate.
- **Tests:** `test_the_claim_is_stored_as_written`

## A53 · A forecast restated with a full stop or a capital was recorded twice

- **Found by:** round 4, D
- **Attack:** The guard of A37 compared exact text, so a trivial change, or the same claim at another probability, got through.
- **Today, in the cases its tests cover (known limit, experimental feature):** See A37: claims in one capture are compared without case, spacing, markup and final punctuation.
- **Measured size:** not a rate.
- **Tests:** `test_restated_quoted_and_withdrawn_lines_stop_the_capture`

## A54 · Quoted, withdrawn and example lines were recorded as the agent's own

- **Found by:** round 4, D
- **Attack:** A quoted forecast of another agent, a struck-through forecast and the instruction echoed back were all recorded under the agent's name: all five such lines the review tried.
- **Today, in the cases its tests cover (known limit, experimental feature):** A quoted line, a struck-through line and a claim that is a placeholder stop the capture. Still recorded, and declared: a FORECAST line inside a code block, and a line that denies itself in words ("this is not my FORECAST: ..."). `capture` attributes every FORECAST line it reads to the agent named on the command line.
- **Measured size:** not a rate.
- **Tests:** `test_restated_quoted_and_withdrawn_lines_stop_the_capture`

## A55 · Smaller findings of round 4

- **Found by:** round 4, D
- **Attack:** A sealbook entry with no commitment skipped the check of its claim file; a CSV row cut short was imported as open; a very long run of spaces made `capture` slow; a refused first write left an empty log file.
- **Today, in the cases its tests cover (known limit, experimental feature):** Each is refused or fixed. The ledger of a sealbook is still not verified here: the command says to run `seal verify` first. Import is experimental.
- **Measured size:** not a rate.
- **Tests:** `test_long_lines_and_short_rows_are_refused`, `test_no_probability_is_rounded_however_close`

## A56 · `verify | true` exited zero on a broken log

- **Found by:** round 4, D
- **Attack:** The fix of A42 returned zero on any closed pipe, whatever the command had found.
- **Today (fixed):** A closed pipe keeps the command's own exit code.
- **Measured size:** not a rate.
- **Tests:** `test_a_closed_pipe_keeps_the_exit_code_of_verify`

## A57 · The size given for linked outcomes was not the worst the repository generates

- **Found by:** round 4, D
- **Attack:** The README quoted one setup; with few batches of rare events, fully linked, the plain report flags a calibrated agent in every log.
- **Today (declared limit):** The benchmark has that setup and the README quotes the worst measured row.
- **Measured size:** Worst measured row: 5 batches of 10 forecasts stated at 10%, fully linked: the plain report showed a flag in 100.0% of calibrated logs.
- **Tests:** `test_known_limits_carry_their_measured_size`

## A58 · The tests enforce "no figure typed by hand" only in part

- **Found by:** round 4, D
- **Attack:** The scan covers three documents and allows a list of round values; a test reruns only some benchmark rows; the benchmark's parameters are written by hand into sentences.
- **Today (declared limit):** Unchanged in substance. The README now says exactly what each test checks and what only the long manual command checks; a row of every section of the benchmark is rerun by the test.
- **Measured size:** not a rate.
- **Tests:** `test_results_file_matches_a_fresh_run_of_sampled_rows`

## A59 · The bound on false flags fails when the agent chooses its next forecast by its record

- **Found by:** round 5, E (blocking)
- **Attack:** The documents said each test flags a calibrated agent at most once in twenty "by construction", given independent outcomes and one look. A calibrated agent that, after a bad run, takes only easy tasks or states only certain claims is flagged more often: its stated probabilities then depend on earlier outcomes, and the test's distribution no longer applies.
- **Today (declared limit):** The test is unchanged. Every statement of the bound now carries both conditions (independent outcomes; stated probabilities that do not depend on earlier outcomes), the report says so, and the benchmark measures the failure. The tool cannot detect it from a log.
- **Measured size:** 100 forecasts, after a flag the agent takes only easy tasks: lean 5.4%, confidence 6.2%, either 11.4%; 100 forecasts, after a flag the agent takes only certain claims: lean 18.2%, confidence 14.4%, either 32.6% of calibrated logs flagged, one look.
- **Tests:** `test_known_limits_carry_their_measured_size`, `test_exact_size_of_both_tests_never_exceeds_the_rate`

## A60 · Writers racing to create a new log could lose a forecast that `add` had reported as recorded

- **Found by:** round 5, E (blocking)
- **Attack:** A refused first write removed the empty log file after releasing the lock; another writer that already held the file wrote its line into a removed file, printed an id and exited zero. The cleanup had been added one round earlier (A55).
- **Today (fixed):** No code path removes the log file. A refused first write leaves an empty file, and the README says so. A test starts refused and accepted writers together on new logs and checks that every id printed is in the log.
- **Measured size:** not a rate.
- **Tests:** `test_writers_racing_on_a_new_log_lose_nothing`, `test_a_refused_first_write_never_removes_the_log_file`, `test_the_log_only_grows`

## A61 · `salvage` dropped intact outcome lines and reported that it had left out none

- **Found by:** round 5, E (blocking)
- **Attack:** Two copies of a log joined (one forecast resolved twice), or an outcome placed above its forecast: the extra or early line was not carried over, the count printed zero and the exit code was zero.
- **Today, in the cases its tests cover (known limit, experimental feature):** `salvage` counts every intact line it does not use and exits with a non-zero code when there is one. The outcome on such a line is still not carried over.
- **Measured size:** not a rate.
- **Tests:** `test_salvage_counts_intact_lines_it_does_not_use`

## A62 · The JSON report of a broken log carried no warning

- **Found by:** round 5, E
- **Attack:** `report --json` on a log that fails `verify` gave numbers from the readable part with only a list of problems among its keys.
- **Today (fixed):** The JSON has a `warning` field that says so.
- **Measured size:** not a rate.
- **Tests:** `test_json_report_of_a_broken_log_carries_a_warning`

## A63 · Smaller findings of round 5

- **Found by:** round 5, E
- **Attack:** Blank lines inserted in a log pass `verify`; a forecast with no batch counts as its own cluster, so "ten batches" was loosely worded; `capture` records a FORECAST line inside an HTML comment; a log path that is a device file stores nothing.
- **Today (declared limit):** The first three are now stated in the README. The last is unchanged.
- **Measured size:** not a rate.
- **Tests:** none.
