"""Bring forecasts in from text, CSV, or a ``seal`` sealbook.

Every import validates all of its rows first and then writes them all at
once (or none). A row that matches a forecast already imported into the log
(same agent, said_at, text and probability) is not added again; if that
forecast is still open and the row has an outcome, the outcome is recorded.
Identical rows inside one file are all kept: asking the same question twice
is allowed.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from pathlib import Path
from typing import List, Tuple

from .log import Log, LogError, iso, parse_iso, parse_probability

# A forecast line, anywhere in the line, after any list marker, heading,
# quote, backtick or table pipe:  FORECAST: 40% | claim
_LOOSE = re.compile(r"^\W*forecast\s*[:=]", re.IGNORECASE)
# After the word: only markup (* _ `), then ":" or "=" or a spaced dash, then
# markup again, then the number. A sign or comparison before the number
# (>90%, ~40%, -40%) is not a point probability and is refused.
_PARSE = re.compile(r"\bFORECAST\b[*_`]*\s*(?:[:=]|\s[-\u2013\u2014]\s)?[\s*_`]*"
                    r"(?P<p>[0-9][0-9.,]*\s*%?|\.[0-9]+\s*%?)\s*\|\s*(?P<text>.+)$", re.IGNORECASE)
_HEDGED = re.compile(r"\bFORECAST\b[^|0-9]*[<>\u2264\u2265~\u2248\u00b1+\-\u2212]\s*[0-9.]", re.IGNORECASE)
_WORD = re.compile(r"\bforecast\b", re.IGNORECASE)
# Any spelling of the word next to a digit and a "|" looks like an attempt at
# a forecast line ("FORECASTS: 30% | x", "My forecast: 30% | x").
_ATTEMPT = re.compile(r"(?<![A-Za-z])forecast[a-z]*", re.IGNORECASE)  # forecast, forecasts, forecasting...
_LABEL = re.compile(r"(?<![A-Za-z])forecast[a-z]*[*_`]*\s*[:=]", re.IGNORECASE)  # "Forecast: ..." used as a label
MAX_LINE = 4000  # a candidate line longer than this is refused before it is parsed
_CAPS = re.compile(r"(?<![A-Za-z])FORECAST(?![A-Za-z])")


def parse_forecast_lines(text: str) -> Tuple[List[dict], List[Tuple[int, str, str]]]:
    """Find ``FORECAST: <probability> | <claim>`` lines in a block of text.

    A line is a candidate if it contains the word FORECAST in capitals, starts
    with "forecast:" in any case (after list markers or quotes), or holds a
    word that starts with "forecast" in any case together with a digit and
    either a "|" or a ":" or "=" right after the word. Lines end at "\n" only.
    Refused, with the line listed: a quoted line (">"), a struck-through line,
    a claim that is a "<placeholder>", and a line followed by an indented line
    that is not itself a FORECAST line (the claim may wrap). The claim is
    stored as written; only markup that wraps the whole line is removed.
    Returns (forecasts, problems). Each problem is (line number, line, why):
    a candidate that could not be read is listed, not skipped. A line that is
    not a candidate (see README, "Known to go wrong") is skipped in silence."""
    found, problems = [], []
    # Only "\n" ends a line; any other separator inside a claim is refused later as a control character.
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in text.split("\n")]
    for n, line in enumerate(lines, 1):
        attempt = (_ATTEMPT.search(line) and re.search(r"[0-9]", line)
                   and ("|" in line or _LABEL.search(line)))
        if not (_CAPS.search(line) or _LOOSE.match(line) or attempt):
            continue
        if len(line) > MAX_LINE:
            problems.append((n, line[:120].strip() + "...", "the line is longer than %d characters" % MAX_LINE))
            continue
        if line.lstrip().startswith(">"):
            problems.append((n, line.strip(), "a quoted line: it may be someone else's forecast. If it is this "
                                              "agent's, write it without the quote mark; if not, remove it"))
            continue
        if "~~" in line:
            problems.append((n, line.strip(), "a struck-through line; remove it if the forecast was withdrawn"))
            continue
        if line.lower().count("forecast") > 1:
            problems.append((n, line.strip(), "the word forecast appears more than once on this line; put each "
                                              "forecast on its own line and keep the word out of the claim"))
            continue
        m = _PARSE.search(line)
        if not m:
            if _HEDGED.search(line) and not re.search(r"\bFORECAST\b[*_`]*\s+[-\u2013\u2014]\s+[0-9.]", line, re.I):
                why = "a sign or comparison before the number (>90%, ~40%, -40%) is not one probability"
            else:
                why = "expected 'FORECAST: 40% | claim'"
            problems.append((n, line.strip(), why))
            continue
        text_part = m.group("text")
        if line.lstrip().startswith("|"):  # a table row: the claim is this cell only
            text_part = text_part.split("|", 1)[0]
            claim = text_part.strip()
        else:
            claim = text_part.strip()
            # Markup opened before the word and not closed right after it wraps the whole line
            # (`FORECAST: 70% | x`): drop its closing half. Nothing else is trimmed from a claim.
            opener = re.search(r"[*_`]+$", line[:m.start()])
            mark = opener.group()[::-1] if opener else ""
            closed = bool(mark) and line[m.start() + len("FORECAST"):].startswith(opener.group())
            if mark and not closed and claim.endswith(mark) and claim.count(mark) % 2 == 1:
                claim = claim[:-len(mark)].rstrip()
        if re.match(r"<[^>]*>", claim):
            problems.append((n, line.strip(), "the claim is a placeholder (<...>): this looks like the "
                                              "instruction echoed back, not a forecast"))
            continue
        try:
            p = parse_probability(m.group("p").strip())
        except LogError as exc:
            problems.append((n, line.strip(), str(exc)))
            continue
        if not claim:
            problems.append((n, line.strip(), "the claim after | is empty"))
            continue
        nxt = lines[n] if n < len(lines) else ""
        if nxt[:1].isspace() and nxt.strip() and not (_CAPS.search(nxt) or _LOOSE.match(nxt)):
            problems.append((n, line.strip(), "the next line is indented and is not a FORECAST line, so the "
                                              "claim may continue there; keep each forecast on one line and "
                                              "put notes on unindented lines"))
            continue
        found.append({"probability": p, "text": claim, "line": n})
    return found, problems


def _import_key(agent, said_at, text, probability) -> tuple:
    return (agent, said_at, (text or "").strip(), round(float(probability), 6))


def _existing_imports(log: Log) -> dict:
    """key -> list of [forecast id, current outcome or None] for forecasts already imported."""
    if not log.path.exists():
        return {}
    out: dict = {}
    for fid, rec in log.state().items():
        f = rec["forecast"]
        if f.get("source") == "import":
            k = _import_key(f.get("agent"), f.get("said_at"), f.get("text"), f.get("probability"))
            out.setdefault(k, []).append([fid, rec["resolution"]["outcome"] if rec["resolution"] else None])
    return out


def _plan(log: Log, pairs):
    """Split rows into new forecasts, outcomes for open imported forecasts, and
    rows already in the log. Rows are matched to existing forecasts one to one,
    so a file with two identical rows matches two existing forecasts."""
    existing = _existing_imports(log)
    new, outcomes, already, conflicts = [], [], 0, []
    for f, r in pairs:
        k = _import_key(f["agent"].strip(), iso(parse_iso(f["at"])), f["text"],
                        parse_probability(f["probability"]))
        slots = existing.get(k)
        if not slots:
            new.append((f, r))
            continue
        fid, outcome = slots.pop(0)
        if r is not None and outcome is None:
            outcomes.append((fid, r))
        else:
            already += 1
            if r is not None and str(r.get("outcome") or "").strip().lower() != outcome:
                conflicts.append(fid)  # the file now says something else; nothing is changed
    return new, outcomes, already, conflicts


CSV_REQUIRED = ("agent", "probability", "text", "outcome", "said_at")


def import_csv(log: Log, path, dry_run: bool = False) -> dict:
    """Import forecasts from a CSV. Columns: agent, probability, text,
    outcome (yes/no/void, or empty if still open), said_at (UTC,
    YYYY-MM-DDTHH:MM:SSZ); optional model, batch, tags (separated by ;), due,
    resolved_at, note. Imported forecasts are marked ``source: import``: this
    tool cannot check they were really written before the outcome."""
    p = Path(path)
    if not p.is_file():
        raise LogError("no CSV file at %s" % p)
    try:
        text = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise LogError("%s is not UTF-8 text" % p)
    first = text.split("\n", 1)[0]
    delim = ";" if first.count(";") > first.count(",") else ","
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    except csv.Error as exc:
        raise LogError("%s is not a readable CSV (%s)" % (p, exc))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise LogError("%s has a header but no rows" % p)
    header = [h.strip().lower() for h in rows[0]]
    repeated = sorted({h for h in header if h and header.count(h) > 1})
    if repeated:
        raise LogError("%s has the column(s) %s more than once" % (p, ", ".join(repeated)))
    missing = [c for c in CSV_REQUIRED if c not in header]
    if missing:
        raise LogError("%s is missing column(s): %s. Needed: %s" % (p, ", ".join(missing), ", ".join(CSV_REQUIRED)))
    pairs = []
    for i, cells in enumerate(rows[1:], 2):
        if len(cells) > len(header):
            raise LogError("%s row %d has %d fields but the header has %d (an unquoted %r in the text?). "
                           "Nothing was imported." % (p, i, len(cells), len(header), delim))
        if len(cells) < len(header):
            raise LogError("%s row %d has %d fields but the header has %d (a row cut short?). "
                           "Nothing was imported." % (p, i, len(cells), len(header)))
        r = {h: cells[j].strip() for j, h in enumerate(header)}
        outcome = r["outcome"].lower()
        if outcome not in ("", "yes", "no", "void"):
            raise LogError("%s row %d: outcome must be yes, no, void or empty, got %r. Nothing was imported."
                           % (p, i, r["outcome"]))
        if not r["said_at"]:
            raise LogError("%s row %d: said_at is empty. Nothing was imported." % (p, i))
        try:
            prob = parse_probability(r["probability"])
        except LogError as exc:
            raise LogError("%s row %d: %s. Nothing was imported." % (p, i, exc))
        f = dict(probability=prob, text=r["text"], agent=r["agent"], model=r.get("model") or None,
                 due=r.get("due") or None, tags=[t for t in r.get("tags", "").split(";") if t.strip()],
                 batch=r.get("batch") or None, source="import", at=r["said_at"])
        res = ({"outcome": outcome, "note": r.get("note") or None, "at": r.get("resolved_at") or None}
               if outcome else None)
        pairs.append((f, res))
    return _write(log, pairs, str(p), dry_run)


def _write(log: Log, pairs, label: str, dry_run: bool) -> dict:
    try:
        # Validate every row (raises LogError naming the problem) before anything is written.
        for f, _ in pairs:
            log._forecast_entry(**f)
        new, outcomes, already, conflicts = _plan(log, pairs)
        res = {"imported": len(new), "resolved_existing": len(outcomes), "already_in_log": already,
               "conflicts": conflicts, "dry_run": dry_run}
        if not dry_run and (new or outcomes):
            log.write_pairs(new, outcomes)
    except LogError as exc:
        raise LogError("%s: %s. Nothing was imported." % (label, exc))
    return res


def import_seal(log: Log, sealbook, dry_run: bool = False) -> dict:
    """Import public, resolved predictions with a probability from a ``seal``
    sealbook (the sibling project). Only reads the sealbook; run
    ``seal verify`` on it first.

    Late seals, hidden seals and claims without a public file are skipped.
    The seal author becomes the agent; the seal time becomes ``said_at``."""
    root = Path(sealbook)
    ledger = root / "ledger.jsonl"
    if not ledger.is_file():
        raise LogError("no seal ledger at %s" % ledger)
    seals, resolutions = {}, {}
    for n, line in enumerate(ledger.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            raise LogError("%s line %d is not valid JSON. Nothing was imported." % (ledger, n))
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            raise LogError("%s line %d has no id. Nothing was imported." % (ledger, n))
        if e.get("type") == "seal" and not e.get("late") and e.get("visibility", "public") == "public":
            seals[e["id"]] = e
        elif e.get("type") == "resolve" and e["id"] not in resolutions:
            resolutions[e["id"]] = e
    pairs = []
    for cid, s in seals.items():
        if not re.fullmatch(r"[0-9a-f]{6,64}", cid):
            continue
        claim_file = root / "claims" / ("%s.json" % cid)
        if not claim_file.is_file() or cid not in resolutions:
            continue
        raw = claim_file.read_bytes()
        commitment = s.get("commitment")
        if not isinstance(commitment, str):
            raise LogError("seal %s carries no commitment, so its claim file cannot be checked. Nothing was "
                           "imported." % cid)
        if hashlib.sha256(raw).hexdigest() != commitment:
            raise LogError("%s does not match its seal commitment (edited after sealing?). Nothing was "
                           "imported." % claim_file)
        try:
            claim = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise LogError("%s is not valid JSON. Nothing was imported." % claim_file)
        if not isinstance(claim, dict) or claim.get("kind") != "prediction" or claim.get("probability") is None:
            continue
        r = resolutions[cid]
        if not s.get("at"):
            raise LogError("seal %s has no time. Nothing was imported." % cid)
        prob = claim["probability"]
        tags = claim.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        if not isinstance(tags, list):
            raise LogError("claim %s has tags of type %s. Nothing was imported." % (cid, type(tags).__name__))
        f = dict(probability=prob,  # a bare 0 or 1 is refused like anywhere else
                 text=claim.get("text", ""), agent=claim.get("author") or "seal", model=None,
                 due=claim.get("due"), tags=tags, batch=None, source="import", at=s["at"])
        pairs.append((f, {"outcome": r.get("outcome"), "note": "from seal %s" % cid, "at": r.get("at")}))
    return _write(log, pairs, str(root), dry_run)
