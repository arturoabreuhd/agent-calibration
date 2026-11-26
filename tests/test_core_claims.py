"""Every "always / never / any" sentence the documents make about the core (add, resolve, correct,
report, verify, list, head) is walked here with generated, seeded inputs, not hand-picked ones."""
import json
import random
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from agent_calibration.log import Log, LogError, canonical, entry_hash, parse_probability  # noqa: E402
from agent_calibration.report import build, markdown  # noqa: E402
from agent_calibration.score import (ALPHA, MIN_N_FOR_VERDICT, NO_FLAG, count_distribution,  # noqa: E402
                                     fold, summarize)
from test_agent_calibration import TmpCase, run_cli  # noqa: E402


def random_ps(rng, n):
    kind = rng.choice(["one", "range", "two", "any", "edges"])
    if kind == "one":
        p = round(rng.uniform(0.001, 0.999), 3)
        return [p] * n
    if kind == "range":
        lo = rng.uniform(0.0, 0.9)
        hi = rng.uniform(lo, 1.0)
        return [round(rng.uniform(lo, hi), 3) for _ in range(n)]
    if kind == "two":
        a, b = round(rng.uniform(0.01, 0.5), 2), round(rng.uniform(0.5, 0.99), 2)
        return [rng.choice((a, b)) for _ in range(n)]
    if kind == "edges":
        return [rng.choice((0.0, 1.0, 0.5, 0.01, 0.99, round(rng.random(), 2))) for _ in range(n)]
    return [round(rng.random(), 4) for _ in range(n)]


def exact_size(ps):
    """Exact chance that a calibrated agent with these stated probabilities is flagged, split by
    direction: the verdict depends only on the number of hits, whose distribution is known."""
    off, dist = count_distribution([[p] for p in ps])
    low = high = 0.0
    for i, mass in enumerate(dist):
        k = off + i
        lower = sum(dist[: i + 1])
        upper = sum(dist[i:])
        if min(1.0, 2.0 * min(lower, upper)) < ALPHA:
            if k < sum(ps):
                low += mass
            else:
                high += mass
    return low, high


class TestVerdictClaims(unittest.TestCase):
    def test_exact_size_of_both_tests_never_exceeds_the_rate(self):
        """"Each test flags a calibrated agent at most 5% of the time, at any number of forecasts":
        computed exactly, not sampled, for generated sets of stated probabilities, raw and folded."""
        rng = random.Random(1001)
        worst = 0.0
        for _ in range(500):
            n = rng.choice([10, 11, 17, 30, 64, 150, 400])
            ps = random_ps(rng, n)
            for vec in (ps, [q for q, _ in fold([(p, 0) for p in ps])[0]]):
                if len(vec) < MIN_N_FOR_VERDICT:
                    continue
                low, high = exact_size(vec)
                self.assertLessEqual(low, ALPHA / 2 + 1e-9, vec[:5])
                self.assertLessEqual(high, ALPHA / 2 + 1e-9, vec[:5])
                worst = max(worst, low + high)
        self.assertLessEqual(worst, ALPHA + 1e-9)
        self.assertGreater(worst, 0.03)  # the generator does reach the hard cases

    def test_every_cell_is_one_of_the_three_answers(self):
        """"A row gets a flag, 'no flag at this sample size' or 'too few to tell'", "no verdict under
        10 forecasts", "no output says an agent is calibrated": generated logs of every size."""
        rng = random.Random(1002)
        for _ in range(3000):
            n = rng.choice([1, 2, 5, 9, 10, 11, 25, 60])
            pairs = [(p, rng.randint(0, 1)) for p in random_ps(rng, n)]
            s = summarize(pairs)
            for key, size in (("verdict", n), ("confidence_verdict", s["confidence_n"])):
                cell = s[key]
                self.assertNotIn("calibrated", cell.lower())
                if size < MIN_N_FOR_VERDICT:
                    self.assertTrue(cell.startswith("too few to tell"), (n, cell))
                else:
                    self.assertTrue(cell.startswith(("LEANS YES", "LEANS NO", "TOO SURE", "NOT SURE ENOUGH", NO_FLAG)), cell)
                    flagged = not cell.startswith(NO_FLAG)
                    p = s["p_value"] if key == "verdict" else s["confidence_p_value"]
                    self.assertEqual(flagged, p < ALPHA, cell)

    def test_probability_text_is_stored_exactly_or_refused(self):
        """"The log never holds a probability the agent did not state": generated strings in every
        accepted and refused shape; what is accepted equals the text, digit for digit."""
        import decimal
        rng = random.Random(1003)
        accepted = 0
        for _ in range(6000):
            whole = rng.choice(["", "0", "1", "00", "7", "40", "100", "99", "250"])
            frac = "".join(rng.choice("0123456789") for _ in range(rng.choice([0, 0, 1, 2, 4, 6, 7, 9, 14])))
            sep = rng.choice([".", ".", ".", ",", ""])
            tail = rng.choice(["", "%", " %", "%%", "e-1", " ", "_"])
            lead = rng.choice(["", "", "", "-", "+", "~", " "])
            text = lead + whole + (sep + frac if frac or sep == "." else "") + tail
            try:
                p = parse_probability(text)
            except LogError:
                continue
            accepted += 1
            t = text.strip()
            pct = t.endswith("%")
            digits = t.rstrip("% ").replace(",", ".")
            want = decimal.Decimal(digits) / (100 if pct else 1)
            self.assertEqual(decimal.Decimal(repr(p)), want.normalize() if want else want, text)
            self.assertTrue(0 <= p <= 1, text)
            self.assertLessEqual(-want.normalize().as_tuple().exponent, 6, text)
            self.assertTrue(pct or "." in digits, text)  # never a bare whole number
        self.assertGreater(accepted, 300)


class TestLogClaims(TmpCase):
    def random_log(self, rng, n=None):
        ids = []
        for i in range(n or rng.randint(3, 9)):
            f = self.log.add(round(rng.uniform(0.01, 0.99), 2), "claim %d" % i, agent=rng.choice("abc"),
                             due=rng.choice([None, "2026-01-0%d" % rng.randint(1, 9)]))
            ids.append(f["id"])
        for fid in ids:
            if rng.random() < 0.7:
                self.log.resolve(fid, rng.choice(["yes", "no", "void"]))
        return ids

    def test_the_log_only_grows(self):
        """"Append-only: no code path rewrites, deletes or reorders a line", "correct keeps the first
        outcome", "a forecast identical to one still open is refused": generated sequences of every
        core command, valid and invalid; the file before each step is a prefix of the file after."""
        rng = random.Random(2001)
        for round_ in range(25):
            if self.path.exists():
                self.path.unlink()
            ids, before = [], b""
            for step in range(40):
                op = rng.choice(["add", "add", "again", "resolve", "resolve", "correct", "bad", "report", "list"])
                try:
                    if op == "add":
                        ids.append(self.log.add(round(rng.random(), 2), "c%d-%d" % (round_, step), agent="a")["id"])
                    elif op == "again" and ids:
                        st = self.log.state()
                        fid = rng.choice(ids)
                        f = st[fid]["forecast"]
                        was_open = any(r["resolution"] is None and r["forecast"]["text"] == f["text"]
                                       and r["forecast"]["probability"] == f["probability"] for r in st.values())
                        try:
                            self.log.add(f["probability"], f["text"], agent=f["agent"])
                            self.assertFalse(was_open, "an exact repeat of an open forecast was recorded")
                            ids.append(list(self.log.state())[-1])
                        except LogError:
                            self.assertTrue(was_open)
                    elif op == "resolve" and ids:
                        self.log.resolve(rng.choice(ids), rng.choice(["yes", "no", "void"]))
                    elif op == "correct" and ids:
                        fid = rng.choice(ids)
                        first = self.log.state()[fid]["resolution"]
                        self.log.correct(fid, rng.choice(["yes", "no", "void"]), note="why")
                        self.assertIn(canonical({k: v for k, v in first.items() if k not in ("_line", "_raw")}),
                                      self.path.read_bytes())
                    elif op == "bad":
                        rng.choice([lambda: self.log.add("40", "x", agent="a"),
                                    lambda: self.log.add("40%", "", agent="a"),
                                    lambda: self.log.resolve("ffffffffffff", "yes"),
                                    lambda: self.log.resolve(ids[0] if ids else "ffff", "maybe"),
                                    lambda: self.log.correct(ids[0] if ids else "ffff", "yes", note="")])()
                    elif op == "report" and self.path.exists():
                        markdown(build(self.log))
                    elif op == "list" and self.path.exists():
                        run_cli("--log", str(self.path), "list")
                except LogError:
                    pass
                after = self.path.read_bytes() if self.path.exists() else b""
                self.assertTrue(after.startswith(before), (round_, step, op))
                before = after
            self.assertEqual(self.log.verify(), [])

    def test_verify_catches_every_change_made_without_rehashing(self):
        """"verify catches lines edited, deleted, inserted or moved without recomputing the hashes
        after them", "list warns and head refuses when the log fails verify", "the log takes no more
        writes": generated logs, one generated change each. Cutting lines from the end is the
        declared exception and is not generated here."""
        rng = random.Random(2002)
        for case in range(250):
            if self.path.exists():
                self.path.unlink()
            an_id = self.random_log(rng)[0]
            lines = self.path.read_text(encoding="utf-8").splitlines()
            n = len(lines)
            kind = rng.choice(["edit", "delete", "insert", "move", "duplicate", "junk"])
            if kind == "edit":
                i = rng.randrange(n)
                e = json.loads(lines[i])
                field = rng.choice([k for k in e if k != "entry_hash"])
                old = e[field]
                e[field] = (old + 1 if isinstance(old, int) and not isinstance(old, bool) else
                            round(1 - old, 6) if isinstance(old, float) and old != 0.5 else
                            0.123 if isinstance(old, float) else
                            ["x"] if isinstance(old, list) else
                            "edited" if old is None else str(old) + "x")
                lines[i] = canonical(e).decode("utf-8")
            elif kind == "delete":
                del lines[rng.randrange(n - 1)]  # not the last line: that is a cut tail
            elif kind == "insert":
                lines.insert(rng.randrange(n + 1), lines[rng.randrange(n)])
            elif kind == "duplicate":
                i = rng.randrange(n)
                lines.insert(i, lines[i])
            elif kind == "move":
                i, j = rng.sample(range(n), 2)
                lines[i], lines[j] = lines[j], lines[i]
            else:
                lines.insert(rng.randrange(n + 1), rng.choice(['{"torn', "garbage", "[1, 2]", '"text"', "<<<<<<< HEAD"]))
            self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            where = (case, kind)
            self.assertTrue(self.log.verify(), where)
            rc, out, err = run_cli("--log", str(self.path), "verify")
            self.assertEqual(rc, 1, where)
            rc, out, err = run_cli("--log", str(self.path), "head")
            self.assertEqual((rc, out), (1, ""), where)
            rc, out, err = run_cli("--log", str(self.path), "list")
            self.assertIn("WARNING", err, where)
            self.assertNotIn("Traceback", err, where)
            rc, out, err = run_cli("--log", str(self.path), "report")
            self.assertIn("failed verification", out, where)
            size = self.path.stat().st_size
            for write in (lambda: self.log.add("30%", "new", agent="z"),
                          lambda: self.log.resolve(an_id, "yes"),
                          lambda: self.log.correct(an_id, "void", note="x")):
                with self.assertRaises(LogError, msg=where):
                    write()
            self.assertEqual(self.path.stat().st_size, size, where)

    def test_the_report_counts_what_it_does_not_score(self):
        """"Void is never scored", "open forecasts past their due date are counted", "forecasts that
        said 0% or 100% and were wrong are counted": generated logs against an independent recount."""
        rng = random.Random(2003)
        today = date(2026, 6, 1)
        for case in range(120):
            if self.path.exists():
                self.path.unlink()
            want = {"n": 0, "void": 0, "open": 0, "past": 0, "certain_wrong": 0, "hits": 0}
            for i in range(rng.randint(1, 25)):
                p = rng.choice([0.0, 1.0, round(rng.random(), 2)])
                due = rng.choice([None, "2026-05-%02d" % rng.randint(1, 28), "2026-07-%02d" % rng.randint(1, 28)])
                f = self.log.add(p, "claim %d" % i, agent=rng.choice("ab"), due=due)
                outcome = rng.choice(["yes", "no", "void", None, None])
                if outcome is None:
                    want["open"] += 1
                    want["past"] += bool(due and due < today.isoformat())
                    continue
                self.log.resolve(f["id"], outcome)
                if outcome == "void":
                    want["void"] += 1
                    continue
                want["n"] += 1
                want["hits"] += outcome == "yes"
                want["certain_wrong"] += (p == 1.0 and outcome == "no") or (p == 0.0 and outcome == "yes")
            rep = build(self.log, today=today)
            c = rep["counts"]
            self.assertEqual(rep["overall"]["n"], want["n"], case)
            self.assertEqual(rep["overall"].get("hits", 0), want["hits"], case)
            self.assertEqual((c["void"], c["open"], c["open_past_due"], c["certain_and_wrong"]),
                             (want["void"], want["open"], want["past"], want["certain_wrong"]), case)
            text = markdown(rep)
            self.assertEqual("past their due date and unresolved" in text, want["past"] > 0, case)
            self.assertEqual("said 0% or 100% and turned out wrong" in text, want["certain_wrong"] > 0, case)
            self.assertNotIn("calibrated\" (", text.replace('is not "calibrated" (', ""))


if __name__ == "__main__":
    unittest.main()
