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

If `agent-cal --version` prints the same version as the launcher, plain
`agent-cal` is the same tool. The log is `./agent-calibration.jsonl` unless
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

Then record every such line from the subagent's reply:

```bash
agent-cal capture reply.txt --agent explorer-1 --model <model id>
echo "FORECAST: 30% | the patch fixes the failing test" | agent-cal capture - --agent coordinator
```

Or one at a time: `agent-cal add 30% "the patch fixes the failing test" --agent reviewer --model <model id>`.
`capture` reads these lines inside lists, headings, backticks and tables, and
stores each claim as written. It lists the line and records **nothing** when a
line that looks like a forecast cannot be read, when the same claim appears
twice in the reply (a summary that restates the forecasts), when a forecast
line is quoted (`>`) or struck through, or when an indented line follows a
forecast line (the claim may wrap). Fix the reply (or ask the agent) and run
the same capture again. Every FORECAST line it reads is recorded under
`--agent`: remove lines that quote someone else. It cannot see a claim that
continues on an unindented line, so compare what it printed with the reply. It refuses anything that is not one number: `>90%`,
`~40%`, `-40%`, ranges, two FORECASTs on one line. Ask the agent for a single
probability; do not pick one for it. Several subagents can write to one log at the same time.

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
- If `verify` fails, `add` and `resolve` refuse to write. Tell the user; keep
  the broken file; `agent-cal salvage --to new.jsonl` copies every forecast
  and outcome whose line is intact into a new log, marked as imported and with
  **new ids**. Read its output to the user: it says how many lines it left
  out, and forecasts or outcomes on those lines are gone. Compare
  `agent-cal list` on the new log with what you expect before going on.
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

## Experimental, outside the verdict guarantee

Say "experimental" when you use either of these:

- `agent-cal report --cluster batch` also tests each row with every batch
  decided by one draw and keeps the larger p-value. It can remove a flag and
  never adds one. Its bound on false flags is proven only for independent
  forecasts and for fully linked batches.
- `agent-cal import --csv` and `import --seal` bring in forecasts the tool did
  not see being written. The report says how many are scored; `--live-only`
  leaves them out.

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
  `seal`, which is not public yet. Only public, resolved, on-time predictions
  come in.
