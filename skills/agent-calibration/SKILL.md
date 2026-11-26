---
name: agent-calibration
description: Keep a log of the probabilities that AI agents (subagents, reviewers, planners, or Claude itself) give BEFORE an outcome is known ("this test will pass: 40%"), resolve them afterwards, and measure per agent and per model how often the claims came true against what was said (Brier score against the base rate, exact tests that can flag leaning toward "yes" and being too sure, reliability table). It can find miscalibration; it never certifies calibration. Use when the user asks whether their agents or models are overconfident, optimistic or calibrated, wants to track or score agents' predictions, priors or confidence, wants subagents to state a probability before running an experiment, test, backtest or fix, or asks how much to trust an agent's stated chance.
---

# agent-calibration

A small command line tool ships with this skill. It keeps an append-only,
hash-chained log (JSON Lines) of yes/no forecasts: who said it (`--agent`,
`--model`), the probability, the claim. Later each forecast is resolved
`yes`, `no` or `void`, and `report` shows how often claims came true compared
with what was said.

Run it with the launcher next to this file (needs only `python3` 3.9+):

```bash
<this skill's base directory>/scripts/agent-cal.sh --help
```

A plain `agent-cal` on the PATH may be another copy; when in doubt use the
launcher. The log is `./agent-calibration.jsonl` unless
`--log PATH` (before or after the command name) or `$AGENT_CAL_LOG` says otherwise. When
subagents work in other folders or worktrees, give everyone the same
**absolute** path, or each folder gets its own log.

## When NOT to use it (say so instead)

- **The outcome is already known or visible.** A probability written after
  seeing the result measures nothing. Do not log it as live. If the user has
  old forecasts with timestamps, `import --csv` (experimental) marks them
  `source=import` and the report counts them apart.
- **The claim is not yes/no or cannot be settled by a stranger** ("the code
  gets better", "the market looks weak"). Rewrite it as a checkable yes/no
  claim first, or do not log it.
- **Continuous estimates** (a price, a number of bugs, a percentage gain): the
  tool scores only yes/no claims. Turn them into a threshold ("at least 3
  bugs") if that is what matters.
- **Judging a model in general.** The numbers describe these agents on this
  user's tasks, nothing more. Do not say "model X is overconfident" in general.
- **Investment, medical or legal decisions.** It measures past calibration; it
  does not say what to do.

## Recording forecasts: get these right

1. **The number comes from the agent that made the claim, never from you.** If
   an agent said "probably" or "likely", ask it for a number or do not log it.
   Never invent, round up or "fix" a probability.
2. **Log before the result exists.** Record the forecast before starting the
   test, run or experiment that settles it. Prefer recording it in the same
   step that dispatches the work.
3. **One checkable claim per forecast.** "All tests in tests/ pass on the first
   run after this change" is good. "The change works" is not.
4. **Linked outcomes are a problem the tool does not solve.** The tests assume
   that outcomes are independent. The same question asked several times, or
   several results of one run ("the suite passes" and "lint is clean" after
   the same patch), are linked, and make flags easier to get. Give such
   forecasts one `--batch` name so the link is on record, and tell the user
   when a flagged row is mostly linked forecasts. Forecasts about separate
   things do **not** share a batch.
5. **Your own claims count too.** When you (the coordinating agent) are about
   to tell the user "this looks promising", write the number first
   (`--agent coordinator`). Optimistic words with no number cannot be scored.

To get numbers from subagents, add this to their instructions:

```
Before you run anything, state your probability for each yes/no outcome you
expect, one per line, exactly as:
FORECAST: <probability, e.g. 30%> | <claim a stranger could check>
```

Then record each line of the subagent's reply yourself, one command per
forecast, with the number and the claim exactly as the agent wrote them:

```bash
agent-cal add 30% "the patch fixes the failing test" --agent explorer-1 --model <model id>
```

A probability is `0.3` or `30%`. A bare `30`, a range, `>90%`, `~40%` or a
number with more decimal places than the log stores is refused: ask the agent
for a single probability; do not pick or round one for it. If the reply
restates a forecast in a summary, record it once. Do not record a line that
quotes another agent. Several subagents can write to one log at the same time.

`agent-cal capture reply.txt --agent explorer-1` does this for a whole reply,
but it is **experimental** (see the last section): if you use it, compare
every line it prints with the reply before going on.

## Resolving

```bash
agent-cal list --open
agent-cal resolve <id> yes --note "pytest: 214 passed"
agent-cal resolve <id> no  --note "2 failed: test_parse, test_dates"
agent-cal resolve <id> void --note "the task was cancelled before it ran"
```

- Resolve **every** forecast, especially the misses. Unresolved forecasts past
  their `--due` date are shown in the report as a warning, because dropping
  misses makes a log look better than it is.
- `void` is only for questions that became unanswerable, never for "it would
  have been a miss".
- A forecast recorded by mistake (wrong agent, wrong text): resolve it `void`
  with a note saying why, and record the right one. Never delete, edit or
  recreate the log file, even a new one.
- A wrong outcome is fixed with `agent-cal correct <id> yes|no|void --note
  "why"`: the first outcome stays in the log and the report counts
  corrections. Never edit the file.
- If `verify` fails, or `list` or `report` warns that the log fails
  verification, **stop and tell the user**. `add`, `resolve` and `correct`
  refuse to write to such a log. Do not edit the file, do not start a new log
  on your own, and do not run `salvage` unless the user asks for it: a person
  has to look at what happened to the file.
- If `add` or `capture` says the same forecast is already open, the command
  probably ran twice; do not pass `--again` unless the agent really asked the
  same question again.

## Reporting

```bash
agent-cal report                      # overall, by agent, by model, reliability table
agent-cal report --by tag --live-only
agent-cal verify                      # hash chain and order
agent-cal head                        # SEQ:HASH; suggest the user saves it outside the log
```

The tool can find a defect. It cannot certify that there is none. Each row
gets one of three answers from each of two tests:

- a **flag**: LEANS YES / LEANS NO (the claims, as worded, came true less /
  more often than said; this depends on wording: "tests pass: 90%" and "tests
  fail: 10%" lean opposite ways) or TOO SURE / NOT SURE ENOUGH (each forecast
  folded to the side the agent favoured; TOO SURE is overconfident in the usual
  sense and does not depend on wording). Quote the "sure" and "right" numbers;
- **no flag at this sample size**;
- **too few to tell** (under 10 resolved forecasts).

When you read a report to the user, say:

- the overall line in plain words ("agents said 40% on average; 15% came true");
- each row's flag, if it has one, and what it means;
<!-- gen:skill -->
- "no flag at this sample size" is **not** "calibrated". Never say an agent is calibrated. Say the
  two tests did not fire, and give the power the report prints: against a textbook too-sure agent the
  confidence test fired in 18% of logs of 30 forecasts, 53% of 100 and 95% of 300.
- A calibrated row shows at least one of the two flags more often than 5%, because it is tested twice:
  up to 10%; 8.4% of calibrated logs in the worst row measured.
- When a flagged row is mostly linked forecasts, say the flag may be an artefact: on calibrated agents with
  5 batches of 10 fully linked forecasts, the plain report showed a flag in 100.0% of logs.
- Read the report at points decided in advance (for example every 30 new resolutions), not after every
  resolution. Measured: looking every resolution up to 50 forecasts, the lean test fired at least once in 13% of calibrated logs and the confidence test in 13%; looking every resolution up to 100 forecasts, the lean test fired at least once in 17% of calibrated logs and the confidence test in 21%; looking every 10 resolutions up to 300 forecasts, the lean test fired at least once in 20% of calibrated logs and the confidence test in 23%.
- A flag assumes the agent did not choose what to forecast by looking at its record. If it switched to
  safer claims after a bad run, say the flag may be an artefact: a calibrated agent doing that was
  flagged by the confidence test in 6.2% to 14.4% of logs of 100 forecasts.
- If LEANS YES/NO appears together with TOO SURE, say the lean may come from being too sure: on an agent
  built to be too extreme with no lean, the lean test still fired in 18% of logs of 30 forecasts.
<!-- /gen:skill -->
- whether Brier beats the base-rate column; if not, one fixed number would
  have done better than the agent's probabilities;
- that with several rows, some can be flagged by chance (the report says how
  many);
- any warning the report opens with (past-due forecasts, forecasts at 0% or
  100% that were wrong, a log that failed verification).

When the user asks "are my agents overconfident?", answer from the
**confidence** verdict and the reliability table; answer "do they run too
optimistic about yes?" from the lean. If neither test fired, the answer is "the
tests did not find it at this sample size", not "no".

Do not turn the "came true N times as often as stated" line into a rule for
correcting future probabilities without saying it holds only for the range of
probabilities and kinds of tasks already in the log.

## Experimental commands: say so, and check their output

These four are tested on simple cases only, and nothing more is promised.
Each prints "EXPERIMENTAL" when it runs. Tell the user when a result came
through one of them.

- `agent-cal capture FILE --agent NAME` records the `FORECAST: 30% | claim`
  lines of a reply in one write. Known to go wrong: a claim that wraps onto an
  unindented line is cut; a forecast inside a code block or one the agent took
  back in words is recorded; every line is attributed to `--agent`. Compare
  what it prints with the reply, line by line.
- `agent-cal salvage --to NEW` copies the intact lines of a broken log into a
  new one, with new ids, and exits with code 3 when it left lines out. Run it
  only when the user asks, and read its whole output to them: what was on a
  line it left out is gone.
- `agent-cal import --csv` and `import --seal` bring in forecasts the tool did
  not see being written. The report says how many are scored; `--live-only`
  leaves them out.
- `agent-cal report --cluster batch` also tests each row with every batch
  decided by one draw and keeps the larger p-value. It removes most true flags
  as well, so "no flag" under it says very little.

## Limits to state if asked

- Times come from this computer's clock. `verify` catches lines in the middle
  edited, deleted or moved by hand. It does not catch lines cut from the end,
  or a log rewritten with all hashes recomputed, unless a head from
  `agent-cal head` was saved outside the log (`verify --head SEQ:HASH`).
- The tool cannot know whether a forecast was really written before the agent
  could see the outcome. That depends on logging before the result exists (see the rules above).
- Outcomes are entered by whoever resolves them; `--note` should say how they
  know.
- `import --seal` (experimental) reads a sealbook from the sibling tool
  `seal`, which is not public yet. It is meant to bring in only public,
  resolved, on-time predictions, and does not verify the sealbook's ledger.
