"""agent-cal: log the probabilities your AI agents give before the outcome,
resolve them later, and see how often each agent's and model's claims came
true against what was said. It can flag miscalibration; it never certifies
calibration."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .importers import import_csv, import_seal, parse_forecast_lines
from .log import Log, LogError, default_path
from .report import CLUSTER_FIELDS, GROUP_FIELDS, build, markdown


def _log(args) -> Log:
    return Log(args.log or default_path())


EXPERIMENTAL = ("agent-cal: %s is EXPERIMENTAL: it is tested on simple cases only and nothing more is promised. %s")


def _experimental(what: str, check: str) -> None:
    print(EXPERIMENTAL % (what, check), file=sys.stderr)


def _said(p) -> str:
    """The probability as stored, never rounded for display (0.4% is not shown as 0%)."""
    return "%g%%" % round(100 * p, 4)


def cmd_add(args):
    log = _log(args)
    e = log.add(args.probability, args.text, agent=args.agent, model=args.model, due=args.due,
                allow_repeat=args.again,
                tags=args.tag or [], batch=args.batch)
    if args.quiet:
        print(e["id"])
    elif args.json:
        print(json.dumps({"id": e["id"], "at": e["at"], "probability": e["probability"]}))
    else:
        print("%s  %s said %s: %s" % (e["id"], e["agent"], _said(e["probability"]), e["text"]))
        print("Resolve it once the outcome is known:  agent-cal resolve %s yes|no|void" % e["id"])


def cmd_capture(args):
    _experimental("capture", "Compare each line it prints with the reply: a forecast it did not recognise is "
                             "not listed, and a claim can be cut or attributed wrongly.")
    src = sys.stdin.buffer.read().decode("utf-8") if args.file == "-" else _read_text(args.file)
    where = "standard input" if args.file == "-" else args.file
    found, problems = parse_forecast_lines(src)
    if problems:
        for n, line, why in problems:
            print("line %d: %s\n    %s" % (n, why, line[:200]), file=sys.stderr)
        raise LogError("%d line(s) in %s mention FORECAST but could not be read (listed above). "
                       "Nothing was recorded; fix them and run capture again." % (len(problems), where))
    if not found:
        raise LogError("no 'FORECAST: 40%% | claim' lines found in %s" % where)
    log = _log(args)
    written = log.add_many([dict(probability=f["probability"], text=f["text"], agent=args.agent,
                                 model=args.model, due=args.due, tags=args.tag or [], batch=args.batch)
                            for f in found], allow_repeat=args.again)
    for e in written:
        print("%s  %s said %s: %s" % (e["id"], e["agent"], _said(e["probability"]), e["text"]))
    print("%d forecast(s) recorded from %s." % (len(written), where))



def _read_text(path):
    p = Path(path)
    if not p.is_file():
        raise LogError("no file at %s" % p)
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise LogError("%s is not UTF-8 text" % p)


def cmd_resolve(args):
    log = _log(args)
    e = log.resolve(args.id, args.outcome, note=args.note)
    print("%s resolved: %s" % (e["id"], e["outcome"]))


def _warn_if_broken(log) -> list:
    problems = log.verify()
    if problems:
        print("agent-cal: WARNING: %s fails verification (%d problem(s); first: %s). Only its readable part is "
              "used below, so forecasts may be missing. Run 'agent-cal verify'."
              % (log.path, len(problems), problems[0]), file=sys.stderr)
    return problems


def cmd_list(args):
    log = _log(args)
    _warn_if_broken(log)
    rows = []
    for fid, rec in log.state().items():
        f, r = rec["forecast"], rec["resolution"]
        if args.open and r is not None:
            continue
        rows.append({"id": fid, "at": f["at"], "agent": f.get("agent"), "model": f.get("model"),
                     "probability": f["probability"], "due": f.get("due"),
                     "outcome": r["outcome"] if r else None, "text": f["text"]})
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        print("no %sforecasts in %s" % ("open " if args.open else "", log.path))
        return
    for r in rows:
        print("%s  %s  %-14s %5s  %-5s  %s" % (r["id"], r["at"][:10], (r["agent"] or "")[:14],
                                               _said(r["probability"]), r["outcome"] or "open", r["text"]))


def cmd_report(args):
    log = _log(args)
    problems = log.verify()
    by = args.by or ["agent", "model"]
    rep = build(log, by=by, cluster=args.cluster, bins=args.bins, live_only=args.live_only)
    rep["verify_problems"] = problems
    rep["warning"] = ("The log failed verification (%d problems): only its readable part was used, so "
                      "forecasts may be missing and these numbers may not be trustworthy." % len(problems)
                      ) if problems else None
    if args.cluster:
        _experimental("report --cluster", "It removes most true flags as well as false ones.")
    if args.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return
    text = markdown(rep)
    if problems:
        text = ("**The log failed verification (%d problems); numbers below may not be trustworthy.** "
                "Run `agent-cal verify` to see them.\n\n" % len(problems)) + text
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print("wrote %s" % args.out)
    else:
        sys.stdout.write(text)


def cmd_correct(args):
    log = _log(args)
    e = log.correct(args.id, args.outcome, note=args.note)
    print("%s corrected to %s (the first outcome stays in the log; the report counts corrections)"
          % (e["id"], e["outcome"]))


def cmd_salvage(args):
    _experimental("salvage", "A person should compare the new log with the old file before it is used.")
    old = _log(args)
    pairs, left = old.salvage_pairs()
    if not pairs:
        raise LogError("no forecast in %s could be rescued" % old.path)
    new = Log(args.to)
    if new.path.exists():
        raise LogError("%s already exists; salvage writes a new log" % new.path)
    if new.path.resolve() == old.path.resolve():
        raise LogError("--to must be a new file, not the log being salvaged")
    written = new.write_pairs(pairs)
    n_open = sum(1 for _, r in pairs if r is None)
    print("copied %d forecast(s) (%d still open) from %s into %s, marked source=import, with new ids. "
          "%s is left as it was." % (len(written), n_open, old.path, new.path, old.path))
    print("Left out: %d line(s) that are not readable JSON, %d line(s) that do not match their own hash "
          "(edited after they were written), %d malformed line(s), %d outcome line(s) with no forecast "
          "before them, %d intact line(s) that conflict with an earlier line or come out of order (a second "
          "outcome for one forecast, a repeated forecast). %d outcome(s) were kept without their time, which "
          "was earlier than the forecast's."
          % (left["unreadable"], left["hash"], left["malformed"], left["orphan"], left["unused"], left["times"]))
    if left["unreadable"] or left["hash"] or left["malformed"] or left["orphan"] or left["unused"]:
        print("WARNING: lines were left out, so forecasts or outcomes may be missing from %s. Compare "
              "'agent-cal list' on it with what you expect before resolving or reporting." % new.path)
    print("salvage cannot tell whether lines were deleted from %s, or edited and re-hashed; corrections "
          "are applied but no longer counted in the new log's report." % old.path)
    if left["unreadable"] or left["hash"] or left["malformed"] or left["orphan"] or left["unused"]:
        return 3  # the new log was written, but it is not a complete copy
    return 0


def cmd_head(args):
    log = _log(args)
    problems = log.verify()
    if problems:
        raise LogError("%s fails verification (%s), so it has no head worth saving. Run 'agent-cal verify'."
                       % (log.path, problems[0]))
    print(log.head())
    print("Save this somewhere the log's writers cannot change (a message, a commit, a seal). "
          "Later, 'agent-cal verify --head SEQ:HASH' fails if lines were cut or the log was rewritten.",
          file=sys.stderr)


def cmd_verify(args):
    log = _log(args)
    problems = log.verify(head=args.head)
    if problems:
        for p in problems:
            print("PROBLEM: " + p)
        print("FAIL: %d problem(s) in %s" % (len(problems), log.path))
        return 1
    n = len(log.entries())
    print("OK: %d entries, hash chain intact, every resolution follows its forecast (%s)%s" % (
        n, log.path, "; saved head found" if args.head else
        ". Without --head this does not catch lines cut from the end or a rewritten log."))
    return 0


def cmd_import(args):
    _experimental("import", "Imported forecasts are marked source=import, because this tool did not see when "
                            "they were written; 'report --live-only' leaves them out. Check the summary below "
                            "against the file.")
    if args.seal:
        print("A sealbook's ledger is not verified here: run 'seal verify' on it first. Only each claim "
              "file is checked against the commitment its seal carries.", file=sys.stderr)
    log = _log(args)
    if args.seal:
        res = import_seal(log, args.seal, dry_run=args.dry_run)
    else:
        res = import_csv(log, args.csv, dry_run=args.dry_run)
    print("%s %d new forecast(s)%s; %s %d outcome(s) for open forecasts imported earlier; "
          "%d row(s) were already in the log and left as they are" % (
              "would import" if args.dry_run else "imported", res["imported"],
              "" if args.dry_run else " into %s, marked source=import" % log.path,
              "would record" if args.dry_run else "recorded", res["resolved_existing"], res["already_in_log"]))
    if res["conflicts"]:
        print("WARNING: %d of those row(s) carry an outcome different from the one in the log. Nothing was "
              "changed for them; if the file is right, use 'agent-cal correct ID OUTCOME --note WHY'. Ids: %s"
              % (len(res["conflicts"]), ", ".join(res["conflicts"])))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="agent-cal", description=__doc__)
    ap.add_argument("--version", action="version", version="agent-cal " + __version__)
    ap.add_argument("--log", help="log file (default: $AGENT_CAL_LOG or ./agent-calibration.jsonl)")
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    _sub_add_parser = sub.add_parser

    def add_parser(*a, **kw):  # every command also accepts --log after its name
        sp = _sub_add_parser(*a, **kw)
        sp.add_argument("--log", default=argparse.SUPPRESS, help="log file (same as before the command)")
        return sp
    sub.add_parser = add_parser

    def who(p):
        p.add_argument("--agent", required=True, help="who said it, e.g. reviewer-1 or planner")
        p.add_argument("--model", help="model behind the agent, e.g. model-A")
        p.add_argument("--due", help="date the outcome should be known, YYYY-MM-DD (optional)")
        p.add_argument("--tag", action="append", help="label, repeatable")
        p.add_argument("--batch", help="name shared by forecasts whose outcomes are linked: same question, or results of one run")

    p = sub.add_parser("add", help="record one probability before the outcome is known")
    p.add_argument("probability", help="0.4 or 40%%: the chance the claim comes true (a bare 40 or 1 is refused)")
    p.add_argument("text", help="the yes/no claim, settleable by a stranger")
    who(p)
    p.add_argument("--json", action="store_true")
    p.add_argument("--quiet", action="store_true", help="print only the new id")
    p.add_argument("--again", action="store_true",
                   help="record it even if the same agent has the same claim and probability open")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("capture", help="EXPERIMENTAL: record the 'FORECAST: 40%% | claim' lines of a file or stdin")
    p.add_argument("file", help="text file, or - for standard input")
    who(p)
    p.add_argument("--again", action="store_true",
                   help="record lines even if the same forecast is already open (a real repeat)")
    p.set_defaults(fn=cmd_capture)

    p = sub.add_parser("resolve", help="record the outcome of a forecast")
    p.add_argument("id")
    p.add_argument("outcome", help="yes, no or void (void = the question turned out unanswerable)")
    p.add_argument("--note", help="how you know (test output, link, file)")
    p.set_defaults(fn=cmd_resolve)

    p = sub.add_parser("list", help="show forecasts")
    p.add_argument("--open", action="store_true", help="only unresolved ones")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("report", help="calibration: overall, per agent, per model, reliability table")
    p.add_argument("--by", action="append", choices=GROUP_FIELDS,
                   help="group rows by this field; repeatable (default: agent and model)")
    p.add_argument("--cluster", choices=CLUSTER_FIELDS,
                   help="EXPERIMENTAL, outside the verdict guarantee: also test with forecasts sharing this "
                        "field fully linked, and keep the larger p-value (can remove flags, never adds one)")
    p.add_argument("--bins", type=int, default=5, help="reliability table bins (2-20, default 5)")
    p.add_argument("--live-only", action="store_true", help="leave out imported forecasts")
    p.add_argument("--json", action="store_true")
    p.add_argument("--out", help="write the Markdown report to this file")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("verify", help="check the log's hash chain and order")
    p.add_argument("--head", help="SEQ:HASH saved earlier with 'head': also fail if it is no longer in the log")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("head", help="print SEQ:HASH of the last entry, to save outside the log")
    p.set_defaults(fn=cmd_head)

    p = sub.add_parser("correct", help="replace a wrong outcome (the first one stays in the log)")
    p.add_argument("id")
    p.add_argument("outcome", help="yes, no or void")
    p.add_argument("--note", required=True, help="why the first outcome was wrong")
    p.set_defaults(fn=cmd_correct)

    p = sub.add_parser("salvage", help="EXPERIMENTAL: copy the intact forecasts of a broken log into a new log "
                                       "(exit code 3 if any line was left out)")
    p.add_argument("--to", required=True, help="path of the new log (must not exist)")
    p.set_defaults(fn=cmd_salvage)

    p = sub.add_parser("import", help="EXPERIMENTAL: bring in forecasts from a CSV or a seal sealbook (marked imported)")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--csv", help="CSV with agent, probability, text, outcome, said_at (+ optional columns)")
    g.add_argument("--seal", help="path to a seal sealbook folder (read only)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_import)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        ap.print_help()
        return 2
    if getattr(args, "bins", 5) is not None and not (2 <= getattr(args, "bins", 5) <= 20):
        print("agent-cal: error: --bins must be between 2 and 20", file=sys.stderr)
        return 2
    rc = None
    try:
        rc = args.fn(args)
        sys.stdout.flush()  # a closed pipe shows up here, not at interpreter shutdown
    except LogError as exc:
        print("agent-cal: error: %s" % exc, file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. piped into head: the reader has what it wanted
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            sys.stdout = open(os.devnull, "w")
        return rc or 0
    except OSError as exc:  # unreadable log, missing folder for --out, full disk...
        print("agent-cal: error: %s: %s" % (exc.strerror or exc.__class__.__name__,
                                            exc.filename or ""), file=sys.stderr)
        return 1
    except UnicodeError:
        print("agent-cal: error: the input is not valid UTF-8 text", file=sys.stderr)
        return 1
    return rc or 0
