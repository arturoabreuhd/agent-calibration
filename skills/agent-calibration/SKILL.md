---
name: agent-calibration
description: Keep a log of the probabilities that AI agents (subagents, reviewers, planners, or Claude itself) give BEFORE an outcome is known ("this test will pass: 40%"), resolve them afterwards, and measure per agent and per model how often the claims came true against what was said (Brier score against the base rate, exact tests for leaning toward "yes" and for being too sure, reliability table). Use when the user asks whether their agents or models are overconfident, optimistic or calibrated, wants to track or score agents' predictions, priors or confidence, wants subagents to state a probability before running an experiment, test, backtest or fix, or asks how much to trust an agent's stated chance.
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
  old forecasts with timestamps, `import --csv` marks them `source=import` and
  the report counts them apart.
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
4. **Linked outcomes, same batch.** Give one `--batch` name to forecasts whose
   *outcomes* are tied together: the same question asked several times or to
   several agents, or results that come from the same run (for example "the
   suite passes" and "lint is clean" after the same patch). Forecasts about
   separate things (twelve different tickets, even in one reply) do **not**
   share a batch: give each its own or none. Putting a whole reply in one
   batch makes `--cluster batch` count it once, so a verdict would need ten
   replies.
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
agent-cal capture reply.txt --agent explorer-1 --model <model id> --batch task-17
echo "FORECAST: 30% | the patch fixes the failing test" | agent-cal capture - --agent coordinator
```

Or one at a time: `agent-cal add 30% "the patch fixes the failing test" --agent reviewer --model <model id>`.
`capture` reads these lines inside lists, headings, quotes, backticks and
tables. If any line with `FORECAST` cannot be read, it lists the line and
records **nothing**; fix the reply (or ask the agent for a number) and run the
same capture again. It refuses anything that is not one number: `>90%`,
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
  the broken file; `agent-cal salvage --to new.jsonl` copies its readable
  forecasts (open ones included) into a new log, marked as imported.
- If `add` or `capture` says the same forecast is already open, the command
  probably ran twice; do not pass `--again` unless the agent really asked the
  same question again.

## Reporting

```bash
agent-cal report                      # overall, by agent, by model, reliability table
agent-cal report --cluster batch      # batches may be fully correlated (conservative)
agent-cal report --by tag --live-only
agent-cal verify                      # hash chain and order
agent-cal head                        # SEQ:HASH; suggest the user saves it outside the log
```

When you read a report to the user, say:
- the overall line in plain words ("agents said 40% on average; 15% came true");
- the verdict for each agent or model **only if it has one** (10+ resolved
  forecasts); otherwise "too few to tell";
- what the two verdicts mean (each flags a calibrated agent at most 5% of the
  time):
  - **lean, as worded**: "LEANS YES" = the claims, as written, came true
    significantly less often than the probabilities said. It depends on
    wording: "tests pass: 90%" and "tests fail: 10%" lean opposite ways.
  - **confidence**: each forecast folded to the side the agent favoured.
    "TOO SURE" = the favoured side happened significantly less often than the
    agent's confidence (overconfident in the usual sense: too extreme). It does
    not depend on wording. Quote its "sure" and "right" numbers.
  - "no clear …" is **not** "calibrated": both tests have low power. Against
    the textbook overconfident agent (log-odds slope 0.5) the confidence test
    flags only about 1 log in 5 at 30 forecasts and about half at 100. Check
    the reliability table too;
  - a calibrated row shows at least one of the two flags more often than 5%
    (up to about 9% when probabilities are spread out), because it is tested
    twice;
- whether Brier beats the base-rate column; if not, one fixed number would
  have done better than the agent's probabilities;
- that with several rows, some can be flagged by chance (the report says how
  many);
- that with few forecasts the test misses real bias often: no verdict is not
  evidence of calibration;
- if `--cluster batch` was used, that it assumes the worst case (each batch
  decided by one coin), so it is strict.

Read the report at points decided in advance (for example every 30 new
resolutions), not after every resolution: looking again and again until
something is flagged raises the chance of a false flag far above 5% (about 1
in 5 calibrated agents by 100 forecasts, if checked after every resolution).
If LEANS YES/NO appears together with TOO SURE, say that the lean may come
from being too sure, not from a real lean.

When the user asks "are my agents overconfident?", answer from the
**confidence** verdict and the reliability table; answer "do they run too
optimistic about yes?" from the lean.

Do not turn the "came true N times as often as stated" line into a rule for
correcting future probabilities without saying it holds only for the range of
probabilities and kinds of tasks already in the log.

## Limits to state if asked

- Times come from this computer's clock. `verify` catches lines in the middle
  edited, deleted or moved by hand. It does not catch lines cut from the end,
  or a log rewritten with all hashes recomputed, unless a head from
  `agent-cal head` was saved outside the log (`verify --head SEQ:HASH`).
- The tool cannot know whether a forecast was really written before the agent
  could see the outcome. That depends on how it is used (rule 2 above).
- Outcomes are entered by whoever resolves them; `--note` should say how they
  know.
- `import --seal` reads a sealbook from the sibling tool `seal`; run
  `seal verify` on it first. Only public, resolved, on-time predictions come in.
