"""The attacks found by the blind reviews, and how ATTACKS.md is written from them.

Each entry: who found it, what the attack was, what happens today, its
measured size (a function of the benchmark results, or None when the attack is
a behaviour and not a rate), the status and the tests that cover it.
``tools/docs.py --write`` renders ATTACKS.md; tests/test_docs.py checks that
the file matches and that every test named here exists.

Reviews: round 1 on version 0.1.0 and round 2 on 0.2.0, two AI reviewers each
(called A and B here), and round 3 on 0.4.0 (one reviewer, C). Each reviewer
saw only a clone of the repository, with no context from the author. Round 3
looked at the first commit of 0.4.0 and round 4 (reviewer D) at the second;
their findings were fixed in the same version.
"""


def p1(x):
    return "%.1f%%" % x


def p0(x):
    return "%.0f%%" % x


def retired(rows):
    return "; ".join("%s: retired test %s, current test %s" % (r["setup"], p1(r["retired"]), p1(r["current"]))
                     for r in rows)


FIXED, DECLARED, EXPERIMENTAL, OPEN = "fixed", "declared limit", "known limit, experimental feature", "open"
# Entries about capture, salvage, import and --cluster never say "fixed": each fix so far was reopened by a
# variation in the next review, so they are listed as known limits of experimental features.
EXPERIMENTAL_IDS = {"A04", "A07", "A08", "A12", "A13", "A17", "A20", "A21", "A31", "A37", "A38", "A39", "A40",
                    "A41", "A48", "A49", "A50", "A51", "A52", "A53", "A54", "A55", "A61"}

ATTACKS = [
    # ---- round 1 (0.1.0) ---------------------------------------------------
    dict(id="A01", found="round 1, A and B (blocking)",
         title="Calibrated agents were flagged as overconfident",
         attack="The verdict was a Student t test with the variance estimated from the sample. For "
                "probabilities far from 50% that variance collapses: \"5%, ten times, nothing happened\" printed "
                "OVERCONFIDENT, and \"90%, twenty times, nothing happened\" got no verdict.",
         today="The verdict is the exact Poisson-binomial test implied by the stated probabilities. The first "
               "case gets no flag and the second is flagged.",
         size=lambda res, f: "Share of calibrated logs flagged. " + retired(f["retired"]["student_t"]) + ".",
         status=FIXED,
         tests=["test_exact_size_of_both_tests_never_exceeds_the_rate", "test_false_alarm_rate_is_at_most_5_percent",
                "test_identical_gaps_still_get_a_verdict",
                "test_rare_events_with_no_hits_are_not_flagged"]),
    dict(id="A02", found="round 1, A and B (blocking)",
         title="Parallel writers broke the hash chain for good",
         attack="Two processes appending at once wrote the same sequence number; `verify` then failed forever.",
         today="Each write takes an exclusive file lock around read, check and append.",
         size=None, status=FIXED, tests=["test_parallel_processes_keep_the_chain", "test_the_log_only_grows"]),
    dict(id="A03", found="round 1, A (blocking) and B",
         title="The \"overconfident\" verdict could not see an agent that is too extreme, and flipped with wording",
         attack="An agent saying 90% or 10% on coin flips got \"no clear bias\"; \"tests pass: 90%\" and "
                "\"tests fail: 10%\" got opposite labels.",
         today="Two verdicts. Lean is named for what it is and declared to depend on wording. Confidence folds "
               "each forecast to the favoured side and does not depend on wording.",
         size=lambda res, f: "TOO SURE fired on the too-extreme agent in %s of logs of 30 forecasts and %s of "
                             "logs of 100." % (p0(f["extreme"][30]["confidence"]), p0(f["extreme"][100]["confidence"])),
         status=FIXED,
         tests=["test_coin_flips_called_at_90_or_10_are_too_sure", "test_too_extreme_has_no_lean_but_is_too_sure",
                "test_confidence_does_not_depend_on_wording", "test_rewording_never_changes_the_confidence_cell"]),
    dict(id="A04", found="round 1, A", title="`capture` crashed when a reply had no FORECAST line",
         attack="The most common failure printed a Python traceback.",
         today="A one-line error; nothing is recorded.", size=None, status=FIXED,
         tests=["test_cli_capture_is_all_or_nothing"]),
    dict(id="A05", found="round 1, A and B", title="The t table fallback was looser than it said",
         attack="For degrees of freedom not in the table the code used a smaller critical value and called it stricter.",
         today="There is no t test and no table in the package.", size=None, status=FIXED,
         tests=["test_no_student_t_left_in_the_package"]),
    dict(id="A06", found="round 1, A and B; round 2, A and B",
         title="`verify` says OK after lines are cut from the end, or after an edit with the hashes recomputed",
         attack="Dropping the last resolution and resolving again, or rewriting any line and re-chaining the "
                "lines after it with a short script, passes `verify`.",
         today="Unchanged, and stated in the README: the chain has no key. `agent-cal head` prints SEQ:HASH to "
               "save outside the log; `verify --head` then fails on both attacks.",
         size=None, status=DECLARED,
         tests=["test_tail_cut_needs_a_saved_head", "test_rechained_edit_passes_verify_and_fails_a_saved_head"]),
    dict(id="A07", found="round 1, A and B", title="Importing the same file twice doubled the sample",
         attack="`import --csv` twice gave twice the forecasts with no warning; a `said_at` in the future was accepted.",
         today="A row already in the log is left alone and counted in the summary; future times are refused. "
               "Import is experimental.",
         size=None, status=EXPERIMENTAL, tests=["test_import_twice_adds_nothing", "test_future_said_at_refused"]),
    dict(id="A08", found="round 1, A", title="`import --seal` could stop half way, and imported hidden seals",
         attack="A seal entry without a time left a partial import and a traceback; a hidden seal with a claim "
                "file was imported; a tag given as one string became one tag per letter.",
         today="Every record is validated before anything is written; visibility is checked; each claim file "
               "is checked against its seal commitment. Import is experimental.",
         size=None, status=EXPERIMENTAL,
         tests=["test_bad_sealbook_imports_nothing", "test_seal_hidden_with_claim_file_and_string_tags",
                "test_seal_claim_not_matching_its_commitment_is_refused", "test_sample_sealbook_written_by_seal"]),
    dict(id="A09", found="round 1, A and B; round 2, B", title="Tracebacks on bad input",
         attack="A CSV row with an extra field, a missing folder for `--out`, an unreadable log, hand-edited "
                "log lines, bad bytes on standard input and a closed pipe all printed tracebacks.",
         today="Each prints a one-line error.", size=None, status=FIXED,
         tests=["test_extra_field_is_a_clear_error", "test_file_system_errors_are_clear",
                "test_malformed_lines_give_errors_not_tracebacks", "test_bad_due_date_edited_by_hand",
                "test_bad_bytes_on_stdin_and_broken_pipe"]),
    dict(id="A10", found="round 1, A; round 2, A and B", title="The README points at repositories nobody can see",
         attack="The clone URL, the plugin marketplace path and the sibling tool `seal` were not public.",
         today="Still true until this repository is published; the README says so under Known limits. "
               "`examples/seal-sample/` holds a sealbook written by `seal`, so the import can be checked here.",
         size=None, status=OPEN, tests=["test_sample_sealbook_written_by_seal"]),
    dict(id="A11", found="round 1, B", title="`--cluster` silently changed what the bias column meant",
         attack="With clusters, bias became a mean of cluster means and could change sign against the columns next to it.",
         today="Bias and every other column are per forecast with or without `--cluster`.",
         size=None, status=FIXED, tests=["test_cluster_keeps_bias_per_forecast"]),
    dict(id="A12", found="round 1, B", title="`capture` skipped forecasts written as list items, headings or table cells",
         attack="Most FORECAST lines in ordinary model formatting were dropped, with a zero exit code.",
         today="Those shapes are read. Any line that looks like an attempt and cannot be read stops the "
               "capture with the line listed, and nothing is recorded.",
         size=None, status=FIXED, tests=["test_formats", "test_unreadable_forecast_lines_are_reported"]),
    dict(id="A13", found="round 1, A and B", title="`capture` wrote some lines and then failed",
         attack="A bad line late in a reply left the earlier lines recorded; a retry duplicated them.",
         today="Every line is validated first; all are written under one lock or none are.",
         size=None, status=FIXED, tests=["test_cli_capture_is_all_or_nothing", "test_add_many_is_all_or_nothing"]),
    dict(id="A14", found="round 1, A and B", title="A bare `1` was recorded as 100%",
         attack="`agent-cal add 1 ...` meant as 1% became certainty; `1,000` and `1_0%` were also accepted, and "
                "digits from other scripts were read as numbers.",
         today="A bare whole number is refused, and so is anything that is not ASCII digits with a point or a "
               "percent sign.",
         size=None, status=FIXED, tests=["test_refused_forms", "test_no_probability_is_rounded_however_close"]),
    dict(id="A15", found="round 1, A and B", title="The demo did not regenerate the same bytes; the README test checked two lines",
         attack="Running the example rewrote the tracked file with new ids, and only two README rows were compared.",
         today="Ids are seeded; the whole demo report in the README is pasted by a script and compared by a test.",
         size=None, status=FIXED,
         tests=["test_demo_regenerates_byte_for_byte", "test_generated_blocks_match_the_scripts"]),
    dict(id="A16", found="round 1, A and B", title="An honest log failed `verify` when the clock stepped back",
         attack="A time correction between two writes made every later `verify` fail.",
         today="`verify` does not compare times between lines.", size=None, status=FIXED,
         tests=["test_clock_stepping_back_does_not_break_verify"]),
    # ---- round 2 (0.2.0) ---------------------------------------------------
    dict(id="A17", found="round 2, B (blocking) and A",
         title="`--cluster` flagged calibrated agents too often, and gave verdicts from two batches",
         attack="The clustered test was a normal approximation over a handful of batches, in the case it exists for.",
         today="The clustered p-value is the larger of two exact ones (independent, and every batch decided "
               "by one draw); no verdict under 10 batches. It can only remove flags. It is marked experimental, "
               "because between those two cases the bound is not proven.",
         size=lambda res, f: "Share of calibrated, fully linked logs flagged. " + retired(f["retired"]["cluster_normal"])
                             + ". Worst current row with a verdict: fully linked %s, half linked %s."
                             % (p1(max(max(r["lean_flagged"], r["confidence_flagged"]) for r in res["cluster"] if r["link"] == "full")),
                                p1(max(max(r["lean_flagged"], r["confidence_flagged"]) for r in res["cluster"] if r["link"] == "half"))),
         status=EXPERIMENTAL,
         tests=["test_clustered_false_alarms_in_the_reviewers_setups", "test_cluster_verdict_needs_ten_clusters",
                "test_cluster_never_adds_a_flag"]),
    dict(id="A18", found="round 2, A and B", title="Above 2,000 forecasts the \"exact\" test was a normal approximation",
         attack="Rows above that size switched method without saying so and went over the stated rate for rare events.",
         today="The exact distribution is used at every size.",
         size=lambda res, f: "Share of calibrated logs flagged. " + retired(f["retired"]["normal_large_n"]) + ".",
         status=FIXED, tests=["test_large_logs_stay_exact", "test_trimmed_distribution_matches_the_full_one"]),
    dict(id="A19", found="round 2, A", title="The confidence test is weak against textbook overconfidence",
         attack="The README showed the test's best case. Against a log-odds slope below 1 with probabilities "
                "spread out, it misses most too-sure agents in small logs.",
         today="Unchanged test. The report no longer prints anything that reads as \"calibrated\": no flag is "
               "\"no flag at this sample size\", and the measured power is printed under the first table.",
         size=lambda res, f: "Against the textbook too-sure agent (slope 0.5), TOO SURE fired in %s of logs of 30 "
                             "forecasts, %s of 100 and %s of 300; against slope 0.7, in %s, %s and %s."
                             % tuple([p0(f["text"][n]["confidence"]) for n in (30, 100, 300)]
                                     + [p0(f["mild"][n]["confidence"]) for n in (30, 100, 300)]),
         status=DECLARED, tests=["test_report_states_power_and_never_says_calibrated"]),
    dict(id="A20", found="round 2, A and B", title="`import` dropped repeated rows and never recorded later outcomes",
         attack="Two identical rows in one file imported as one; re-importing a file with outcomes filled in "
                "changed nothing; both were reported as \"already imported\".",
         today="Identical rows are all kept; a row matching an open imported forecast records its outcome; the "
               "summary says which was which. Import is experimental.",
         size=None, status=EXPERIMENTAL,
         tests=["test_identical_rows_in_one_file_are_all_kept", "test_reimport_with_outcomes_resolves_open_forecasts",
                "test_quoted_newline_and_future_resolution_are_refused", "test_repeated_column_refused",
                "test_semicolons_in_text_do_not_fool_the_delimiter"]),
    dict(id="A21", found="round 2, A and B", title="`capture` turned \">90%\" into 90%",
         attack="`>90%`, `<10%`, `~40%` and `-40%` were recorded as point probabilities; two forecasts on one "
                "line became one.",
         today="All are refused with the line listed. A seeded fuzz test checks that whatever is recorded is "
               "exactly the single number written between the word and the first `|`.",
         size=None, status=FIXED,
         tests=["test_hedged_or_double_forecasts_are_refused", "test_capture_records_only_what_the_line_states"]),
    dict(id="A22", found="round 2, A and B", title="One torn line made the whole log unreadable",
         attack="A partial last line (full disk, crash) made every command exit with a parse error.",
         today="`report` and `list` read up to the first unreadable line and say so; `verify` lists the "
               "problem; `head` and every write are refused; `salvage` copies the readable forecasts to a new "
               "log. (Round 3 found that `list` and `head` did not say so: A36.)",
         size=None, status=FIXED,
         tests=["test_verify_catches_every_change_made_without_rehashing", "test_torn_line_keeps_the_readable_prefix",
                "test_writes_refused_on_a_broken_log", "test_list_and_head_say_when_the_log_was_cut"]),
    dict(id="A23", found="round 2, A and B", title="Every report printed a literal `%%`",
         attack="One line of \"How to read this\" was never formatted, and the README test did not look at that section.",
         today="Fixed; the README holds the whole report, pasted by a script.",
         size=None, status=FIXED, tests=["test_report_has_no_doubled_percent_sign"]),
    dict(id="A24", found="round 2, B", title="Reading the report after every resolution is not covered by the bound",
         attack="A calibrated agent checked again and again is flagged at some point far more often than once in twenty.",
         today="Unchanged, declared in the README and in the skill, which asks for fixed points to look.",
         size=lambda res, f: "; ".join(
             "up to %d forecasts, looking every %s: lean %s, confidence %s"
             % (r["upto"], "resolution" if r["every"] == 1 else "%d resolutions" % r["every"], p0(r["lean"]), p0(r["confidence"]))
             for r in res["looks"]) + " (share of calibrated logs flagged at least once).",
         status=DECLARED, tests=["test_known_limits_carry_their_measured_size"]),
    dict(id="A25", found="round 2, B", title="The lean test fires on agents that do not lean",
         attack="A too-extreme agent with no lean is flagged LEANS YES or LEANS NO; the direction is then arbitrary.",
         today="When the same row is TOO SURE, the lean label says that this trips the test without any lean.",
         size=lambda res, f: "On the too-extreme agent the lean test fired in %s of logs of 30 forecasts and %s of "
                             "logs of 100." % (p0(f["extreme"][30]["lean"]), p0(f["extreme"][100]["lean"])),
         status=DECLARED, tests=["test_lean_flag_next_to_too_sure_carries_a_caveat"]),
    dict(id="A26", found="round 2, B", title="No way to fix a wrong outcome or carry forecasts out of a broken log",
         attack="A mistyped resolution was permanent; a log that failed `verify` stranded its open forecasts.",
         today="`correct` appends a correction with a note; `salvage` writes a new log. (Round 4 found "
               "that `salvage` lost intact lines and could refuse an honest log: A48, A49.)",
         size=None, status=FIXED,
         tests=["test_correct_keeps_the_first_outcome_and_is_counted", "test_correct_needs_a_resolution",
                "test_salvage_copies_the_readable_part_into_a_new_log"]),
    dict(id="A27", found="round 2, B", title="Retrying a command that worked duplicated forecasts",
         attack="Running the same `capture` twice doubled n and made flags easier to get.",
         today="A forecast identical to one still open is refused unless `--again`, in a salvaged log too "
               "(A50). Only an exact repeat is caught: the same agent, text and probability.",
         size=None, status=FIXED,
         tests=["test_retrying_add_or_capture_does_not_duplicate", "test_retry_after_salvage_is_still_refused"]),
    dict(id="A28", found="round 2, A and B", title="A calibrated row shows some flag more often than each test's rate",
         attack="Each row gets two tests; readers act on any flag.",
         today="Unchanged, printed in every report with the worst measured row.",
         size=lambda res, f: "Worst measured row (%d forecasts stated at %s): %s of calibrated logs showed at "
                             "least one flag; one test alone, worst row %s."
                             % (f["either_row"]["n"], f["either_row"]["stated"], p1(f["either"]), p1(f["one"])),
         status=DECLARED, tests=["test_report_states_power_and_never_says_calibrated"]),
    dict(id="A29", found="round 2, A", title="A 100% forecast that failed was not called out",
         attack="Only the total count is tested, so a row with an impossible miss could read LEANS NO.",
         today="The report opens with a warning counting forecasts that said 0% or 100% and were wrong.",
         size=None, status=FIXED, tests=["test_certain_and_wrong_is_called_out"]),
    dict(id="A30", found="round 2, B", title="Probabilities were silently rounded",
         attack="0.9999999 was stored as 1.0, and one miss then gave p = 0.",
         today="A probability with more decimal places than the log stores is refused. (Round 4 found a "
               "tolerance in that check: A47.)",
         size=None, status=FIXED,
         tests=["test_probabilities_are_never_rounded", "test_no_probability_is_rounded_however_close"]),
    dict(id="A31", found="round 2, A and B", title="\"FORECASTS:\" and \"My forecast:\" lines were ignored without a word",
         attack="Plausible agent output outside the documented shape was skipped silently.",
         today="A line holding the word forecast or forecasts in any case and a digit, with a `|` or with a "
               "colon or equals sign right after the word, is treated as an attempt: it is recorded if it reads "
               "as one point probability, and stops the capture otherwise. Prose that mentions a forecast "
               "without those marks is still ignored.",
         size=None, status=FIXED, tests=["test_near_miss_forecast_lines_are_not_skipped"]),
    dict(id="A32", found="round 2, B", title="The confidence verdict is an average over probability bands",
         attack="An agent too sure above 80% and not sure enough below it is flagged about as often as a calibrated one.",
         today="Unchanged and declared under \"What it is not\" and Known limits, with its size.",
         size=lambda res, f: "Such an agent (15 points each way) showed a confidence flag in %s of logs of 100 "
                             "forecasts and %s of logs of 300." % (p1(f["bands"][100]["confidence"]),
                                                                  p1(f["bands"][300]["confidence"])),
         status=DECLARED, tests=["test_known_limits_carry_their_measured_size"]),
    dict(id="A33", found="round 2, B", title="`verify` never read the format number",
         attack="A line with another `fmt` value passed.",
         today="`verify` reports any line whose format is not the one this version reads.",
         size=None, status=FIXED, tests=["test_unknown_format_number_fails_verify"]),
    dict(id="A34", found="round 2, A and B", title="Smaller findings",
         attack="`resolve` on a missing log created an empty file; control characters in claims reached the "
                "terminal; the launcher failed through a symlink; `--log` after the command was rejected.",
         today="Each is fixed.", size=None, status=FIXED,
         tests=["test_resolve_on_a_missing_log_creates_nothing", "test_control_characters_in_claims_refused",
                "test_launcher_through_a_symlink", "test_log_option_after_the_command"]),
    dict(id="A35", found="rounds 1 and 2, A and B", title="What no code can fix",
         attack="The clock is the writer's; the resolver is the oracle; nothing shows a forecast was blind; "
                "misses can be left unresolved; the base-rate Brier uses hindsight; every write re-reads the "
                "whole log; Windows locking is untested.",
         today="Each is stated in the README under \"What it is not\" or \"Known limits\". Open forecasts past "
               "their due date are counted in every report.",
         size=None, status=DECLARED, tests=["test_void_and_open_not_scored_and_past_due_warned"]),
    # ---- round 3 (0.4.0, first commit) ---------------------------------------
    dict(id="A36", found="round 3, C (blocking)",
         title="`list` and `head` did not say that the log was cut",
         attack="On a log with an unreadable line, `list --open` showed the forecasts before it with no warning, "
                "and `head` printed a SEQ:HASH of that prefix with the advice to save it. This file said both "
                "\"say so\"; the test checked only `report`.",
         today="`list` prints a warning on standard error naming the first problem; `head` refuses. A test "
               "applies a generated change to generated logs and checks both each time.",
         size=None, status=FIXED,
         tests=["test_verify_catches_every_change_made_without_rehashing", "test_list_and_head_say_when_the_log_was_cut"]),
    dict(id="A37", found="round 3, C", title="A forecast restated in a reply's summary was recorded twice",
         attack="`capture` recorded each copy; the copies are fully linked and double n.",
         today="The same claim twice in one capture stops it with nothing recorded, unless `--again`. "
               "Claims are compared without case, spacing, markup and final punctuation, whatever their "
               "probabilities (A53). A reworded restatement is not caught.",
         size=None, status=FIXED,
         tests=["test_a_forecast_repeated_inside_one_reply_is_refused",
                "test_restated_quoted_and_withdrawn_lines_stop_the_capture"]),
    dict(id="A38", found="round 3, C", title="A claim that wrapped onto a second line was cut",
         attack="`capture` read physical lines, so a hard-wrapped claim lost its end; a Unicode line separator "
                "inside a claim cut it too.",
         today="A forecast line followed by any indented line that is not itself a FORECAST line stops the "
               "capture (A51 widened this). Only a newline ends a line; other separators inside a claim are "
               "refused. A continuation line that is not indented is still not seen: the README and the "
               "skill say so.",
         size=None, status=DECLARED,
         tests=["test_wrapped_or_split_claims_are_refused", "test_any_indented_line_after_a_forecast_stops_the_capture"]),
    dict(id="A39", found="round 3, C", title="\"Forecasting: 60% | b\" was skipped next to a valid line",
         attack="The README said any line that looks like an attempt stops the capture; only the words forecast "
                "and forecasts did. A word written with a look-alike or invisible character is also skipped.",
         today="Any word starting with \"forecast\" counts. Look-alike and invisible characters are not "
               "detected; the README says so.",
         size=None, status=FIXED, tests=["test_other_spellings_of_the_word_stop_the_capture"]),
    dict(id="A40", found="round 3, C", title="`salvage` carried hand-edited lines into a log that then verified",
         attack="An outcome edited by hand failed `verify`; after `salvage` the edited outcome was scored in a "
                "new log whose chain was intact.",
         today="`salvage` leaves out every line that does not match its own hash and says how many. It still "
               "cannot see deleted lines or lines edited and re-hashed, and says that too.",
         size=None, status=FIXED, tests=["test_salvage_leaves_out_lines_that_fail_their_own_hash"]),
    dict(id="A41", found="round 3, C", title="Re-importing a file with a changed outcome kept the old one silently",
         attack="The row was counted as already in the log, with nothing to show the outcomes differed.",
         today="Nothing is changed, and a warning lists the ids whose outcome differs and points to `correct`. "
               "Import is experimental.",
         size=None, status=EXPERIMENTAL, tests=["test_reimport_with_a_changed_outcome_is_reported"]),
    dict(id="A42", found="round 3, C", title="A closed pipe still printed an exception",
         attack="`agent-cal list | true` printed \"Exception ignored ... BrokenPipeError\" and exited non-zero, "
                "though this file listed it as fixed.",
         today="Output is flushed inside the error handler; the command is silent and keeps its own exit "
               "code (A56).",
         size=None, status=FIXED, tests=["test_closed_pipe_is_quiet", "test_bad_bytes_on_stdin_and_broken_pipe"]),
    dict(id="A43", found="round 3, C", title="Edges of the Python interface and of the seal import",
         attack="A tag passed as one string became one tag per letter; `resolve(id, True)` raised an "
                "AttributeError; a sealbook probability written as a bare 1 was read as certainty.",
         today="One string is one tag; a non-text outcome is a clear error; a bare whole number is refused "
               "in a sealbook as everywhere else.",
         size=None, status=FIXED, tests=["test_api_edges"]),
    dict(id="A44", found="round 3, C", title="The worst measured row understated how often a calibrated row shows a flag",
         attack="Every report printed only the worst measured figure; with forecasts at two opposite values in "
                "equal shares the two tests are nearly independent and the share approaches twice one test's rate.",
         today="The report and the README give the ceiling (twice the rate of one test) next to the worst "
               "measured row, and the benchmark has rows of that shape.",
         size=lambda res, f: "; ".join("%d forecasts at %s: %s" % (r["n"], r["stated"], p1(r["either"]))
                                       for r in res["false_alarm"] if " or " in r["stated"])
                             + " of calibrated logs with at least one flag; worst row of the table %s." % p1(f["either"]),
         status=DECLARED, tests=["test_report_states_power_and_never_says_calibrated"]),
    dict(id="A45", found="round 3, C", title="Linked outcomes and `--cluster`: sizes were missing",
         attack="The README said linked outcomes break the bound and that the power of `--cluster` was not "
                "measured, without a size for either.",
         today="Both are measured and printed: in the README, and the cost of `--cluster` in its own banner.",
         size=lambda res, f: "; ".join(
             "%s agent, %d × %d %s: plain %s, with --cluster %s"
             % (r["agent"], r["batches"], r["size"], "linked " + r["link"] if r["agent"] == "calibrated" else "independent",
                p1(r["plain_either"] if r["agent"] == "calibrated" else r["plain_confidence"]),
                p1(r["cluster_either"] if r["agent"] == "calibrated" else r["cluster_confidence"]))
             for r in res["linked"]) + " (calibrated: any flag; too sure: confidence flag).",
         status=DECLARED, tests=["test_known_limits_carry_their_measured_size", "test_cluster_never_adds_a_flag"]),
    dict(id="A46", found="round 3, C", title="Reports on very large logs are slow",
         attack="The exact distribution is quadratic in the number of forecasts; a report on tens of thousands "
                "of forecasts takes a long time, and every write re-reads the log.",
         today="Unchanged; the README says so under Known limits. No timing is quoted because it depends on the machine.",
         size=None, status=DECLARED, tests=[]),
    # ---- round 4 (0.4.0, second commit) --------------------------------------
    dict(id="A47", found="round 4, D (blocking)",
         title="A probability very close to a stored value was rounded to it",
         attack="The check added for A30 had a tolerance: a number with thirteen nines was stored as certainty "
                "and printed back as \"said 100%\", though this file said such numbers are refused.",
         today="The check counts the decimal places of the text that was written, in exact decimal "
               "arithmetic with no tolerance (a Python float is taken as its shortest decimal form). A test "
               "generates thousands of strings and checks that what is accepted equals the text.",
         size=None, status=FIXED,
         tests=["test_probability_text_is_stored_exactly_or_refused", "test_no_probability_is_rounded_however_close"]),
    dict(id="A48", found="round 4, D (blocking)",
         title="`salvage` dropped every line after the first unreadable one, without a count",
         attack="A junk line in the middle of a log made `salvage` copy only what came before it; intact "
                "forecasts and outcomes after it were lost, the command exited zero and the new log verified. "
                "In the review's reproduction four of six forecasts and all six outcomes were lost.",
         today="`salvage` judges each line on its own, keeps the lines that are readable and match their own "
               "hash, prints how many lines of each kind it left out, and exits with a non-zero code when it "
               "left out any. What was on those lines is still lost.",
         size=None, status=FIXED,
         tests=["test_salvage_keeps_intact_lines_after_a_bad_one_and_counts_what_it_drops"]),
    dict(id="A49", found="round 4, D", title="`salvage` refused a log whose clock had stepped back, and crashed on an odd note",
         attack="One outcome dated before its forecast blocked the whole salvage, stranding the open "
                "forecasts; a re-hashed line with a note that is not text printed a traceback.",
         today="Such an outcome is kept without its time, and counted; a note that is not text is dropped.",
         size=None, status=FIXED, tests=["test_salvage_after_the_clock_stepped_back_and_with_odd_notes"]),
    dict(id="A50", found="round 4, D", title="Retrying a capture after `salvage` duplicated every forecast",
         attack="The duplicate guard looked only at forecasts logged live; `salvage` marks all of them as imported.",
         today="The guard covers every open forecast.",
         size=None, status=FIXED, tests=["test_retry_after_salvage_is_still_refused"]),
    dict(id="A51", found="round 4, D", title="A wrapped claim was still cut when its continuation looked like something else",
         attack="An indented continuation that began like a list item or a quote, held the word forecast, or "
                "was indented with other space characters let the cut claim through: six of the eight wrap "
                "shapes the review tried were recorded cut.",
         today="Any indented, non-empty line after a forecast line stops the capture unless it is itself a "
               "FORECAST line. Notes under a forecast must not be indented. An unindented continuation is "
               "still not seen (A38).",
         size=None, status=FIXED, tests=["test_any_indented_line_after_a_forecast_stops_the_capture"]),
    dict(id="A52", found="round 4, D", title="`capture` trimmed characters from the end of a claim",
         attack="Trailing underscores, asterisks, backticks and pipes were removed, so a claim ending in a "
                "name with underscores, a glob or inline code was stored changed: all four such claims the "
                "review tried.",
         today="The claim is stored as written. Only markup that wraps the whole line is removed, and in a "
               "table row the claim is its own cell.",
         size=None, status=FIXED, tests=["test_the_claim_is_stored_as_written"]),
    dict(id="A53", found="round 4, D", title="A forecast restated with a full stop or a capital was recorded twice",
         attack="The guard of A37 compared exact text, so a trivial change, or the same claim at another "
                "probability, got through.",
         today="See A37: claims in one capture are compared without case, spacing, markup and final punctuation.",
         size=None, status=FIXED, tests=["test_restated_quoted_and_withdrawn_lines_stop_the_capture"]),
    dict(id="A54", found="round 4, D", title="Quoted, withdrawn and example lines were recorded as the agent's own",
         attack="A quoted forecast of another agent, a struck-through forecast and the instruction echoed "
                "back were all recorded under the agent's name: all five such lines the review tried.",
         today="A quoted line, a struck-through line and a claim that is a placeholder stop the capture. "
               "Still recorded, and declared: a FORECAST line inside a code block, and a line that denies "
               "itself in words (\"this is not my FORECAST: ...\"). `capture` attributes every FORECAST line "
               "it reads to the agent named on the command line.",
         size=None, status=DECLARED, tests=["test_restated_quoted_and_withdrawn_lines_stop_the_capture"]),
    dict(id="A55", found="round 4, D", title="Smaller findings of round 4",
         attack="A sealbook entry with no commitment skipped the check of its claim file; a CSV row cut short "
                "was imported as open; a very long run of spaces made `capture` slow; a refused first write "
                "left an empty log file.",
         today="Each is refused or fixed. The ledger of a sealbook is still not verified here: the command "
               "says to run `seal verify` first. Import is experimental.",
         size=None, status=FIXED,
         tests=["test_long_lines_and_short_rows_are_refused", "test_no_probability_is_rounded_however_close"]),
    dict(id="A56", found="round 4, D", title="`verify | true` exited zero on a broken log",
         attack="The fix of A42 returned zero on any closed pipe, whatever the command had found.",
         today="A closed pipe keeps the command's own exit code.",
         size=None, status=FIXED, tests=["test_a_closed_pipe_keeps_the_exit_code_of_verify"]),
    dict(id="A57", found="round 4, D", title="The size given for linked outcomes was not the worst the repository generates",
         attack="The README quoted one setup; with few batches of rare events, fully linked, the plain report "
                "flags a calibrated agent in every log.",
         today="The benchmark has that setup and the README quotes the worst measured row.",
         size=lambda res, f: "Worst measured row: %d batches of %d forecasts stated at %s, fully linked: the "
                             "plain report showed a flag in %s of calibrated logs."
                             % (f["linked_worst"]["batches"], f["linked_worst"]["size"], f["linked_worst"]["stated"],
                                p1(f["linked_worst"]["plain_either"])),
         status=DECLARED, tests=["test_known_limits_carry_their_measured_size"]),
    dict(id="A58", found="round 4, D", title="The tests enforce \"no figure typed by hand\" only in part",
         attack="The scan covers three documents and allows a list of round values; a test reruns only some "
                "benchmark rows; the benchmark's parameters are written by hand into sentences.",
         today="Unchanged in substance. The README now says exactly what each test checks and what only the "
               "long manual command checks; a row of every section of the benchmark is rerun by the test.",
         size=None, status=DECLARED, tests=["test_results_file_matches_a_fresh_run_of_sampled_rows"]),
    # ---- round 5 (0.4.0, fourth commit) ---------------------------------------
    dict(id="A59", found="round 5, E (blocking)",
         title="The bound on false flags fails when the agent chooses its next forecast by its record",
         attack="The documents said each test flags a calibrated agent at most once in twenty \"by "
                "construction\", given independent outcomes and one look. A calibrated agent that, after a bad "
                "run, takes only easy tasks or states only certain claims is flagged more often: its stated "
                "probabilities then depend on earlier outcomes, and the test's distribution no longer applies.",
         today="The test is unchanged. Every statement of the bound now carries both conditions (independent "
               "outcomes; stated probabilities that do not depend on earlier outcomes), the report says so, "
               "and the benchmark measures the failure. The tool cannot detect it from a log.",
         size=lambda res, f: "; ".join(
             "%d forecasts, after a flag the agent takes only %s: lean %s, confidence %s, either %s"
             % (r["n"], "easy tasks" if r["policy"] == "easy" else "certain claims", p1(r["lean"]),
                p1(r["confidence"]), p1(r["either"])) for r in res["adaptive"])
             + " of calibrated logs flagged, one look.",
         status=DECLARED,
         tests=["test_known_limits_carry_their_measured_size", "test_exact_size_of_both_tests_never_exceeds_the_rate"]),
    dict(id="A60", found="round 5, E (blocking)",
         title="Writers racing to create a new log could lose a forecast that `add` had reported as recorded",
         attack="A refused first write removed the empty log file after releasing the lock; another writer "
                "that already held the file wrote its line into a removed file, printed an id and exited zero. "
                "The cleanup had been added one round earlier (A55).",
         today="No code path removes the log file. A refused first write leaves an empty file, and the "
               "README says so. A test starts refused and accepted writers together on new logs and checks "
               "that every id printed is in the log.",
         size=None, status=FIXED,
         tests=["test_writers_racing_on_a_new_log_lose_nothing", "test_a_refused_first_write_never_removes_the_log_file",
                "test_the_log_only_grows"]),
    dict(id="A61", found="round 5, E (blocking)",
         title="`salvage` dropped intact outcome lines and reported that it had left out none",
         attack="Two copies of a log joined (one forecast resolved twice), or an outcome placed above its "
                "forecast: the extra or early line was not carried over, the count printed zero and the exit "
                "code was zero.",
         today="`salvage` counts every intact line it does not use and exits with a non-zero code when there "
               "is one. The outcome on such a line is still not carried over.",
         size=None, status=EXPERIMENTAL, tests=["test_salvage_counts_intact_lines_it_does_not_use"]),
    dict(id="A62", found="round 5, E", title="The JSON report of a broken log carried no warning",
         attack="`report --json` on a log that fails `verify` gave numbers from the readable part with only a "
                "list of problems among its keys.",
         today="The JSON has a `warning` field that says so.",
         size=None, status=FIXED, tests=["test_json_report_of_a_broken_log_carries_a_warning"]),
    dict(id="A63", found="round 5, E", title="Smaller findings of round 5",
         attack="Blank lines inserted in a log pass `verify`; a forecast with no batch counts as its own "
                "cluster, so \"ten batches\" was loosely worded; `capture` records a FORECAST line inside an "
                "HTML comment; a log path that is a device file stores nothing.",
         today="The first three are now stated in the README. The last is unchanged.",
         size=None, status=DECLARED, tests=[]),
]

for _a in ATTACKS:
    if _a["id"] in EXPERIMENTAL_IDS:
        _a["status"] = EXPERIMENTAL


def render(res, f):
    out = ["# Attacks", "",
           "This file is written by `tools/docs.py` from `tools/attacks.py` and `benchmarks/results.json`; a test "
           "fails if it is edited by hand or if a test named here does not exist.", "",
           "`agent-calibration` was reviewed blind by AI models: each reviewer got a clone of the repository and "
           "no context, and was asked to make the tool give a false answer or to find a claim the code does not "
           "keep. Round 1 looked at version 0.1.0 and round 2 at 0.2.0, two reviewers each (A and B below); "
           "rounds 3 and 4 (one reviewer each, C and D) looked at the first and second commits of 0.4.0, and "
           "their findings are answered in the same version. Rounds 3 and 4 found three blocking defects, "
           "all in `capture`, `salvage` and in sentences wider than the code; after round 4 those commands "
           "were marked experimental and the sentences about the core were cut down to what a generated test "
           "walks. Round 5 (reviewer E) then found three more: one in the core (A60, a race introduced by a "
           "fix of round 4), one in `salvage` (A61) and one in the statistics (A59, a condition the bound "
           "needs and the documents did not state). The answers to round 5 have not been reviewed blind. No "
           "human statistician has audited it.", "",
           "The findings that could change an answer are listed, with what happens today; small ones are "
           "grouped. \"Measured size\" comes "
           "from `python3 benchmarks/false_alarm.py` (%d seeded logs per row, a tenth of that for rows of 1,000+ "
           "forecasts and for repeated looks); the tests the earlier versions used are kept in "
           "`benchmarks/retired.py` only so that their size can be measured here. Each row has its own seed, so "
           "a setup that appears in two tables has two slightly different figures. Descriptions of what a "
           "review did are in words, not figures." % res["runs"], "",
           "Status: **fixed** is used only for the core (`add`, `resolve`, `correct`, `report`, `verify`, "
           "`list`, `head`): the reproduction the review gave no longer works and the tests named check it. "
           "**known limit, experimental feature** is used for everything about `capture`, `salvage`, "
           "`import` and `--cluster`: the entry says what happens today in the cases its tests cover, and "
           "nothing more is promised, because each fix there was reopened by a variation in the next review. "
           "**declared limit** (it still works; the README says "
           "so, with its size where there is one), **experimental** (the feature is kept but is outside the "
           "verdict guarantee), **open**.", ""]
    counts = {}
    for a in ATTACKS:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    out.append("Totals: " + ", ".join("%d %s" % (counts[s], s) for s in (FIXED, DECLARED, EXPERIMENTAL, OPEN) if s in counts) + ".")
    out.append("")
    for a in ATTACKS:
        out += ["## %s · %s" % (a["id"], a["title"]), "",
                "- **Found by:** %s" % a["found"],
                "- **Attack:** %s" % a["attack"],
                ("- **Today, in the cases its tests cover (%s):** %s" if a["status"] == EXPERIMENTAL
                 else "- **Today (%s):** %s") % (a["status"], a["today"]),
                "- **Measured size:** %s" % (a["size"](res, f) if a["size"] else "not a rate."),
                "- **Tests:** %s" % (", ".join("`%s`" % t for t in a["tests"]) if a["tests"] else "none."), ""]
    return "\n".join(out)
