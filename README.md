# agent-calibration

**Your agents say "40%". How often does it actually happen?**

`agent-calibration` keeps a log of the probabilities your AI agents give *before* an outcome is known ("the test suite passes after this patch: 40%"), lets you resolve each one afterwards (yes, no or void), and shows, per agent and per model, how often the claims came true compared with what was said.

It is a **Claude Code skill** and a small **Python command line tool**, `agent-cal`. Python 3.9+, standard library only. It does not use the network at run time (`pip install .` downloads the build tool, `setuptools`; running from a clone needs nothing).

This repository was reviewed blind by AI models, not audited by a human statistician. The attacks those reviews found, what happens today, their measured size and the tests that cover them are listed in [ATTACKS.md](ATTACKS.md). Three of those reviews found blocking defects. Most were in `capture` and `salvage`, which are now marked experimental; what this README states without reservation is limited to the core. The latest review still found three: a race that lost a forecast when several writers created a new log at once (fixed), a miscount in `salvage` (fixed), and a condition missing from the bound on false flags (now stated, with its size). Those last changes have not been reviewed blind.

## What it is

The core of this version is five things: `add`, `resolve` (and `correct`), `report`, `verify`, and `list` / `head`. Every "always", "never" and "any" in this README is about the core, and each one is walked by a test with generated inputs in [`tests/test_core_claims.py`](tests/test_core_claims.py). Everything else (`capture`, `salvage`, `import`, `report --cluster`) is experimental and promises nothing beyond the simple cases its tests cover: see [Experimental](#experimental-nothing-promised-beyond-the-tested-cases).

- **A log of yes/no forecasts with who said them.** `agent-cal add` records a probability, a claim, an `--agent` and optionally a `--model`, a `--due` date, `--tag`s and a `--batch`; `resolve` records yes, no or void; `correct` replaces a wrong outcome by appending a correction with a note. The file only grows: no command of the core rewrites, deletes or reorders a line, and a forecast identical to one still open (same agent, text and probability) is refused unless `--again`. Each write takes an exclusive file lock, so several agents can record into one log at once. *Tests:* `test_the_log_only_grows`, `test_parallel_processes_keep_the_chain`.
- **The probability is stored as written, or refused.** A decimal with a point (`0.4`, `1.0`) or a percentage with the sign (`40%`); `0,4` also works. A bare whole number (`40`, `1`) is refused, and so is a number with more decimal places than the log stores, checked on the digits of the text with no tolerance. *Test:* `test_probability_text_is_stored_exactly_or_refused`.
- **Two tests that can find a defect, and nothing that certifies its absence.** If every stated probability were right, the number of claims that came true would follow a Poisson-binomial distribution. The tool computes that distribution (exactly, apart from tail mass too small to matter, which it trims) and takes twice the smaller tail as a two-sided p-value. Each test gives a row one of three answers:
  - a **flag** (p below 5%): **LEANS YES / LEANS NO** on the claims as worded, **TOO SURE / NOT SURE ENOUGH** after folding each forecast to the side the agent favoured (40% that X happens is 60% that it does not);
  - **no flag at this sample size**: the test did not fire. This is not a finding of calibration, and the report prints the measured power next to it;
  - **too few to tell**: fewer than 10 forecasts.

  *Tests:* `test_every_cell_is_one_of_the_three_answers`, `test_exact_p_value_by_hand`, `test_confidence_does_not_depend_on_wording`, `test_rewording_never_changes_the_confidence_cell`.
- **A bound on false flags, under two conditions.** With independent outcomes, and stated probabilities that do not depend on how earlier forecasts turned out, each test flags a calibrated agent at most 5% of the time, at any number of forecasts. A test computes that rate exactly, without sampling, for generated sets of stated probabilities fixed in advance. When either condition fails the bound fails too, by the amounts under Known limits; the simulated rates are in [How often the verdicts fire](#how-often-the-verdicts-fire). *Tests:* `test_exact_size_of_both_tests_never_exceeds_the_rate`, `test_false_alarm_rate_is_at_most_5_percent`, `test_large_logs_stay_exact`.
- **Plain calibration arithmetic** on forecasts resolved yes or no: the Brier score in the usual binary form ([Brier 1950](https://doi.org/10.1175/1520-0493(1950)078%3C0001:VOFEIT%3E2.0.CO;2) defined a two-class version with twice the range) next to the Brier of always saying that row's final hit rate; the bias, mean of (probability − outcome); and a reliability table with Wilson ranges ([Wilson 1927](https://doi.org/10.1080/01621459.1927.10502953)). Per agent, per model, per tag, per batch or per source. *Tests:* `test_brier_by_hand`, `test_reliability_bins`, `test_wilson_known_value`, `test_groups_by_agent_model_tag_batch_source`.
- **A visible count of what the verdicts do not show:** forecasts not scored (void, still open, open past their due date), and forecasts that said 0% or 100% and turned out wrong. *Test:* `test_the_report_counts_what_it_does_not_score`.
- **A hash chain that catches careless edits.** `verify` fails on a line edited, deleted, inserted or moved without recomputing the hashes after it, and on a line that is not readable (blank lines are ignored). On a log that fails `verify`, `report` opens with a warning, `list` warns, `head` refuses, and `add`, `resolve` and `correct` write nothing. It does not catch lines cut from the end, or an edit followed by recomputing the later hashes (see "Not a clock or a notary"). *Tests:* `test_verify_catches_every_change_made_without_rehashing`, `test_tail_cut_needs_a_saved_head`, `test_rechained_edit_passes_verify_and_fails_a_saved_head`.
- **One-line errors instead of tracebacks** for the bad inputs listed in the tests; inputs nobody tried may still crash. *Tests:* `test_errors_have_no_traceback`, `test_refused_forms`, `test_edge_inputs_give_clear_errors`, `test_malformed_lines_give_errors_not_tracebacks`, `test_file_system_errors_are_clear`.

## What it is not

- **Not proof of calibration.** No output of this tool says an agent is calibrated. "No flag at this sample size" means two tests of the total count did not fire.
- **Not a slope or reliability test.** It tests the total number of hits, raw and folded. It does not fit a calibration slope and does not test each probability band; an agent too sure above 80% and not sure enough below it averages out (measured under Known limits).
- **Not a judge of any model in general.** A report describes *these* agents, with *these* prompts, on *these* tasks. The demo below uses made-up agents on made-up models.
- **Not a clock or a notary.** Times come from the computer that wrote the log. `agent-cal verify` catches lines edited, deleted, inserted or moved **without recomputing the hashes after them**. It does **not** catch lines cut from the end, or an edit followed by recomputing the later hashes, which takes a few lines of script. For those, save the output of `agent-cal head` somewhere the writers cannot change; `verify --head SEQ:HASH` then fails if that entry is gone or changed. *Tests:* class `TestTamper`, `test_rechained_edit_passes_verify_and_fails_a_saved_head`.
- **Not a check that a forecast was blind.** The tool cannot know whether the agent could already see the outcome.
- **Not an oracle.** Whoever resolves a forecast types the outcome; `--note` should say how they know.
- **Not for continuous estimates.** Only yes/no claims are scored.
- **Not advice,** and not a correction formula: the "came true N times as often as stated" line describes the log.

## Known limits

Every rate below is copied from [`benchmarks/results.json`](benchmarks/results.json) by [`tools/docs.py`](tools/docs.py); see [Where the numbers come from](#where-the-numbers-come-from).

<!-- gen:limits -->
- **"No flag" is weak evidence.** Under 10 forecasts there is no verdict; under 30 the report says to treat every number as rough. Against the textbook too-sure agent (true log-odds = 0.5 × stated log-odds, stated 5–95%), TOO SURE fired in 18% of logs of 30 forecasts, 53% of 100 and 95% of 300. The lean test fired on that agent in 6% of logs of 30 forecasts, 7% of 100 and 8% of 300. Against a milder distortion (0.7 ×), TOO SURE fired in 8% of logs of 30 forecasts, 21% of 100 and 53% of 300. An agent whose claims come true at half the stated chance (stated 25–60%) was flagged by the lean test in 64% of logs of 30 forecasts and by the confidence test in 5%.
- **Two tests per row, so more than 5% of calibrated rows show a flag.** Each test alone stays at or under 5% when both conditions of the bound hold; its worst measured row was 5.0% (1000 forecasts stated at 10% or 90%). At least one of the two can fire in up to 10% of calibrated rows; in the worst row measured here it fired in 8.4% (300 forecasts stated at 5–95%).
- **Errors that cancel across probability bands are invisible.** An agent too sure above 80% and not sure enough below it, by 15 points each way, showed a confidence flag in 6.5% of logs of 100 forecasts and 6.4% of logs of 300: about what a calibrated agent shows. Only the reliability table can show it.
- **Linked outcomes break the bound.** The tests assume independent outcomes. The same question asked several times, or several results of one run, make flags easier to get, and the tool cannot detect that. Measured on calibrated agents: with 5 batches of 10 forecasts, fully linked, the plain report showed at least one flag in 100.0% of logs. `--cluster batch` is an experimental answer (below) and costs most of the power: on a textbook too-sure agent with 300 forecasts in 30 batches, TOO SURE fired in 8% of logs with it and 95% without.
- **Choosing what to forecast in the light of the record breaks the bound.** The 5% is proven for stated probabilities that do not depend on earlier outcomes. A calibrated agent that changes what it takes on after a bad run is flagged more often, even with one look at a size chosen in advance. Measured at 100 forecasts, on agents that state 5–95% until their record shows a flag: one that then takes only easy tasks (stated 97%, true 97%) was flagged by the lean test in 5.4% of logs and by the confidence test in 6.2%; one that then states only certain claims (100%, always true) in 18.2% and 14.4%. The tool cannot see this from the log.
- **Looking again and again breaks the bound.** The 5% holds for one look at a size chosen in advance. Measured: looking every resolution up to 50 forecasts, the lean test fired at least once in 13% of calibrated logs and the confidence test in 13%; looking every resolution up to 100 forecasts, the lean test fired at least once in 17% of calibrated logs and the confidence test in 21%; looking every 10 resolutions up to 300 forecasts, the lean test fired at least once in 20% of calibrated logs and the confidence test in 23%. Decide in advance when to look.
- **A lean flag next to TOO SURE says nothing about direction.** On an agent built to be too extreme with no lean at all, the lean test fired in 18% of logs of 30 forecasts and 22% of logs of 100. The label then carries a caveat.
<!-- /gen:limits -->
- **The base-rate baseline uses hindsight.** "Brier, base rate" is the score of always saying the final hit rate of that row, which nobody knew in advance.
- **Selective resolution.** If misses are left unresolved or voided, the score looks better than it is. Past-due open forecasts are reported; forecasts with no `--due` date that are never resolved are counted as open but not flagged.
- **A broken log stays broken.** Once `verify` fails, the log takes no more writes. The core has no repair: a person has to look at the file. `salvage` (experimental) can copy the intact lines into a new log.
- **A refused first write leaves an empty log file.** The file is not removed, because another writer may already hold it.
- **One log per path.** The default log is `./agent-calibration.jsonl` in the current folder; agents working in different folders need the same absolute `--log` or `$AGENT_CAL_LOG`. Each write re-reads and re-verifies the whole log, and the report computes an exact distribution for every row, so both get slow on logs of many thousands of forecasts.
- **Windows is untested.** The lock uses `msvcrt.locking` there; no test has run on Windows.
- **Not public yet.** The clone and plugin commands below need the repository to be published. `seal`, the sibling tool that `import --seal` reads, is not public either.

## Experimental: nothing promised beyond the tested cases

Almost every false answer the blind reviews found was in these four commands, and each time one was fixed the next review reopened it with a small variation ([ATTACKS.md](ATTACKS.md)). They stay in this version because they are useful, but they are not part of what this README vouches for. Each one prints "EXPERIMENTAL" on standard error when it runs, and the report says so in its text and in its JSON (*test:* `test_experimental_commands_say_so`). For each, this is what it does in the simple case its tests cover; outside that case, check its output by hand.

- **`capture FILE --agent NAME`** reads lines of the form `FORECAST: 30% | <claim>` from a reply and records them in one write. *Tested case:* one forecast per line, each on a single unwrapped line, written once, in plain text or a simple list, heading, backtick span or table row. It stops and records nothing on the malformed lines its tests list (a sign or comparison before the number, two forecasts on one line, a repeated claim, a quoted or struck-through line, an indented line after a forecast). *Known to go wrong:* a claim that continues on an unindented line is cut; a forecast inside a code block or an HTML comment, or one the agent takes back in words, is recorded; a word spelled with look-alike characters is skipped in silence; every line it reads is attributed to `--agent`, whoever wrote it. Compare what it prints with the reply, or use `add` for each forecast. *Tests:* class `TestCapture`, `test_capture_records_only_what_the_line_states`.
- **`salvage --to NEW`** copies, from a log that fails `verify`, the forecasts and outcomes whose lines are readable and match their own hash into a new log, marked as imported and with new ids. It prints how many lines it left out and, in the cases tested, exits with code 3 when it left out any. *Tested case:* a torn or junk line, or a hand-edited line, in a small log. *Known to go wrong:* it cannot tell that lines were deleted, or edited and re-hashed; what was on a line it leaves out is lost, including intact lines that conflict with an earlier one or come out of order (it counts them); the old ids no longer work; the count of corrections is dropped. A person should compare the new log with the old file before using it. *Tests:* class `TestRepairs`, `test_salvage_keeps_intact_lines_after_a_bad_one_and_counts_what_it_drops`.
- **`import --csv` and `import --seal`** bring in forecasts this tool did not see being written. They are marked `source=import`, the report says how many are scored, and `report --live-only` leaves them out. *Tested case:* a small, well-formed CSV or the sample sealbook in `examples/seal-sample/`. *Known to go wrong:* rows are matched to earlier imports by a guess (agent, time, text and probability) and are not matched against forecasts logged live, so importing those doubles them; a changed outcome is only warned about; a sealbook's ledger is not verified (run `seal verify` first), and `seal` is not public. *Tests:* class `TestImport`, `test_report_marks_imports_as_experimental`.
- **`report --cluster batch`** tests each row twice, once with independent forecasts and once with every batch decided by a single draw, and keeps the larger p-value, so it can remove a flag and does not add one in any case its test generates. No verdict under 10 clusters (a forecast with no batch counts as its own cluster). *Tested case:* the two extremes (independent, fully linked) and the few points between them in the tables below. *Known to go wrong:* it removes most true flags too (Known limits), so "no flag" under `--cluster` says very little, and for dependence of other shapes nothing is proven. *Tests:* `test_cluster_never_adds_a_flag`, `test_clustered_false_alarms_in_the_reviewers_setups`, `test_cluster_verdict_needs_ten_clusters`.

## Install

Run it straight from a clone, with nothing installed:

```bash
git clone https://github.com/arturoabreuhd/agent-calibration
cd agent-calibration
python3 -m agent_calibration --help
```

Or install the `agent-cal` command into a virtual environment:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install .
agent-cal --version
```

### As a Claude Code plugin

```
/plugin marketplace add arturoabreuhd/agent-calibration
/plugin install agent-calibration@agent-calibration
```

Then ask Claude things like "have each subagent give a probability before it runs, and log it", or "are my agents overconfident?". The skill tells Claude when not to use it. See [`skills/agent-calibration/SKILL.md`](skills/agent-calibration/SKILL.md).

## Quick start

```bash
# 1. Before the run: record what each agent expects
ID=$(agent-cal add 40% "all tests in tests/ pass on the first run after the patch" \
       --agent explorer --model model-A --quiet)
agent-cal add 15% "the linter reports no new warnings after the patch" --agent reviewer --model model-B

# 2. After the run: resolve each one (agent-cal list --open shows every id)
agent-cal resolve "$ID" yes --note "pytest: 214 passed"
agent-cal list --open

# 3. At points you decided in advance: the report
agent-cal report                   # overall, by agent, by model, reliability
agent-cal verify
agent-cal head                     # SEQ:HASH to save outside the log
agent-cal correct "$ID" no --note "the CI page was for another commit"   # fix a wrong outcome
```

The log is `./agent-calibration.jsonl` unless you pass `--log PATH` (before or after the command name) or set `$AGENT_CAL_LOG`.

To get forecasts from subagents, add this to their instructions, then record each line with `add` (or with the experimental `capture`, checking what it prints):

```
Before you run anything, state your probability for each yes/no outcome you
expect, one per line, exactly as:
FORECAST: <probability, e.g. 30%> | <claim a stranger could check>
```

## Example with real output

[`examples/make_example.py`](examples/make_example.py) writes [`examples/demo-log.jsonl`](examples/demo-log.jsonl): **made-up** forecasts from four made-up agents. Outcomes and ids come from fixed seeds, so the file regenerates byte for byte. `explorer` was built to lean toward "yes", `oracle` to be too sure, `reviewer` and `planner` to be calibrated. Forecasts carry batch labels of three, but every outcome is drawn on its own.

```bash
python3 examples/make_example.py
python3 -m agent_calibration --log examples/demo-log.jsonl report
```

The block below is the whole report, pasted by `tools/docs.py`; a test fails if it differs from a fresh run (`test_generated_blocks_match_the_scripts`).

<!-- gen:demo -->
Log: `examples/demo-log.jsonl` · 180 forecasts: 180 resolved yes/no, 0 void, 0 still open (0 past their due date).
Logged live: 180 · imported: 0.

#### Overall

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| all | 180 | 45% | 38% (69) | 0.207 | 0.236 | +0.07 | LEANS YES: came true less often than said (p 0.040; the row is also TOO SURE, which can trip this test without any lean) | TOO SURE (sure 75%, right 68%, p 0.025) |

Each row is tested twice (lean and confidence). With independent outcomes, and forecasts that were not chosen in the light of earlier outcomes, each test flags a calibrated row at most 5% of the time. The two together flag more, up to 10% of calibrated rows; in the worst row measured here, 8.4% of calibrated logs showed at least one flag.

"no flag at this sample size" is not "calibrated": it means these two tests did not fire. Measured on simulated logs of a textbook too-sure agent (true log-odds = 0.5 × stated log-odds, stated 5–95%), the confidence test fired in 18% of logs of 30 forecasts, 53% of 100 and 95% of 300; the lean test in 6% of logs of 30 forecasts, 7% of 100 and 8% of 300. Not tested at all: the calibration slope, each probability band on its own, links between outcomes, and whether each forecast was made before its outcome could be seen.

In this log, claims came true 0.85 times as often as their stated probability (45% said, 38% happened).

#### By agent

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| explorer | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | LEANS YES: came true less often than said (p 0.004) | no flag at this sample size (sure 62%, right 49%, p 0.110) |
| oracle | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no flag at this sample size (p 0.161) | TOO SURE (sure 87%, right 69%, p 0.002) |
| planner | 45 | 69% | 71% (32) | 0.197 | 0.205 | -0.02 | no flag at this sample size (p 0.860) | no flag at this sample size (sure 70%, right 72%, p 0.857) |
| reviewer | 45 | 17% | 18% (8) | 0.142 | 0.146 | -0.01 | no flag at this sample size (p 1.000) | no flag at this sample size (sure 83%, right 82%, p 1.000) |

4 rows here have verdicts, 8 tests in all. Each flags a calibrated row at most 5% of the time, so on average up to 0.40 flags here could come from chance alone. "no flag at this sample size" is not "calibrated" (see the line under the first table).

#### By model

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| model-A | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | LEANS YES: came true less often than said (p 0.004) | no flag at this sample size (sure 62%, right 49%, p 0.110) |
| model-B | 45 | 17% | 18% (8) | 0.142 | 0.146 | -0.01 | no flag at this sample size (p 1.000) | no flag at this sample size (sure 83%, right 82%, p 1.000) |
| model-C | 45 | 69% | 71% (32) | 0.197 | 0.205 | -0.02 | no flag at this sample size (p 0.860) | no flag at this sample size (sure 70%, right 72%, p 0.857) |
| model-D | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no flag at this sample size (p 0.161) | TOO SURE (sure 87%, right 69%, p 0.002) |

4 rows here have verdicts, 8 tests in all. Each flags a calibrated row at most 5% of the time, so on average up to 0.40 flags here could come from chance alone. "no flag at this sample size" is not "calibrated" (see the line under the first table).

#### Reliability (all resolved forecasts)

Bins include their lower edge, not their upper one (20% falls in 20%–40%).

| said | n | said (mean) | happened | 95% range of happened |
|---|---|---|---|---|
| 0%–20% | 46 | 13% | 17% (8) | 9%–31% |
| 20%–40% | 43 | 28% | 28% (12) | 17%–43% |
| 40%–60% | 35 | 52% | 26% (9) | 14%–42% |
| 60%–80% | 20 | 69% | 75% (15) | 53%–89% |
| 80%–100% | 36 | 86% | 69% (25) | 53%–82% |

#### How to read this

- **said**: the average probability given before the outcome. **happened**: how often the claims came true.
- **Brier**: mean squared gap between probability and outcome (the usual 0-1 binary form; 0 is perfect). **Brier, base rate**: the score of always saying that row's final hit rate. It uses a rate nobody knew in advance, so it is a demanding baseline; a Brier above it means the probabilities did worse than one fixed number would have.
- **bias**: average of (probability − outcome). Positive: claims came true less often than said.
- **lean, as worded**: an exact two-sided test of whether the claims came true as often, in total, as the probabilities said. LEANS YES: less often. LEANS NO: more often. It depends on wording: "tests pass: 90%" and "tests fail: 10%" lean opposite ways. No verdict under 10.
- **confidence**: the same test after folding each forecast to the side the agent favoured (40% that X happens = 60% that it does not). **sure**: average confidence in the favoured side; **right**: how often that side happened. TOO SURE means too extreme (overconfident); it does not depend on wording.
- **no flag at this sample size**: the test did not fire. It is not a finding of calibration; read the reliability table.
- The tests assume forecasts whose outcomes are not linked, and an agent that did not choose what to forecast next by looking at how its record stood. Linked outcomes (the same question asked twice, several results of one run), and switching to safer claims after a bad run, make flags easier to get than the stated rate.

#### The same two flagged agents with `--cluster batch` (experimental)

The batches here are not really linked, so this shows what `--cluster` costs: both flags go.

> **Experimental, outside the verdict guarantee:** `--cluster batch`. Each p-value is the larger of the exact test with independent forecasts and with each `batch` decided by one draw, so --cluster can remove a flag and never adds one; no verdict under 10 clusters. The 5% bound is proven for the lean test in those two cases and measured elsewhere. --cluster also removes most true flags: on a textbook too-sure agent with 300 forecasts in 30 batches, TOO SURE fired in 8% of simulated logs with --cluster and 95% without. Bias and every other column are still per forecast.

```
| explorer | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | no flag at this sample size (p 0.077) | no flag at this sample size (sure 62%, right 49%, p 0.331) |
| oracle | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no flag at this sample size (p 0.313) | no flag at this sample size (sure 87%, right 69%, p 0.060) |
```
<!-- /gen:demo -->

## How often the verdicts fire

<!-- gen:rates -->
From `python3 benchmarks/false_alarm.py` (seeded; 5000 simulated logs per row, a tenth of that for rows of 1,000+ forecasts and for repeated looks; stated probabilities drawn uniformly in the range, or each one of two values where the row says "or"). Rows are seeded separately, so the same setup measured in two tables gives slightly different figures. The script takes a long time.

**False flags, independent forecasts** (agents calibrated by construction; "either" = at least one of the two flags):

| n | stated probabilities | logs | lean | confidence | either |
|---|---|---|---|---|---|
| 10 | 5% | 5000 | 1.1% | 1.1% | 1.1% |
| 10 | 5–15% | 5000 | 1.2% | 1.2% | 1.2% |
| 10 | 5–95% | 5000 | 2.3% | 1.7% | 3.8% |
| 30 | 1–10% | 5000 | 1.7% | 1.7% | 1.7% |
| 30 | 5–30% | 5000 | 3.1% | 3.1% | 3.1% |
| 30 | 25–60% | 5000 | 3.0% | 3.2% | 5.9% |
| 30 | 50–90% | 5000 | 3.5% | 3.5% | 3.5% |
| 30 | 85–99% | 5000 | 1.4% | 1.4% | 1.4% |
| 30 | 5–95% | 5000 | 3.1% | 3.2% | 6.1% |
| 100 | 5–95% | 5000 | 3.7% | 4.1% | 7.7% |
| 300 | 5–95% | 5000 | 4.2% | 4.4% | 8.4% |
| 2001 | 0.2% | 500 | 4.2% | 4.2% | 4.2% |
| 3000 | 0.3% | 500 | 4.2% | 4.2% | 4.2% |
| 300 | 10% or 90% | 5000 | 3.6% | 3.5% | 7.0% |
| 1000 | 10% or 90% | 500 | 3.0% | 5.0% | 7.4% |

**Experimental `--cluster batch`, calibrated agents with linked batches** ("full": each batch decided by one draw; "half": each forecast uses its batch's draw half of the time; "p below 5%" measures the test itself, "flagged" is what the report prints, which gives no verdict under 10 batches):

| batches × size | stated | link | lean: p below 5% | confidence: p below 5% | lean flagged | confidence flagged |
|---|---|---|---|---|---|---|
| 4 × 10 | 30% | full | 0.8% | 0.8% | no verdict | no verdict |
| 5 × 10 | 10% | full | 0.8% | 0.8% | no verdict | no verdict |
| 10 × 3 | 30% | full | 1.0% | 1.0% | 1.0% | 1.0% |
| 4 × 10 | 70% | full | 0.9% | 0.9% | no verdict | no verdict |
| 30 × 10 | 70% | full | 2.7% | 2.7% | 2.7% | 2.7% |
| 100 × 3 | 30% | full | 3.8% | 3.8% | 3.8% | 3.8% |
| 10 × 3 | 30% | half | 0.2% | 0.2% | 0.2% | 0.2% |
| 30 × 10 | 70% | half | 0.1% | 0.1% | 0.1% | 0.1% |
| 2 × 5 | 5% | full | 0.1% | 0.1% | no verdict | no verdict |
| 20 × 3 | 5% | full | 1.6% | 1.6% | 1.6% | 1.6% |

**Linked outcomes, plain report and `--cluster batch` on the same logs** ("calibrated": share of logs with at least one false flag; "too sure": the textbook too-sure agent with independent outcomes filed in batches, share of logs with a confidence flag):

| agent | batches × size | stated | link | logs | plain report | with --cluster |
|---|---|---|---|---|---|---|
| calibrated | 10 × 3 | 30% | full | 5000 | 30.2% | 0.9% |
| calibrated | 30 × 10 | 70% | half | 5000 | 27.1% | 0.0% |
| calibrated | 30 × 10 | 70% | full | 5000 | 56.8% | 2.6% |
| too sure | 10 × 3 | 5–95% | none | 5000 | 19.6% | 3.1% |
| too sure | 30 × 10 | 5–95% | none | 5000 | 95.1% | 8.1% |
| too sure | 100 × 3 | 5–95% | none | 5000 | 94.7% | 74.3% |
| calibrated | 5 × 10 | 10% | full | 5000 | 100.0% | 0.0% |
| calibrated | 4 × 10 | 30% | full | 5000 | 59.0% | 0.0% |

**A calibrated agent that chooses its next forecast by its record** (states 5–95% until its record shows a flag, then only "easy" tasks stated and true at 97%, or only "certain" claims at 100%; one look at n):

| n | after a flag the agent takes | logs | lean | confidence | either |
|---|---|---|---|---|---|
| 100 | easy | 500 | 5.4% | 6.2% | 11.4% |
| 100 | certain | 500 | 18.2% | 14.4% | 32.6% |

**Looking again and again** (calibrated agents, stated 5–95%; share of logs flagged at least once):

| looked up to n | every | logs | lean flagged at least once | confidence flagged at least once |
|---|---|---|---|---|
| 50 | resolution | 500 | 13% | 13% |
| 100 | resolution | 500 | 17% | 21% |
| 300 | 10 resolutions | 500 | 20% | 23% |

**Detection** ("slope g": stated 5–95%, true chance = expit(g × logit(stated)); g below 1 is too sure, g above 1 not sure enough):

| n | agent | stated probabilities | lean flagged | confidence flagged |
|---|---|---|---|---|
| 10 | comes true at half the stated chance | 25–60% | 17% | 1% |
| 30 | comes true at half the stated chance | 25–60% | 64% | 5% |
| 100 | comes true at half the stated chance | 25–60% | 100% | 18% |
| 30 | too extreme (90% is really 62%) | 80–95% or 5–20% | 18% | 91% |
| 100 | too extreme (90% is really 62%) | 80–95% or 5–20% | 22% | 100% |
| 30 | slope 0.5 (too sure) | 5–95% | 6% | 18% |
| 100 | slope 0.5 (too sure) | 5–95% | 7% | 53% |
| 300 | slope 0.5 (too sure) | 5–95% | 8% | 95% |
| 30 | slope 0.7 (too sure) | 5–95% | 5% | 8% |
| 100 | slope 0.7 (too sure) | 5–95% | 6% | 21% |
| 300 | slope 0.7 (too sure) | 5–95% | 6% | 53% |
| 30 | slope 2 (not sure enough) | 5–95% | 1% | 19% |
| 100 | slope 2 (not sure enough) | 5–95% | 1% | 72% |
| 100 | too sure above 80%, not sure enough below (15 points each way) | 55–75% or 80–95% | 6% | 6% |
| 300 | too sure above 80%, not sure enough below (15 points each way) | 55–75% or 80–95% | 6% | 6% |
<!-- /gen:rates -->

## Where the numbers come from

No measured figure in this README, in `SKILL.md`, in `CHANGELOG.md`, in `ATTACKS.md` or in the report's own text was typed by hand: each is copied by a script from a file the benchmark wrote. What the tests enforce of that is narrower, and is listed here.

- [`benchmarks/false_alarm.py`](benchmarks/false_alarm.py) simulates seeded logs and writes [`benchmarks/results.json`](benchmarks/results.json).
- [`tools/docs.py`](tools/docs.py) copies those results and the demo report into the marked blocks of the documents, into `ATTACKS.md` and into `agent_calibration/measured.py`, which the report reads.
- `test_generated_blocks_match_the_scripts` fails if a block, `ATTACKS.md` or `measured.py` differs from what the script writes.
- `test_results_file_matches_a_fresh_run_of_sampled_rows` reruns some rows of every section of the benchmark and compares them with the file. The other rows are checked only by `python3 benchmarks/false_alarm.py --check`, which reruns all of them, takes a long time, and is not part of `./check.sh`.
- `test_no_hand_typed_numbers` scans the prose of this README, `SKILL.md` and `CHANGELOG.md` outside the generated blocks, and fails on any number that is not in the list of constants and syntax examples in `tools/docs.py`. That list holds some round percentages, so a hand-typed figure with one of those values would pass. It does not scan code spans, the sentences in `tools/attacks.py` or the sentences of the report in `agent_calibration/report.py`.
- The sentences that describe the benchmark's setups (`stated 5–95%`, `0.5 × stated log-odds`) are written by hand in `tools/docs.py` and `report.py`; no test ties them to `false_alarm.py`.
- Every figure is one seeded draw. With this many logs per row, a figure near the middle of the range can be off by a point or two from its true value.

## The log format

One JSON object per line, keys sorted, no spaces (canonical JSON). Three kinds: `forecast`, `resolve`, and `correct`, which replaces the outcome of a resolved forecast and must carry a `note`. Two lines from the demo log:

```json
{"agent":"explorer","at":"2026-01-05T09:07:00Z","batch":"explorer-01","due":null,"entry_hash":"49af627c0a014f5a0a67ce9f6d96d50ea963fb276c71593aab51d6466d05896e","fmt":1,"id":"083fdb1ed801","model":"model-A","prev":"0000000000000000000000000000000000000000000000000000000000000000","probability":0.36,"seq":0,"source":"live","tags":[],"text":"the refactor needs no changes outside the module","type":"forecast"}
{"at":"2026-01-05T10:31:00Z","entry_hash":"77f8f74329fda47d8bfc7647feb7bc36c4ff60480900cdbe2f388ee1a560ae7d","fmt":1,"id":"083fdb1ed801","note":"synthetic outcome","outcome":"no","prev":"a719cfed12834abba19776d8b7d09c4e921a7ad883f37cb54c1329d8d267ffb2","seq":12,"type":"resolve"}
```

`entry_hash` is the SHA-256 of the canonical JSON of the entry without `entry_hash`; `prev` is the `entry_hash` of the line before. `agent-cal report --json` prints the numbers of the report's tables, plus the p-values and the test used for each verdict of each row, a `warning` when the log failed `verify`, and an `experimental` list; it does not carry the report's sentences about power and limits.

## Checks

```bash
./check.sh   # unit tests, demo log verify, generated documents, launcher, plugin manifest (if the claude CLI is present); last line PASS or FAIL
```

Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE). Example data in this repository is synthetic.
