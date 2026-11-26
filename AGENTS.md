# AGENTS.md — agent-calibration

Instructions for coding agents (Claude Code, Codex, others) working on this
repository, or using `agent-cal` on someone's behalf.

## What this is
A log of the probabilities AI agents give before an outcome is known, plus a
calibration report per agent and per model. Python 3.9+, standard library
only, no network. It is also a Claude Code plugin (`.claude-plugin/`,
`skills/agent-calibration/SKILL.md`).

## Layout
| Path | What |
|---|---|
| `agent_calibration/log.py` | the append-only, hash-chained, file-locked log: `add`, `add_many`, `resolve`, `correct`, `verify`, `head`, `salvage_pairs`, input parsing |
| `agent_calibration/score.py` | Brier, bias, exact Poisson-binomial test at any n (clustered: exact with each cluster decided by one draw) for lean and for confidence (folded), Wilson ranges, reliability table |
| `agent_calibration/report.py` | grouping (agent, model, tag, batch, source) and the Markdown report |
| `agent_calibration/importers.py` | `FORECAST:` line parser, CSV import, read-only `seal` sealbook import |
| `agent_calibration/cli.py` | the `agent-cal` command |
| `skills/agent-calibration/` | the Claude Code skill and its launcher `scripts/agent-cal.sh` |
| `examples/` | `make_example.py` (seeded, synthetic; regenerates byte for byte), its output `demo-log.jsonl`, and `seal-sample/` (a sealbook written by `seal`) |
| `benchmarks/false_alarm.py` | seeded simulation of false alarms and detection; the README tables come from it |
| `tests/` | `unittest` suite, offline |

## How to test
```bash
./check.sh   # last line PASS or FAIL
```
Every change keeps `./check.sh` at PASS. A behaviour change comes with a test.
If the demo numbers change, regenerate `examples/demo-log.jsonl` and paste the
new report into the README; a test fails until the README matches.

## Invariants: do not break these
- **The log is append-only.** No code path rewrites, deletes or reorders a line. A wrong outcome is
  replaced only by an appended `correct` entry with a note; `salvage` writes a new file.
  Every write validates everything first, then appends under an exclusive file
  lock, all at once (`Log._write`). Writes are refused on a log that fails `verify`.
- **Lines are canonical JSON** (sorted keys, no spaces) and hash-chained.
- **No probability, no forecast.** The tool never invents or defaults one; a
  bare whole number ("40", "1") is refused rather than guessed.
- **The confidence verdict does not depend on wording** (`test_confidence_does_not_depend_on_wording`).
- **Each verdict's false-alarm rate stays at or below 5%**, at any n and with `--cluster` under full linking;
  no verdict under 10 forecasts, or under 10 clusters with `--cluster`. Any change to the test
  keeps `test_false_alarm_rate_is_at_most_5_percent` passing and reruns
  `benchmarks/false_alarm.py` for the README.
- **Void is never scored. Open past-due forecasts are always reported.**
- **Imported forecasts stay marked `source=import`; importing twice adds nothing.**
- **`capture` never drops a FORECAST line silently and records only point probabilities.**
- **A forecast identical to one still open is refused unless `--again`.**
- **No network, no telemetry, no runtime dependencies.**
- Changing the line format requires bumping `fmt` and keeping old logs readable.

## When acting for a user
- Log only probabilities an agent actually stated. Never pick, round or adjust one.
- Log before the outcome can be seen. If it is already known, do not log it as live.
- Resolve misses as well as hits; use `void` only when the question became unanswerable.
- Never edit the log file by hand. Fix outcomes with `correct`; carry a broken log over with `salvage`.
- Example data here is synthetic. Do not add anyone's real forecasts or personal data.
