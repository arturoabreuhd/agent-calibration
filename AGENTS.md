# AGENTS.md — agent-calibration

Instructions for coding agents (Claude Code, Codex, others) working on this
repository, or using `agent-cal` on someone's behalf.

## What this is
A log of the probabilities AI agents give before an outcome is known, plus a
calibration report per agent and per model. Python 3.9+, standard library
only, no network at run time. It can flag miscalibration; it never certifies calibration.
It is also a Claude Code plugin (`.claude-plugin/`,
`skills/agent-calibration/SKILL.md`).

## Layout
| Path | What |
|---|---|
| `agent_calibration/log.py` | the append-only, hash-chained, file-locked log: `add`, `add_many`, `resolve`, `correct`, `verify`, `head`, `salvage_pairs`, input parsing |
| `agent_calibration/score.py` | Brier, bias, the exact Poisson-binomial test for lean and for confidence (folded), Wilson ranges, reliability table, the verdict labels |
| `agent_calibration/report.py` | grouping (agent, model, tag, batch, source) and the Markdown report |
| `agent_calibration/measured.py` | **generated**: the benchmark figures the report prints |
| `agent_calibration/importers.py` | `FORECAST:` line parser (core), CSV and `seal` import (experimental) |
| `agent_calibration/cli.py` | the `agent-cal` command |
| `skills/agent-calibration/` | the Claude Code skill and its launcher `scripts/agent-cal.sh` |
| `examples/` | `make_example.py` (seeded, synthetic; regenerates byte for byte), its output `demo-log.jsonl`, and `seal-sample/` (a sealbook written by `seal`) |
| `benchmarks/false_alarm.py` | seeded simulation of false flags and detection; `--write` saves `results.json` |
| `benchmarks/retired.py` | the tests of earlier versions, kept only to measure them for ATTACKS.md |
| `tools/docs.py`, `tools/attacks.py` | write every measured number into README, SKILL, CHANGELOG, ATTACKS.md and `measured.py` |
| `tests/` | `unittest` suite, offline: `test_agent_calibration.py`, `test_attacks.py`, `test_docs.py` |

## How to test
```bash
./check.sh   # last line PASS or FAIL
```
Every change keeps `./check.sh` at PASS. A behaviour change comes with a test.

## Changing a number or a claim
- Never type a measured figure into README.md, SKILL.md, CHANGELOG.md or ATTACKS.md. Put it in a
  generated block (`tools/docs.py`) and run `python3 tools/docs.py --write`.
- After changing `score.py` or the benchmark: `python3 benchmarks/false_alarm.py --write` (several
  minutes), then `python3 tools/docs.py --write`.
- After changing the demo: `python3 examples/make_example.py`, then `python3 tools/docs.py --write`.
- A new attack or review finding goes into `tools/attacks.py` with its status and its test.
- Quote the worst measured row, not a range or a kinder summary.

## Invariants: do not break these
- **No output says an agent is calibrated.** A test that does not fire prints "no flag at this sample
  size" (`test_report_states_power_and_never_says_calibrated`).
- **The log is append-only.** No code path rewrites, deletes or reorders a line. A wrong outcome is
  replaced only by an appended `correct` entry with a note; `salvage` writes a new file.
  Every write validates everything first, then appends under an exclusive file
  lock, all at once (`Log._write`). Writes are refused on a log that fails `verify`.
- **Lines are canonical JSON** (sorted keys, no spaces) and hash-chained.
- **No probability, no forecast.** The tool never invents, defaults or rounds one; a
  bare whole number ("40", "1") is refused rather than guessed.
- **The confidence verdict does not depend on wording** (`test_confidence_does_not_depend_on_wording`).
- **With independent forecasts each verdict's false-flag rate stays at or below the stated rate**, at
  any n; no verdict under the minimum number of forecasts. Any change to the test keeps
  `test_false_alarm_rate_is_at_most_5_percent` passing and reruns the benchmark.
- **`--cluster` and `import` are experimental** and say so in their output. `--cluster` never adds a
  flag (`test_cluster_never_adds_a_flag`).
- **Void is never scored. Open past-due forecasts are reported** (with `--live-only`, imported ones are left out of everything).
- **Imported forecasts stay marked `source=import`; importing twice adds nothing.**
- **`capture` never skips a line that holds a word starting with "forecast", a digit, and a `|` or a
  colon after the word, and records only point probabilities**
  (`test_capture_records_only_what_the_line_states`).
- **A forecast identical to one still open is refused unless `--again`.**
- **No network, no telemetry, no runtime dependencies.**
- Changing the line format requires bumping `fmt` and keeping old logs readable.

## When acting for a user
- Log only probabilities an agent actually stated. Never pick, round or adjust one.
- Log before the outcome can be seen. If it is already known, do not log it as live.
- Resolve misses as well as hits; use `void` only when the question became unanswerable.
- Never edit the log file by hand. Fix outcomes with `correct`; carry a broken log over with `salvage`.
- Example data here is synthetic. Do not add anyone's real forecasts or personal data.
