# agent-calibration

**Your agents say "40%". How often does it actually happen?**

`agent-calibration` keeps a log of the probabilities your AI agents give *before* an outcome is known ("the test suite passes after this patch: 40%"), lets you resolve each one afterwards (yes, no or void), and shows, per agent and per model, how often the claims came true compared with what was said. It answers two separate questions with exact tests: do an agent's probabilities **lean toward "yes"**, and is the agent **too sure** (overconfident) or not sure enough? It also gives the Brier score against the base rate and a reliability table.

It is a **Claude Code skill** (so Claude can log its subagents' forecasts and read you the report) and a small **Python command line tool**, `agent-cal`. Python 3.9+, standard library only, nothing to configure. It never touches the network at run time (`pip install .` downloads the build tool, `setuptools`; running from a clone needs nothing).

## What it is, what it is not, known limits

Each line points to the test that backs it, in [`tests/test_agent_calibration.py`](tests/test_agent_calibration.py).

### What it is

- **A log of yes/no forecasts with who said them.** Each forecast has a probability, a claim, an `--agent` and optionally a `--model`, a `--due` date, `--tag`s and a `--batch`. *Tests:* `test_add_resolve_verify_roundtrip`, `test_groups_by_agent_model_tag_batch_source`.
- **Safe for parallel writers.** Each write takes an exclusive lock on the log file (`fcntl.flock`; `msvcrt.locking` on Windows, untested), so many subagents can record into one log at once. *Test:* `test_parallel_processes_keep_the_chain` (40 processes).
- **Hash-chained, with a stated reach.** Every line carries the hash of the line before it. `agent-cal verify` catches a line in the middle edited, deleted, inserted or moved by hand, a flipped outcome, a second resolution of one forecast, a resolution with no earlier forecast, and malformed lines; `report` then opens with a warning and `add`/`resolve` refuse to write. It does **not** catch lines cut from the end, or a log rewritten from scratch with every hash recomputed (anyone with write access can do that). For those, save the output of `agent-cal head` somewhere the writers cannot change; `verify --head SEQ:HASH` then fails if that entry is gone. *Tests:* class `TestTamper`, including `test_tail_cut_needs_a_saved_head` and `test_writes_refused_on_a_broken_log`.
- **Plain calibration arithmetic** on forecasts resolved yes or no (void ones are left out):
  - Brier score, in the usual binary form: the mean of (probability − outcome)², 0 to 1 ([Brier 1950](https://doi.org/10.1175/1520-0493(1950)078%3C0001:VOFEIT%3E2.0.CO;2) defined a two-class version, 0 to 2). Next to it, the Brier of always saying that group's final hit rate. *Tests:* `test_brier_by_hand`, `test_too_high_example`.
  - Bias: the mean of (probability − outcome), per forecast.
  - A reliability table ("when agents said 20–40%, it happened 28% of the time") with 95% Wilson ranges ([Wilson 1927](https://doi.org/10.1080/01621459.1927.10502953)). *Tests:* `test_reliability_bins`, `test_wilson_known_value`.
  - The same numbers per agent, per model, per tag, per batch or per source.
- **Two verdicts from one exact test.** If every probability were right, the number of claims that came true would follow a Poisson-binomial distribution with those probabilities; the two-sided p-value is twice the smaller tail of that distribution (calibration-in-the-large, [Cox 1958](https://doi.org/10.1093/biomet/45.3-4.562)). No verdict under 10 forecasts. *Tests:* `test_exact_p_value_by_hand`, `test_poisson_binomial_matches_binomial`, `test_identical_gaps_still_get_a_verdict`, `test_no_verdict_under_ten`, `test_calibrated_example_not_flagged`.
  - **Lean, as worded.** The test on the claims as written. "LEANS YES" means they came true significantly less often than the probabilities said. It depends on wording: "tests pass: 90%" and "tests fail: 10%" lean opposite ways.
  - **Confidence.** The same test after folding each forecast to the side the agent favoured (40% that X happens is 60% that it does not). "TOO SURE" means the favoured side happened significantly less often than the agent's confidence: overconfident in the usual sense, too extreme. It does not depend on wording. Forecasts of exactly 50% favour no side and are left out of this test. *Tests:* `test_confidence_does_not_depend_on_wording`, `test_coin_flips_called_at_90_or_10_are_too_sure`, `test_too_extreme_has_no_lean_but_is_too_sure`.
  - **At most 5% false alarms each, measured.** For calibrated agents each test flags 1.1% to 4.2% of logs (table below); the exact test is conservative by construction. *Tests:* `test_false_alarm_rate_is_at_most_5_percent`, `test_confidence_false_alarm_rate_is_at_most_5_percent`; full run: [`benchmarks/false_alarm.py`](benchmarks/false_alarm.py).
- **An optional conservative test for linked outcomes.** `--cluster batch` lets forecasts in one batch be fully correlated (as if one coin decided all of them) and uses that worst-case variance in a normal test, for both verdicts. It reports the larger of that p-value and the exact one, so clustering never makes a verdict easier to get. Bias and the other columns stay per forecast. A batch is meant for forecasts whose outcomes are linked: the same question asked several times, or several results of one run. *Tests:* `test_cluster_keeps_bias_per_forecast`, `test_clustered_false_alarm_rate_with_fully_linked_batches`, `test_clustering_never_easier_than_exact`.
- **A visible count of what is not scored:** void, still open, and open past their due date (with a warning, since unresolved misses flatter a log). *Test:* `test_void_and_open_not_scored_and_past_due_warned`.
- **Capture from agents' replies, all or nothing.** Ask subagents to write `FORECAST: 30% | <claim>` lines. `agent-cal capture` reads them inside numbered or bulleted lists, headings, quotes, backticks and table cells. Any line with the word `FORECAST` in capitals (or starting with `forecast:`) that it cannot read stops the capture with the line listed, and then nothing is recorded, so fixing the reply and running it again does not duplicate anything. *Tests:* class `TestCapture`.
- **Import, kept apart and idempotent.** `import --csv` brings in old forecasts. `import --seal` reads public, resolved, on-time predictions from a sealbook of `seal`, a sibling tool that is not public yet; [`examples/seal-sample/`](examples/seal-sample/) is a sealbook written by `seal` itself, and a test imports it. Imported forecasts are marked `source=import`, counted separately, and can be left out with `report --live-only`. A bad row imports nothing; a `said_at` in the future is refused; running the same import twice adds nothing. *Tests:* class `TestImport`, including `test_sample_sealbook_written_by_seal`; `test_live_only_drops_imports`.
- **Errors, not tracebacks,** for a missing log, an unreadable log, a missing `--out` folder, a bad date, a bare `40` or `1` without a `%` sign, a reply with no FORECAST line, a CSV row with too many fields, malformed log lines, a broken sealbook, an unknown id. *Tests:* `test_errors_have_no_traceback`, `test_refused_forms`, `test_edge_inputs_give_clear_errors`, `test_malformed_lines_give_errors_not_tracebacks`, `test_file_system_errors_are_clear`, `test_bad_due_date_edited_by_hand`, `test_extra_field_is_a_clear_error`, `test_bad_sealbook_imports_nothing`, `test_cli_capture_is_all_or_nothing`.

### What it is not

- **Not proof of calibration.** "No clear lean" and "no clear over- or underconfidence" mean the test did not find a problem, not that there is none. With few forecasts both tests miss real problems often (detection table below). Read the reliability table too.
- **Not a judge of any model in general.** A report describes *these* agents, with *these* prompts, on *these* tasks. The demo below uses made-up agents on made-up models (`model-A` to `model-D`) and says nothing about any real model.
- **Not a clock or a notary.** Times come from the computer that wrote the log. See the hash-chain bullet above for what `verify` can and cannot catch. If others need to trust timing or completeness, anchor the head outside the log.
- **Not a check that a forecast was blind.** The tool cannot know whether the agent could already see the outcome when it gave its number. That depends on logging before the run starts.
- **Not an oracle.** Whoever resolves a forecast types the outcome; `--note` should say how they know.
- **Not for continuous estimates.** Only yes/no claims are scored. Turn "how many bugs" into "at least 3 bugs" if that is what matters.
- **Not advice** of any kind, and not a correction formula: the "came true N times as often as stated" line describes the log, and holds only for the range of probabilities and tasks already in it.

### Known limits

- **Small samples, low power.** Under 10 forecasts there is no verdict; under 30 the report says to treat numbers as rough. Each test is conservative and misses real problems often in small logs: an agent whose 90% is really 62% is flagged TOO SURE in 45% of logs of 10 forecasts and 91% of logs of 30 (table below).
- **Lean and confidence can disagree.** An agent that says 40% for things that happen 20% of the time leans yes, but as confidence it is 60% sure of "no" and right 80% of the time, which is the other direction. The confidence test then sees a weaker signal (6% of logs of 30 flagged). Report both; the user's question decides which one matters.
- **Dependence.** Forecasts whose outcomes are linked are not independent, and the plain tests then look stronger than they are. `--cluster batch` handles that only if batches were recorded, and its worst-case assumption is strict (in the demo it changes `explorer`'s lean from p 0.004 to p 0.088). Forecasts about separate things that came from one reply share the agent's style, which is what is being measured, but not their outcomes; they should not share a batch.
- **Many rows, many tests.** Each row gets two tests. The report says how many flags could come from chance alone (at most 5% per test); the agent and model tables often repeat the same data.
- **The base-rate baseline uses hindsight.** "Brier, base rate" is the score of always saying the final hit rate of that row, which nobody knew in advance. It is a demanding baseline, not a fair forecaster.
- **Selective resolution.** If misses are left unresolved (or voided), the score looks better than it is. Past-due open forecasts are reported; forecasts with no `--due` date that are never resolved are counted as open but not flagged.
- **A broken log stays broken.** Once `verify` fails, `add` and `resolve` refuse to write to it. Keep it as a record and start a new log file; the tool never repairs one.
- **Imported forecasts** keep their stated `said_at` time; only "not in the future" is checked.
- **One log per path.** The default log is `./agent-calibration.jsonl` in the current folder; agents working in different folders or worktrees need the same absolute `--log` or `$AGENT_CAL_LOG` to share one.
- **The overall line can hide differences.** Read the per-agent and per-model tables.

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

Then ask Claude things like "have each subagent give a probability before it runs, and log it", or "are my agents overconfident?". The skill tells Claude when not to use it (outcome already known, claims that are not yes/no, judging a model in general). See [`skills/agent-calibration/SKILL.md`](skills/agent-calibration/SKILL.md).

## Quick start

```bash
# 1. Before the run: record what each agent expects
ID=$(agent-cal add 40% "all tests in tests/ pass on the first run after the patch" \
       --agent explorer --model model-A --batch patch-17 --quiet)
echo "FORECAST: 15% | the linter reports no new warnings after the patch" | agent-cal capture - --agent reviewer --model model-B --batch patch-17

# 2. After the run: resolve each one (agent-cal list --open shows every id)
agent-cal resolve "$ID" yes --note "pytest: 214 passed"
agent-cal list --open

# 3. Whenever you like: the report
agent-cal report                   # overall, by agent, by model, reliability
agent-cal report --cluster batch   # linked outcomes (same batch) may be fully correlated
agent-cal verify
agent-cal head                     # SEQ:HASH to save outside the log
```

The log is `./agent-calibration.jsonl` unless you pass `--log PATH` (before or after the command name) or set `$AGENT_CAL_LOG`. Probabilities are written as a decimal with a point (`0.4`, `1.0`) or a percentage with the sign (`40%`); `0,4` also works. A bare whole number (`40`, `1`) is refused, so a typo never becomes a forecast.

To get forecasts from subagents, add this to their instructions:

```
Before you run anything, state your probability for each yes/no outcome you
expect, one per line, exactly as:
FORECAST: <probability, e.g. 30%> | <claim a stranger could check>
```

## Example with real output

[`examples/make_example.py`](examples/make_example.py) writes [`examples/demo-log.jsonl`](examples/demo-log.jsonl): 180 **made-up** forecasts from four made-up agents. Outcomes and ids come from fixed seeds, so the file regenerates byte for byte. `explorer` was built to lean toward "yes" (its claims come true at 0.45 times the stated chance); `oracle` was built to be too sure (it says 80–95% or 5–20%, and its 90% is really 62%); `reviewer` and `planner` were built to be calibrated. Forecasts carry batch labels of three, but every outcome is drawn on its own: the batches show how `--cluster` works and what it costs, not a real dependence.

```bash
python3 examples/make_example.py
python3 -m agent_calibration --log examples/demo-log.jsonl report
```

### Output

Log: `examples/demo-log.jsonl` · 180 forecasts: 180 resolved yes/no, 0 void, 0 still open (0 past their due date).
Logged live: 180 · imported: 0.

#### Overall

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| all | 180 | 45% | 38% (69) | 0.207 | 0.236 | +0.07 | LEANS YES: came true less often than said (p 0.040) | TOO SURE (sure 75%, right 68%, p 0.025) |

Each row is tested twice (lean and confidence); each test flags a calibrated row at most 5% of the time.

In this log, claims came true 0.85 times as often as their stated probability (45% said, 38% happened).

#### By agent

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| explorer | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | LEANS YES: came true less often than said (p 0.004) | no clear over- or underconfidence (sure 62%, right 49%, p 0.110) |
| oracle | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no clear lean (p 0.161) | TOO SURE (sure 87%, right 69%, p 0.002) |
| planner | 45 | 69% | 71% (32) | 0.197 | 0.205 | -0.02 | no clear lean (p 0.860) | no clear over- or underconfidence (sure 70%, right 72%, p 0.857) |
| reviewer | 45 | 17% | 18% (8) | 0.142 | 0.146 | -0.01 | no clear lean (p 1.000) | no clear over- or underconfidence (sure 83%, right 82%, p 1.000) |

4 rows here have verdicts, 8 tests in all. Each flags a calibrated row at most 5% of the time, so up to 0.40 flags here could come from chance alone.

#### By model

| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) | confidence (5% test) |
|---|---|---|---|---|---|---|---|---|
| model-A | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | LEANS YES: came true less often than said (p 0.004) | no clear over- or underconfidence (sure 62%, right 49%, p 0.110) |
| model-B | 45 | 17% | 18% (8) | 0.142 | 0.146 | -0.01 | no clear lean (p 1.000) | no clear over- or underconfidence (sure 83%, right 82%, p 1.000) |
| model-C | 45 | 69% | 71% (32) | 0.197 | 0.205 | -0.02 | no clear lean (p 0.860) | no clear over- or underconfidence (sure 70%, right 72%, p 0.857) |
| model-D | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no clear lean (p 0.161) | TOO SURE (sure 87%, right 69%, p 0.002) |

4 rows here have verdicts, 8 tests in all. Each flags a calibrated row at most 5% of the time, so up to 0.40 flags here could come from chance alone.

#### Reliability (all resolved forecasts)

Bins include their lower edge, not their upper one (20% falls in 20%–40%).

| said | n | said (mean) | happened | 95% range of happened |
|---|---|---|---|---|
| 0%–20% | 46 | 13% | 17% (8) | 9%–31% |
| 20%–40% | 43 | 28% | 28% (12) | 17%–43% |
| 40%–60% | 35 | 52% | 26% (9) | 14%–42% |
| 60%–80% | 20 | 69% | 75% (15) | 53%–89% |
| 80%–100% | 36 | 86% | 69% (25) | 53%–82% |

What this says: `explorer` said 41% on average and 20% came true, so it leans yes (p 0.004), and its Brier (0.246) is worse than always saying 20% (0.160). `oracle` shows no clear lean, but it was 87% sure of the side it favoured and that side happened 69% of the time: TOO SURE (p 0.002). The other two show neither problem. With `--cluster batch`, which assumes each batch of three could be decided by one coin, the flags get weaker:

```
| explorer | 45 | 41% | 20% (9) | 0.246 | 0.160 | +0.21 | no clear lean (p 0.088) | no clear over- or underconfidence (sure 62%, right 49%, p 0.307) |
| oracle | 45 | 52% | 44% (20) | 0.241 | 0.247 | +0.08 | no clear lean (p 0.348) | TOO SURE (sure 87%, right 69%, p 0.034) |
```

A test checks that every line quoted here matches a fresh run (`test_demo_regenerates_byte_for_byte_and_readme_quotes_it`).

## How often the verdicts fire

From `python3 benchmarks/false_alarm.py` (20,000 seeded logs per row; probabilities drawn uniformly in the range).

**False alarms** (agents calibrated by construction; each test promises at most 5%):

| n | stated probabilities | lean flagged | confidence flagged |
|---|---|---|---|
| 10 | 5% | 1.1% | 1.1% |
| 10 | 5–15% | 1.2% | 1.2% |
| 10 | 5–30% | 1.1% | 1.1% |
| 20 | 5–15% | 1.2% | 1.2% |
| 30 | 1–10% | 1.3% | 1.3% |
| 30 | 5–30% | 3.0% | 3.0% |
| 30 | 25–60% | 2.9% | 3.0% |
| 30 | 50–90% | 3.1% | 3.1% |
| 30 | 85–99% | 1.3% | 1.3% |
| 50 | 5–15% | 2.3% | 2.3% |
| 100 | 1–10% | 3.1% | 3.1% |
| 100 | 25–60% | 3.9% | 4.2% |

**Detection:**

| n | agent | stated probabilities | lean flagged | confidence flagged |
|---|---|---|---|---|
| 10 | comes true at half the stated chance | 25–60% | 16% | 2% |
| 30 | comes true at half the stated chance | 25–60% | 65% | 6% |
| 100 | comes true at half the stated chance | 25–60% | 100% | 18% |
| 30 | comes true at half the stated chance | 5–30% | 18% | 18% |
| 100 | comes true at half the stated chance | 5–30% | 68% | 68% |
| 10 | too extreme (90% is really 62%) | 80–95% or 5–20% | 15% | 45% |
| 30 | too extreme (90% is really 62%) | 80–95% or 5–20% | 18% | 91% |
| 100 | too extreme (90% is really 62%) | 80–95% or 5–20% | 21% | 100% |

## The log format

One JSON object per line, keys sorted, no spaces (canonical JSON). Two kinds, from the demo log:

```json
{"agent":"explorer","at":"2026-01-05T09:07:00Z","batch":"explorer-01","due":null,"entry_hash":"49af627c0a014f5a0a67ce9f6d96d50ea963fb276c71593aab51d6466d05896e","fmt":1,"id":"083fdb1ed801","model":"model-A","prev":"0000000000000000000000000000000000000000000000000000000000000000","probability":0.36,"seq":0,"source":"live","tags":[],"text":"the refactor needs no changes outside the module","type":"forecast"}
{"at":"2026-01-05T10:31:00Z","entry_hash":"77f8f74329fda47d8bfc7647feb7bc36c4ff60480900cdbe2f388ee1a560ae7d","fmt":1,"id":"083fdb1ed801","note":"synthetic outcome","outcome":"no","prev":"a719cfed12834abba19776d8b7d09c4e921a7ad883f37cb54c1329d8d267ffb2","seq":12,"type":"resolve"}
```

`entry_hash` is the SHA-256 of the canonical JSON of the entry without `entry_hash`; `prev` is the `entry_hash` of the line before (64 zeros for the first). Field names (`probability`, `text`, `due`, `tags`) follow `seal`'s claim files.

`agent-cal report --json` prints every number in the Markdown report, plus the p-values, z and the test used for each row.

## Checks

```bash
./check.sh   # unit tests, demo log verify, launcher, plugin manifest (if the claude CLI is present); last line PASS or FAIL
```

Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Related

- `seal` (sibling tool, not public yet): seal a prediction before the outcome with a hash commitment, reveal it later, and score it. Use it when other people need to trust that a call was made in advance; use `agent-calibration` to measure your own agents. `agent-cal import --seal PATH` reads a sealbook (run `seal verify` on it first); [`examples/seal-sample/`](examples/seal-sample/) shows the format.

## License

MIT. See [LICENSE](LICENSE). Example data in this repository is synthetic.
