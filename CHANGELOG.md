# Changelog

Measured sizes of every defect named below are in [ATTACKS.md](ATTACKS.md), written from `benchmarks/results.json`.

## 0.4.0 — 2026-11-26

A design pass after two rounds of outside reviews: say less, and prove what is said.

- **No verdict reads as "calibrated".** "no clear lean" and "no clear over- or underconfidence" are now "no flag at this sample size", and the report prints the measured power of both tests under the first table, with what is not tested at all.
- **No figure is typed by hand.** `benchmarks/false_alarm.py --write` saves `benchmarks/results.json`; `tools/docs.py` copies it into README, SKILL, this file, ATTACKS.md and the report's own text; tests fail when they differ (`test_generated_blocks_match_the_scripts`, `test_results_file_matches_a_fresh_run_of_sampled_rows`, `test_no_hand_typed_numbers`). The worst measured row is quoted, not a range.
- **`--cluster` and `import` are experimental, outside the verdict guarantee,** and say so in their output. `--cluster` keeps the larger of two exact p-values, so it can remove a flag and never adds one (`test_cluster_never_adds_a_flag`).
- **`capture`** stops on any line that holds the word forecast or forecasts, a digit and a `|` and cannot be read as one point probability ("FORECASTS: 30% | x" used to be skipped); a seeded fuzz test checks what is recorded (`test_capture_records_only_what_the_line_states`).
- New warnings and refusals: forecasts that said 0% or 100% and were wrong are counted at the top of the report; a probability with more decimal places than the log stores is refused instead of rounded; digits from other scripts are refused; `verify` reports a line with an unknown format number.
- **ATTACKS.md** lists every attack of the reviews with its status, measured size and tests. `benchmarks/retired.py` keeps the tests of earlier versions only to measure them.
- The README opens with "What it is / What it is not / Known limits".
- After a third outside review of this version (ATTACKS.md, A36 on): `list` warns and `head` refuses on a log that fails `verify`; `capture` refuses a forecast repeated in one reply, a claim that wraps onto the next line, and any word starting with "forecast" it cannot read; `salvage` leaves out lines that fail their own hash; `import` warns when a row's outcome differs from the log; a closed pipe is silent; the report gives the ceiling for "at least one flag" next to the worst measured row, and the measured cost of `--cluster`.
- After a fourth outside review (ATTACKS.md, A47 on), which found two blocking defects: a probability is checked with exact decimal arithmetic, so nothing close to a stored value is rounded to it; `salvage` judges each line on its own, keeps intact lines after a broken one, and prints what it left out. Also: `capture` stores the claim as written, and stops on any indented line after a forecast, on a restated claim, and on quoted, struck-through and placeholder lines; the duplicate guard covers salvaged logs; a seal without a commitment and a CSV row cut short are refused; a closed pipe keeps the command's exit code. 
- **Less surface.** After two rounds in which every blocking finding was in `capture` or `salvage`, the core of this version is `add`, `resolve`, `correct`, `report`, `verify`, `list` and `head`. `capture`, `salvage`, `import` and `report --cluster` are experimental: they print "EXPERIMENTAL" when they run, the README describes only what they do in their tested cases, and ATTACKS.md lists their entries as known limits, not as fixed. None was removed. `salvage` now exits with code 3 when it leaves any line out. The skill no longer tells an agent to run `salvage` when `verify` fails: it tells it to stop and tell the user, and to record forecasts with `add`.
- After a fifth outside review (ATTACKS.md, A59 on), which found three blocking defects: the bound on false flags is now stated with its second condition (stated probabilities that do not depend on earlier outcomes) and the benchmark measures what happens without it; the log file is never removed, which closes a race that could lose a forecast when several writers created a new log (the removal had been added after the fourth review); `salvage` counts intact lines it does not use; the JSON report carries a `warning` on a broken log. These changes have not been reviewed blind.
- **Generated tests for every universal sentence** about the core (`tests/test_core_claims.py`): the false-flag rate computed exactly for generated probability sets, every verdict cell, probability text, the log only growing, `verify` against generated changes, and the report's counts.
<!-- gen:changelog -->
- Measured in this version (worst rows of `benchmarks/results.json`): one test on calibrated, independent forecasts 5.0%; at least one of a row's two tests 8.4%; TOO SURE against the textbook too-sure agent fired in 18% of logs of 30 forecasts, 53% of 100 and 95% of 300.
<!-- /gen:changelog -->

## 0.3.0 — 2026-11-26

After a second round of outside reviews.

- **Exact at any size.** Above 2,000 forecasts the test used to switch to a plain normal approximation that went over the stated rate with rare events. It is now the exact Poisson-binomial distribution at every size, with negligible tail mass trimmed for speed.
- **`--cluster` is exact under its own worst case.** It used a normal approximation with a worst-case variance, which flagged calibrated agents too often with few, fully linked batches. It now uses the exact distribution when every batch is decided by one draw, takes the larger p-value of that and the independent test, and gives no verdict with fewer than 10 batches.
- **A lean flag next to TOO SURE now says so:** too-sure agents trip the lean test without any lean.
- **Torn or junk lines** no longer make a log unreadable: `report`, `list` and `head` use the readable part, `verify` lists the problem, writes stay refused. New `agent-cal salvage --to NEW` copies the readable forecasts (open ones included) into a new log, marked as imported.
- **New `agent-cal correct ID OUTCOME --note WHY`:** a wrong outcome is replaced by an entry appended to the chain; the first outcome stays, and the report counts corrections.
- **No silent duplicates:** `add` and `capture` refuse a forecast identical to one still open (same agent, text and probability) unless `--again`.
- **`capture` records only point probabilities:** a sign or comparison before the number and two FORECASTs on one line are refused; in a table row the claim is its own cell. Control characters and invalid UTF-8 are refused.
- **`import` loses nothing:** identical rows in one file are all kept; a row matching an open imported forecast records its outcome; the summary says what was new, what was resolved and what was already there. Quoted newlines, repeated columns and future `resolved_at` are refused; the delimiter is read from the header. `import --seal` checks each claim file against its seal commitment.
- The benchmark now also covers `--cluster`, large logs, the textbook over/under-confidence model (log-odds slope), and reading the report after every resolution.
- The README quotes the whole demo report; a doubled percent sign in the report is gone; the Cox citation is removed, since the slope test it introduced is not implemented.
- `--log` errors, a broken pipe, a symlinked launcher and an old Python now give clear messages; `.gitattributes` keeps logs LF.

## 0.2.0 — 2026-11-25

After an outside review.

- **Verdict: exact test instead of Student t.** The t test estimated its variance from the sample. For probabilities far from 50% that variance collapses, so calibrated agents were flagged far too often, and a row of certain misses could get no verdict. The verdict now uses the exact Poisson-binomial distribution implied by the stated probabilities (two-sided).
- **Two verdicts, named for what they measure.** OVERCONFIDENT / UNDERCONFIDENT tested only whether the claims, as worded, came true as often as said, so a 90%-or-10% agent on coin flips got "no clear bias", and "tests fail: 10%" and "tests pass: 90%" got opposite labels. Now: **lean, as worded** ("LEANS YES / LEANS NO") and **confidence**, which folds each forecast to the side the agent favoured and does not depend on wording ("TOO SURE / NOT SURE ENOUGH", with the "sure" and "right" percentages). Forecasts of exactly 50% are left out of the confidence test.
- The demo gains a fourth made-up agent built to be too sure.
- `examples/seal-sample/`: a sealbook written by the `seal` tool itself, so the `import --seal` claim is checked by a test in this repo.
- **`--cluster`** keeps bias per forecast.
- `--log` is accepted before or after the command name. The skill says to void a mistaken forecast, never delete or recreate a log.
- **Parallel writers:** writes take an exclusive file lock.
- **`capture`** reads FORECAST lines in numbered lists, headings, backticks, bullets and tables; any FORECAST line it cannot read stops the capture with nothing written. All writes (capture, imports) are all-or-nothing.
- **`head` and `verify --head`:** the README now says exactly what `verify` catches and what it does not (cut tail, full rewrite), and how a saved head catches those.
- `add` and `resolve` refuse to write to a log that fails `verify`; malformed log lines, bad due dates, CSV rows with extra fields, broken sealbooks, a missing `--out` folder, an unreadable log and a reply with no FORECAST line give errors, not tracebacks.
- `import --seal` checks `visibility`, accepts tags given as one string, and writes nothing if any record is bad.
- Imports skip forecasts already imported and refuse a `said_at` in the future.
- A bare whole number is refused as a probability; underscores, exponents and thousands separators too.
- The demo log regenerates byte for byte (seeded ids).
- `verify` no longer fails an honest log when the clock steps back.

## 0.1.0 — 2026-11-25

First version (not published).
