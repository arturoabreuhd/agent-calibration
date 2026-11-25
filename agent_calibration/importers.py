"""Bring forecasts in from text, CSV, or a ``seal`` sealbook.

Every import validates all of its rows first and then writes them all at
once (or none). Rows already imported earlier (same agent, said_at, text and
probability) are skipped, so running an import twice adds nothing.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import List, Tuple

from .log import Log, LogError, iso, parse_iso, parse_probability

# A forecast line, anywhere in the line, after any list marker, heading,
# quote, backtick or table pipe:  FORECAST: 40% | claim
_LOOSE = re.compile(r"^\W*forecast\s*[:=]", re.IGNORECASE)
_PARSE = re.compile(r"\bFORECAST\b\W{0,3}?\s*[:=\-–—]?\s*(?P<p>[0-9][0-9.,]*\s*%?|\.[0-9]+\s*%?)"
                    r"\s*\|\s*(?P<text>.+)$", re.IGNORECASE)
_TRAIL = re.compile(r"[\s|`*_]+$")


def parse_forecast_lines(text: str) -> Tuple[List[dict], List[Tuple[int, str, str]]]:
    """Find ``FORECAST: <probability> | <claim>`` lines in a block of text.

    A line is a candidate if it contains the word FORECAST in capitals, or
    starts with "forecast:" in any case (after list markers or quotes).
    Returns (forecasts, problems). Each problem is (line number, line, why):
    a candidate that could not be read is never dropped silently."""
    found, problems = [], []
    for n, line in enumerate(text.splitlines(), 1):
        if not (re.search(r"\bFORECAST\b", line) or _LOOSE.match(line)):
            continue
        m = _PARSE.search(line)
        if not m:
            problems.append((n, line.strip(), "expected 'FORECAST: 40% | claim'"))
            continue
        claim = _TRAIL.sub("", m.group("text")).strip()
        try:
            p = parse_probability(m.group("p").strip())
        except LogError as exc:
            problems.append((n, line.strip(), str(exc)))
            continue
        if not claim:
            problems.append((n, line.strip(), "the claim after | is empty"))
            continue
        found.append({"probability": p, "text": claim, "line": n})
    return found, problems


def _import_key(agent, said_at, text, probability) -> tuple:
    return (agent, said_at, (text or "").strip(), round(float(probability), 6))


def _existing_import_keys(log: Log) -> set:
    if not log.path.exists():
        return set()
    keys = set()
    for rec in log.state().values():
        f = rec["forecast"]
        if f.get("source") == "import":
            keys.add(_import_key(f.get("agent"), f.get("said_at"), f.get("text"), f.get("probability")))
    return keys


def _dedupe(log: Log, pairs) -> Tuple[list, int]:
    seen = _existing_import_keys(log)
    keep, skipped = [], 0
    for f, r in pairs:
        k = _import_key(f["agent"].strip(), iso(parse_iso(f["at"])), f["text"], parse_probability(f["probability"]))
        if k in seen:
            skipped += 1
            continue
        seen.add(k)
        keep.append((f, r))
    return keep, skipped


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
    sample = text[:4096]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    try:
        rows = list(csv.reader(text.splitlines(), delimiter=delim))
    except csv.Error as exc:
        raise LogError("%s is not a readable CSV (%s)" % (p, exc))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise LogError("%s has a header but no rows" % p)
    header = [h.strip().lower() for h in rows[0]]
    missing = [c for c in CSV_REQUIRED if c not in header]
    if missing:
        raise LogError("%s is missing column(s): %s. Needed: %s" % (p, ", ".join(missing), ", ".join(CSV_REQUIRED)))
    pairs = []
    for i, cells in enumerate(rows[1:], 2):
        if len(cells) > len(header):
            raise LogError("%s row %d has %d fields but the header has %d (an unquoted %r in the text?). "
                           "Nothing was imported." % (p, i, len(cells), len(header), delim))
        r = {h: (cells[j].strip() if j < len(cells) else "") for j, h in enumerate(header)}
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
        keep, skipped = _dedupe(log, pairs)
        if dry_run:
            return {"imported": len(keep), "skipped_duplicates": skipped, "dry_run": True}
        written = log.write_pairs(keep) if keep else []
    except LogError as exc:
        raise LogError("%s: %s. Nothing was imported." % (label, exc))
    return {"imported": len(written), "skipped_duplicates": skipped, "dry_run": False}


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
        try:
            claim = json.loads(claim_file.read_text(encoding="utf-8"))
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
        f = dict(probability=float(prob) if isinstance(prob, (int, float)) and not isinstance(prob, bool) else prob,
                 text=claim.get("text", ""), agent=claim.get("author") or "seal", model=None,
                 due=claim.get("due"), tags=tags, batch=None, source="import", at=s["at"])
        pairs.append((f, {"outcome": r.get("outcome"), "note": "from seal %s" % cid, "at": r.get("at")}))
    return _write(log, pairs, str(root), dry_run)
