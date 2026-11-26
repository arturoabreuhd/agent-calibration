# Changelog

## 0.3.0 — 2026-11-26

After a second round of outside reviews.

- **Exact at any size.** Above 2,000 forecasts the test used to switch to a plain normal approximation (up to 6.9–8.0% false alarms with rare events). It is now the exact Poisson-binomial distribution at every n, with tail mass under 1e-17 per step trimmed for speed (10,000 forecasts in about 1.5 s).
- **`--cluster` is exact under its own worst case.** It used a normal approximation with a worst-case variance, which flagged calibrated agents up to 8–14% of the time with few, fully linked batches. It now uses the exact distribution when every batch is decided by one draw, takes the larger p-value of that and the independent test, and gives no verdict with fewer than 10 batches.
- **A lean flag next to TOO SURE now says so:** too-sure agents trip the lean test without any lean.
- **Torn or junk lines** no longer make a log unreadable: `report`, `list` and `head` use the readable part, `verify` lists the problem, writes stay refused. New `agent-cal salvage --to NEW` copies the readable forecasts (open ones included) into a new log, marked as imported.
- **New `agent-cal correct ID OUTCOME --note WHY`:** a wrong outcome is replaced by an entry appended to the chain; the first outcome stays, and the report counts corrections.
- **No silent duplicates:** `add` and `capture` refuse a forecast identical to one still open (same agent, text and probability) unless `--again`.
- **`capture` records only point probabilities:** `>90%`, `<10%`, `~40%`, `-40%`, and two FORECASTs on one line are refused; in a table row the claim is its own cell. Control characters and invalid UTF-8 are refused.
- **`import` loses nothing:** identical rows in one file are all kept; a row matching an open imported forecast records its outcome; the summary says what was new, what was resolved and what was already there. Quoted newlines, repeated columns and future `resolved_at` are refused; the delimiter is read from the header. `import --seal` checks each claim file against its seal commitment.
- The benchmark now also covers `--cluster`, logs of 2,000+, the textbook over/under-confidence model (log-odds slope), and reading the report after every resolution. Fewer runs per row (5,000) so it finishes in about 15 minutes.
- The README quotes the whole demo report (the test now checks every line of it); a literal `%%` in the report is gone; the Cox (1958) citation is removed, since the slope test it introduced is not implemented.
- `--log` errors, a broken pipe (`list | head`), a symlinked launcher and an old Python now give clear messages; `.gitattributes` keeps logs LF.

## 0.2.0 — 2026-11-25

After an outside review.

- **Verdict: exact test instead of Student t.** The t test estimated its variance from the sample. For probabilities far from 50% that variance collapses, so calibrated agents were flagged up to 60% of the time ("5% ten times, nothing happened" printed OVERCONFIDENT with t ≈ 2e16), and "90% twenty times, nothing happened" got no verdict. The verdict now uses the exact Poisson-binomial distribution implied by the stated probabilities (two-sided, at most 5% false alarms, measured at 1.1–4.2% in that version of `benchmarks/false_alarm.py`).
- **Two verdicts, named for what they measure.** OVERCONFIDENT / UNDERCONFIDENT tested only whether the claims, as worded, came true as often as said, so a 90%-or-10% agent on coin flips got "no clear bias", and "tests fail: 10%" and "tests pass: 90%" got opposite labels. Now: **lean, as worded** ("LEANS YES / LEANS NO") and **confidence**, which folds each forecast to the side the agent favoured and does not depend on wording ("TOO SURE / NOT SURE ENOUGH", with the "sure" and "right" percentages). Forecasts of exactly 50% are left out of the confidence test.
- The demo gains a fourth made-up agent built to be too sure, and 15 batches per agent.
- `examples/seal-sample/`: a sealbook written by the `seal` tool itself, so the `import --seal` claim is checked by a test in this repo.
- **`--cluster`** keeps bias per forecast and uses a conservative worst-case variance (every forecast in a batch decided together) for the verdicts, never giving a smaller p-value than the exact test.
- `--log` is accepted before or after the command name. The skill says to void a mistaken forecast, never delete or recreate a log.
- **Parallel writers:** writes take an exclusive file lock; 40 concurrent `add` keep the chain intact.
- **`capture`** reads FORECAST lines in numbered lists, headings, backticks, bullets and tables; any FORECAST line it cannot read stops the capture with nothing written. All writes (capture, imports) are all-or-nothing.
- **`head` and `verify --head`:** the README now says exactly what `verify` catches and what it does not (cut tail, full rewrite), and how a saved head catches those.
- `add` and `resolve` refuse to write to a log that fails `verify`; malformed log lines, bad due dates, CSV rows with extra fields, broken sealbooks, a missing `--out` folder, an unreadable log and a reply with no FORECAST line give errors, not tracebacks.
- `import --seal` checks `visibility`, accepts tags given as one string, and writes nothing if any record is bad.
- Imports skip forecasts already imported and refuse a `said_at` in the future.
- A bare whole number (`1`, `40`) is refused as a probability; underscores, exponents and thousands separators too.
- The demo log regenerates byte for byte (seeded ids).
- `verify` no longer fails an honest log when the clock steps back.

## 0.1.0 — 2026-11-25

First version (not published).
