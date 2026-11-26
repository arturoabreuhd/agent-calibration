"""The forecast log: an append-only, hash-chained JSON Lines file.

Each line is one entry, written as canonical JSON (sorted keys, no spaces).
Every entry carries the hash of the line before it (``prev``) and its own
hash (``entry_hash``).

What the chain catches, and what it does not:

* ``verify`` catches a line in the middle of the file that was edited,
  deleted, inserted or moved by hand, and a log whose lines are malformed.
* It does **not** catch lines cut from the end of the file, or a log rewritten
  from scratch with every hash recomputed. Only a head (``SEQ:HASH``, from
  ``head``) saved somewhere the writer cannot change catches those:
  ``verify --head SEQ:HASH`` fails if that entry is no longer in the log.
* Times come from this computer's clock.

Writers take an exclusive lock on the log file (``fcntl.flock`` on POSIX,
``msvcrt.locking`` on Windows), so several processes can add forecasts to one
log at the same time.

Three entry types (the third, ``correct``, replaces the outcome of a resolved
forecast and carries a note):

* ``forecast``: who said it (``agent``, ``model``), the probability (0..1)
  that a yes/no claim comes true, the claim ``text``, optional ``due`` date,
  ``tags`` and ``batch``, and ``source`` ("live" or "import").
* ``resolve``: the outcome of one forecast: ``yes``, ``no`` or ``void``.
"""
from __future__ import annotations

import contextlib
import decimal
import hashlib
import json
import os
import re
import secrets
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

try:  # POSIX
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None
    import msvcrt

LOG_FORMAT = 1
PROBABILITY_DECIMALS = 6  # a probability with more decimal places is refused, never rounded
GENESIS = "0" * 64
OUTCOMES = ("yes", "no", "void")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/@+-]{0,79}$")
_DECIMAL = re.compile(r"^([0-9]+\.[0-9]+|\.[0-9]+)$")  # ASCII digits only
_PERCENT = re.compile(r"^([0-9]+(\.[0-9]+)?|\.[0-9]+)$")
_HEX12 = re.compile(r"^[0-9a-f]{12}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class LogError(Exception):
    """A problem the user can fix; the CLI prints it without a traceback."""


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s) -> datetime:
    try:
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        raise LogError("bad timestamp %r: expected YYYY-MM-DDTHH:MM:SSZ (UTC)" % (s,))
    return dt.replace(tzinfo=timezone.utc)


def parse_date(s) -> str:
    """Validate an ISO date (YYYY-MM-DD) and return it unchanged."""
    if not isinstance(s, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise LogError("bad date %r: use YYYY-MM-DD (for example 2027-01-31)" % (s,))
    try:
        date.fromisoformat(s)
    except ValueError:
        raise LogError("bad date %r: no such day" % (s,))
    return s


def parse_probability(value) -> float:
    """Accept a decimal with a point (0.4, 1.0, .05) or a percentage with the
    sign (40%, 7.5 %). European 0,4 is read as 0.4.

    A bare whole number ("40", "1", "0") is refused: "1" could mean 1% or
    certainty, and guessing would corrupt the log. Python ints are refused for
    the same reason; pass 1.0 or "100%"."""
    if isinstance(value, bool) or isinstance(value, int):
        raise LogError("probability %r is ambiguous: write a decimal (0.4, 1.0) or a percentage "
                       "with the sign (40%%)" % (value,))
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise LogError("probability must be between 0 and 1 (or 0%% and 100%%), got %r" % (value,))
        exact = decimal.Decimal(repr(value))  # the shortest decimal that is this float
    else:
        s = str(value).strip()
        if re.fullmatch(r"0,[0-9]+", s):
            s = s.replace(",", ".")  # 0,4 written the European way
        pct = s.endswith("%")
        if pct:
            s = s[:-1].strip()
            if not _PERCENT.match(s):
                raise LogError("probability %r is not a percentage: use 40%% or 7.5%%" % (value,))
            exact = decimal.Decimal(s).scaleb(-2)
        elif _DECIMAL.match(s):
            exact = decimal.Decimal(s)
        elif re.fullmatch(r"[0-9]+", s):
            raise LogError("probability %r is ambiguous: write a decimal (0.4, 1.0) or a percentage "
                           "with the sign (40%%)" % (value,))
        else:
            raise LogError("probability %r is not a number: use 0.4 or 40%%" % (value,))
    if exact < 0 or exact > 1:
        raise LogError("probability must be between 0 and 1 (or 0%% and 100%%), got %r" % (value,))
    # Exact decimal arithmetic: a digit beyond what the log stores is refused, however small.
    if exact != exact.quantize(decimal.Decimal(1).scaleb(-PROBABILITY_DECIMALS), rounding=decimal.ROUND_DOWN):
        raise LogError("probability %r has more than %d decimal places (%d for a percentage); the log "
                       "stores %d and never rounds what an agent said"
                       % (value, PROBABILITY_DECIMALS, PROBABILITY_DECIMALS - 2, PROBABILITY_DECIMALS))
    return float(exact)


def parse_name(value, what: str, required: bool) -> Optional[str]:
    if value is None or str(value).strip() == "":
        if required:
            raise LogError("%s is required (for example: --%s reviewer-1)" % (what, what))
        return None
    v = str(value).strip()
    if not _NAME.match(v):
        raise LogError("%s %r: use 1-80 letters, digits, spaces or . _ : / @ + -" % (what, v))
    return v


def parse_text(text) -> str:
    text = (text or "").strip() if isinstance(text, str) or text is None else str(text).strip()
    if not text:
        raise LogError("the claim text is empty: say what will or will not happen, "
                       "for example \"all tests in tests/ pass on the first run\"")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise LogError("the claim text is not valid UTF-8")
    if re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", text):
        raise LogError("the claim text holds a line break or control character; keep it on one line "
                       "of plain text")
    if len(text) > 2000:
        raise LogError("claim text is %d characters; keep it under 2000" % len(text))
    return text


def same_claim_key(text: str) -> str:
    """Two claims in one reply are the same claim when they differ only in
    case, spacing, markup or final punctuation."""
    t = re.sub(r"[*_`]+", "", text).casefold()
    t = re.sub(r"\s+", " ", t).strip()
    return t.rstrip(" .!;:,")


def entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "entry_hash"}
    return sha256_hex(canonical(body))


def default_path() -> Path:
    return Path(os.environ.get("AGENT_CAL_LOG") or "agent-calibration.jsonl")


def well_formed(e: dict) -> bool:
    """Enough structure for reading (state, report). verify says what is wrong."""
    if not isinstance(e.get("id"), str):
        return False
    if not isinstance(e.get("at"), str):
        return False
    if e.get("type") == "forecast":
        p = e.get("probability")
        tags = e.get("tags", [])
        return (isinstance(p, (int, float)) and not isinstance(p, bool) and 0 <= p <= 1
                and isinstance(e.get("text"), str) and isinstance(e.get("agent"), str)
                and all(isinstance(e.get(k), (str, type(None))) for k in ("model", "batch", "due", "source"))
                and isinstance(tags, list) and all(isinstance(t, str) for t in tags))
    if e.get("type") in ("resolve", "correct"):
        return e.get("outcome") in OUTCOMES
    return False


@contextlib.contextmanager
def _locked(path: Path):
    """Exclusive lock on the log for one read-check-append cycle."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")
    try:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        else:  # pragma: no cover - Windows
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        yield fh
    finally:
        try:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            else:  # pragma: no cover - Windows
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            fh.close()


class Log:
    def __init__(self, path=None, clock: Optional[Callable[[], datetime]] = None,
                 new_id: Optional[Callable[[], str]] = None):
        self.path = Path(path) if path is not None else default_path()
        self.clock = clock or utc_now
        self.new_id = new_id or (lambda: secrets.token_hex(6))

    # ----- reading -------------------------------------------------------
    def exists(self) -> bool:
        return self.path.is_file()

    def _parse(self, data: bytes) -> Tuple[List[dict], List[str]]:
        """The longest readable prefix of the log, and the problems that cut it.
        A line that is not a JSON object (a torn write, junk) ends the readable
        part; nothing after it is used."""
        out, problems = [], []
        lines = data.split(b"\n")
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                e = json.loads(line.decode("utf-8"))
                if not isinstance(e, dict):
                    raise ValueError("not a JSON object")
            except (UnicodeDecodeError, ValueError, RecursionError) as exc:
                rest = sum(1 for x in lines[n:] if x.strip())
                problems.append("line %d is not valid JSON (%s); it and the %d line(s) after it are not "
                                "read. Was the file edited by hand or cut off?" % (n, str(exc)[:80], rest))
                break
            e["_line"] = n
            e["_raw"] = line
            out.append(e)
        return out, problems

    def _read(self) -> Tuple[List[dict], List[str]]:
        if self.path.is_dir():
            raise LogError("%s is a folder; --log needs a file path" % self.path)
        if not self.path.exists():
            raise LogError("no log at %s. Record a forecast first (agent-cal add ...), "
                           "or point to a log with --log PATH or $AGENT_CAL_LOG." % self.path)
        return self._parse(self.path.read_bytes())

    def entries(self) -> List[dict]:
        """Readable entries (see ``_parse``); ``verify`` reports what was cut."""
        return self._read()[0]

    @staticmethod
    def _state(entries: List[dict]) -> Dict[str, dict]:
        st: Dict[str, dict] = {}
        for e in entries:
            if not well_formed(e):
                continue
            if e["type"] == "forecast" and e["id"] not in st:
                st[e["id"]] = {"forecast": e, "resolution": None}
            elif e["type"] == "resolve" and e["id"] in st and st[e["id"]]["resolution"] is None:
                st[e["id"]]["resolution"] = e
            elif e["type"] == "correct" and e["id"] in st and st[e["id"]]["resolution"] is not None:
                # a correction replaces the outcome; the original stays in the chain
                st[e["id"]]["corrected_from"] = st[e["id"]]["resolution"]["outcome"]
                st[e["id"]]["resolution"] = e
        return st

    def state(self) -> Dict[str, dict]:
        """forecast id -> {"forecast": entry, "resolution": entry or None}.
        Malformed lines are skipped here; ``verify`` reports them."""
        return self._state(self.entries())

    @staticmethod
    def _find(st: Dict[str, dict], prefix: str, path) -> str:
        prefix = (prefix or "").strip().lower()
        if not re.fullmatch(r"[0-9a-f]{4,12}", prefix):
            raise LogError("forecast id %r: use the id printed by 'add' (at least 4 hex characters)" % (prefix,))
        hits = [i for i in st if i.startswith(prefix)]
        if not hits:
            raise LogError("no forecast with id %s in %s (see: agent-cal list)" % (prefix, path))
        if len(hits) > 1:
            raise LogError("id %s matches %d forecasts; give more characters" % (prefix, len(hits)))
        return hits[0]

    def find(self, prefix: str) -> str:
        return self._find(self.state(), prefix, self.path)

    def head(self) -> str:
        es = self.entries()
        if not es:
            raise LogError("%s is empty" % self.path)
        return "%s:%s" % (es[-1].get("seq"), es[-1].get("entry_hash"))

    # ----- writing -------------------------------------------------------
    def _write(self, build: Callable[[List[dict], Dict[str, dict]], List[dict]]) -> List[dict]:
        """Under the lock: read the log, refuse if it fails verification, let
        ``build`` validate everything and return the new entries (without
        chain fields), then append them all at once."""
        # The log file is never removed, not even an empty one left by a refused first write:
        # another writer may already hold it open, and its line would be lost with the file.
        with _locked(self.path) as fh:
            fh.seek(0)
            data = fh.read()
            existing, unreadable = self._parse(data)
            problems = unreadable + self._verify(existing)
            if problems:
                raise LogError("%s fails verification (%s), so nothing was written. Run "
                               "'agent-cal verify' to see every problem." % (self.path, problems[0]))
            new = build(existing, self._state(existing))
            if existing:
                prev, seq = existing[-1]["entry_hash"], existing[-1]["seq"] + 1
            else:
                prev, seq = GENESIS, 0
            out, blob = [], b""
            for e in new:
                e = dict(e, fmt=LOG_FORMAT, seq=seq, prev=prev)
                e["entry_hash"] = entry_hash(e)
                blob += canonical(e) + b"\n"
                out.append(e)
                prev, seq = e["entry_hash"], seq + 1
            if data and not data.endswith(b"\n"):
                blob = b"\n" + blob  # never glue a new line onto an unterminated last line
            fh.seek(0, os.SEEK_END)
            fh.write(blob)
            fh.flush()
            os.fsync(fh.fileno())
            return out

    def _forecast_entry(self, probability, text, agent, model=None, due=None, tags=(), batch=None,
                        source="live", at=None) -> dict:
        p = parse_probability(probability)
        text = parse_text(text)
        agent = parse_name(agent, "agent", required=True)
        model = parse_name(model, "model", required=False)
        batch = parse_name(batch, "batch", required=False)
        if isinstance(tags, str):
            tags = [tags]  # one tag, not one per letter
        clean_tags = sorted({parse_name(t, "tag", required=True) for t in (tags or []) if str(t).strip()})
        if due is not None:
            due = parse_date(due)
        if source not in ("live", "import"):
            raise LogError("source must be live or import")
        entry = {"type": "forecast", "id": None, "at": None, "agent": agent, "model": model,
                 "probability": p, "text": text, "due": due, "tags": clean_tags,
                 "batch": batch, "source": source}
        if source == "import":
            if at is None:
                raise LogError("an imported forecast needs the time it was said (said_at)")
            said = parse_iso(at)
            if said > self.clock():
                raise LogError("said_at %s is in the future" % at)
            entry["said_at"] = iso(said)
        return entry

    def add_many(self, items: List[dict], allow_repeat: bool = False) -> List[dict]:
        """Validate every forecast first; write all of them or none.
        Each item: probability, text, agent, and optional model, due, tags,
        batch, source, at. Unless ``allow_repeat``, a forecast identical to one
        still open (same agent, text and probability) is refused, so retrying a
        command that already worked does not record it twice."""
        prepared = [self._forecast_entry(**it) for it in items]

        def build(existing, st):
            now = iso(self.clock())
            if not allow_repeat:
                seen_here = {}
                for e in prepared:
                    k = (e["agent"], same_claim_key(e["text"]))
                    if k in seen_here and e["source"] == "live":
                        raise LogError("the same claim appears twice in this batch (%s said %s and %s: %s). "
                                       "Nothing was recorded. Remove the repeat (a summary that restates the "
                                       "forecasts?), or pass --again if it was really asked twice."
                                       % (e["agent"], "%g%%" % (100 * seen_here[k]),
                                          "%g%%" % (100 * e["probability"]), e["text"][:80]))
                    seen_here[k] = e["probability"]
                open_keys = {(r["forecast"]["agent"], r["forecast"]["text"], r["forecast"]["probability"]): fid
                             for fid, r in st.items()
                             if r["resolution"] is None}
                for e in prepared:
                    k = (e["agent"], e["text"], e["probability"])
                    if k in open_keys:
                        raise LogError("%s already has this forecast open (id %s: %s said %s). Nothing was "
                                       "recorded. If it is really asked again, pass --again."
                                       % (self.path, open_keys[k], e["agent"], "%g%%" % (100 * e["probability"])))
            out = []
            for e in prepared:
                fid = self.new_id()
                while fid in st or any(o["id"] == fid for o in out):
                    fid = self.new_id()
                out.append(dict(e, id=fid, at=now))
            return out
        return self._write(build)

    def add(self, probability, text: str, agent: str, model: Optional[str] = None,
            due: Optional[str] = None, tags: Iterable[str] = (), batch: Optional[str] = None,
            source: str = "live", at: Optional[str] = None, allow_repeat: bool = False) -> dict:
        return self.add_many([dict(probability=probability, text=text, agent=agent, model=model,
                                   due=due, tags=tags, batch=batch, source=source, at=at)],
                             allow_repeat=allow_repeat)[0]

    @staticmethod
    def _outcome(outcome) -> str:
        if not isinstance(outcome, str):
            raise LogError("outcome must be yes, no or void, got %r" % (outcome,))
        o = outcome.strip().lower()
        o = {"y": "yes", "true": "yes", "n": "no", "false": "no"}.get(o, o)
        if o not in OUTCOMES:
            raise LogError("outcome must be yes, no or void, got %r" % (outcome,))
        return o

    def resolve(self, fid: str, outcome: str, note: Optional[str] = None,
                at: Optional[str] = None) -> dict:
        outcome = self._outcome(outcome)
        when = parse_iso(at) if at is not None else None
        self.entries()  # a clear error, and no empty file, when the log does not exist

        def build(existing, st):
            cid = self._find(st, fid, self.path)
            rec = st[cid]
            if rec["resolution"] is not None:
                r = rec["resolution"]
                raise LogError("forecast %s was already resolved %s at %s. The log is append-only; "
                               "it cannot be changed." % (cid, r.get("outcome"), r.get("at")))
            entry = {"type": "resolve", "id": cid, "outcome": outcome, "at": iso(self.clock()),
                     "note": (note or "").strip() or None}
            if when is not None:
                said = rec["forecast"].get("said_at")
                if said and when < parse_iso(said):
                    raise LogError("forecast %s: resolved_at %s is before it was said (%s)" % (cid, at, said))
                entry["resolved_at"] = iso(when)
            return [entry]
        return self._write(build)[0]

    def correct(self, fid: str, outcome: str, note: str) -> dict:
        """Replace a resolved forecast's outcome by appending a correction. The
        original resolution stays in the log; the report counts corrections."""
        outcome = self._outcome(outcome)
        note = (note or "").strip()
        if not note:
            raise LogError("a correction needs --note saying why the first outcome was wrong")
        self.entries()

        def build(existing, st):
            cid = self._find(st, fid, self.path)
            rec = st[cid]
            if rec["resolution"] is None:
                raise LogError("forecast %s is not resolved yet; use 'resolve'" % cid)
            if rec["resolution"]["outcome"] == outcome:
                raise LogError("forecast %s is already %s" % (cid, outcome))
            return [{"type": "correct", "id": cid, "outcome": outcome, "at": iso(self.clock()), "note": note}]
        return self._write(build)[0]

    def salvage_pairs(self) -> Tuple[List[Tuple[dict, Optional[dict]]], dict]:
        """Every forecast that can be rescued from this log, with its current
        outcome, ready for ``write_pairs`` into a new log (as imports: a log
        that failed verification cannot vouch for when they were written).

        Each line is judged on its own, so one unreadable line does not hide
        the lines after it. A line is used only if it is a JSON object, is
        written canonically and matches its own hash. The second value counts
        what was left out. Deleted lines, and lines edited and re-hashed,
        cannot be told apart from honest ones."""
        if self.path.is_dir():
            raise LogError("%s is a folder; --log needs a file path" % self.path)
        if not self.path.exists():
            raise LogError("no log at %s" % self.path)
        kept, left = [], {"unreadable": 0, "hash": 0, "malformed": 0, "orphan": 0, "times": 0}
        for line in self.path.read_bytes().split(b"\n"):
            if not line.strip():
                continue
            try:
                e = json.loads(line.decode("utf-8"))
                if not isinstance(e, dict):
                    raise ValueError
            except (UnicodeDecodeError, ValueError, RecursionError):
                left["unreadable"] += 1
                continue
            if line != canonical(e) or e.get("entry_hash") != entry_hash(e):
                left["hash"] += 1
            elif not well_formed(e):
                left["malformed"] += 1
            else:
                kept.append(e)
        # Apply the kept lines in file order, counting every line that changes nothing: an outcome
        # with no forecast before it, a second outcome for one forecast, a correction with nothing
        # to correct, a repeated forecast id. Those lines are intact but are not carried over.
        st: Dict[str, dict] = {}
        left["unused"] = 0
        for e in kept:
            rec = st.get(e["id"])
            if e["type"] == "forecast" and rec is None:
                st[e["id"]] = {"forecast": e, "resolution": None}
            elif e["type"] == "resolve" and rec is not None and rec["resolution"] is None:
                rec["resolution"] = e
            elif e["type"] == "correct" and rec is not None and rec["resolution"] is not None:
                rec["resolution"] = e
            elif rec is None:
                left["orphan"] += 1
            else:
                left["unused"] += 1
        out = []
        for rec in st.values():
            f, r = rec["forecast"], rec["resolution"]
            said = f.get("said_at") or f["at"]
            fields = dict(probability=float(f["probability"]), text=f["text"], agent=f["agent"],
                          model=f.get("model"), due=f.get("due"), tags=f.get("tags") or [],
                          batch=f.get("batch"), source="import", at=said)
            res = None
            if r is not None:
                when = r.get("resolved_at") or r.get("at")
                try:
                    early = parse_iso(when) < parse_iso(said)
                except LogError:
                    early = True
                if early:  # the clock stepped back between the two writes: keep the outcome, drop its time
                    when = None
                    left["times"] += 1
                note = r.get("note")
                res = {"outcome": r["outcome"], "note": note if isinstance(note, str) else None, "at": when}
            out.append((fields, res))
        return out, left

    def _resolution(self, r: dict, said_at: Optional[str]) -> dict:
        res = {"outcome": self._outcome(r["outcome"]), "note": (r.get("note") or "").strip() or None}
        if r.get("at"):
            w = parse_iso(r["at"])
            if said_at and w < parse_iso(said_at):
                raise LogError("resolved_at %s is before it was said (%s)" % (r["at"], said_at))
            if w > self.clock():
                raise LogError("resolved_at %s is in the future" % r["at"])
            res["resolved_at"] = iso(w)
        return res

    def write_pairs(self, pairs: List[Tuple[dict, Optional[dict]]],
                    outcomes: List[Tuple[str, dict]] = ()) -> List[dict]:
        """Imports: new forecasts with their optional resolutions, plus
        outcomes for forecasts already in the log and still open (id,
        resolution). Validated first, written all at once or not at all. Each
        resolution dict: outcome, note, at (resolved_at)."""
        prepared = []
        for f, r in pairs:
            e = self._forecast_entry(**f)
            prepared.append((e, self._resolution(r, e.get("said_at")) if r is not None else None))

        def build(existing, st):
            now = iso(self.clock())
            out, ids = [], set(st)
            for e, res in prepared:
                fid = self.new_id()
                while fid in ids:
                    fid = self.new_id()
                ids.add(fid)
                out.append(dict(e, id=fid, at=now))
                if res is not None:
                    out.append(dict(res, type="resolve", id=fid, at=now))
            for fid, r in outcomes:
                rec = st.get(fid)
                if rec is None or rec["resolution"] is not None:
                    raise LogError("forecast %s changed while importing; run the import again" % fid)
                res = self._resolution(r, rec["forecast"].get("said_at"))
                out.append(dict(res, type="resolve", id=fid, at=now))
            return out
        written = self._write(build)
        return [e for e in written if e["type"] == "forecast"]

    # ----- checking ------------------------------------------------------
    def verify(self, head: Optional[str] = None) -> List[str]:
        """Problems found, empty if none. With ``head`` (SEQ:HASH saved
        earlier), also fails if that entry is no longer in the log."""
        entries, unreadable = self._read()
        problems = unreadable + self._verify(entries)
        if head is not None:
            m = re.fullmatch(r"(\d+):([0-9a-f]{64})", head.strip())
            if not m:
                raise LogError("--head must look like SEQ:HASH, as printed by 'agent-cal head'")
            seq, h = int(m.group(1)), m.group(2)
            match = [e for e in entries if e.get("seq") == seq]
            if not match or match[0].get("entry_hash") != h:
                problems.append("the saved head %d:%s… is not in this log: lines were cut from the end "
                                "or the log was rewritten" % (seq, h[:12]))
        return problems

    @staticmethod
    def _verify(entries: List[dict]) -> List[str]:
        problems: List[str] = []
        prev, seen = GENESIS, {}
        for i, e in enumerate(entries):
            body = {k: v for k, v in e.items() if k not in ("_line", "_raw")}
            where = "line %d" % e["_line"]
            if e["_raw"] != canonical(body):
                problems.append("%s is not in canonical form (re-saved or edited by hand)" % where)
            if body.get("seq") != i or isinstance(body.get("seq"), bool):
                problems.append("%s has seq %r, expected %d (a line was deleted, added or moved)"
                                % (where, body.get("seq"), i))
            if body.get("prev") != prev:
                problems.append("%s does not chain to the line before it" % where)
            if body.get("fmt") != LOG_FORMAT or isinstance(body.get("fmt"), bool):
                problems.append("%s has format %r; this version reads format %d" % (where, body.get("fmt"), LOG_FORMAT))
            h = body.get("entry_hash")
            if not (isinstance(h, str) and _HEX64.match(h)) or h != entry_hash(body):
                problems.append("%s was changed after it was written (hash mismatch)" % where)
            prev = h
            try:
                parse_iso(body.get("at"))
            except LogError:
                problems.append("%s has a bad time %r" % (where, body.get("at")))
            t, cid = body.get("type"), body.get("id")
            if not (isinstance(cid, str) and _HEX12.match(cid)):
                problems.append("%s has a bad id %r" % (where, cid))
                continue
            if t == "forecast":
                if not well_formed(body):
                    problems.append("%s is a forecast without a valid probability, text or agent" % where)
                if body.get("due") is not None:
                    try:
                        parse_date(body.get("due"))
                    except LogError:
                        problems.append("%s has a bad due date %r" % (where, body.get("due")))
                if cid in seen:
                    problems.append("%s repeats forecast id %s" % (where, cid))
                    continue
                seen[cid] = False
            elif t == "resolve":
                if cid not in seen:
                    problems.append("%s resolves %s, which has no earlier forecast" % (where, cid))
                elif seen[cid]:
                    problems.append("%s resolves %s a second time" % (where, cid))
                else:
                    seen[cid] = True
                if body.get("outcome") not in OUTCOMES:
                    problems.append("%s has outcome %r (expected yes, no or void)" % (where, body.get("outcome")))
            elif t == "correct":
                if not seen.get(cid):
                    problems.append("%s corrects %s, which has no earlier resolution" % (where, cid))
                if not (isinstance(body.get("note"), str) and body["note"].strip()):
                    problems.append("%s is a correction without a note saying why" % where)
                if body.get("outcome") not in OUTCOMES:
                    problems.append("%s has outcome %r (expected yes, no or void)" % (where, body.get("outcome")))
            else:
                problems.append("%s has unknown type %r" % (where, t))
        return problems
