"""One test per attack in ATTACKS.md that the main test file did not already cover."""
import json
import random
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from agent_calibration import score  # noqa: E402
from agent_calibration.importers import parse_forecast_lines  # noqa: E402
from agent_calibration.log import Log, LogError, canonical, entry_hash, parse_probability  # noqa: E402
from agent_calibration.report import build, markdown  # noqa: E402
from agent_calibration.score import ALPHA, NO_FLAG, calibration_test, summarize  # noqa: E402
from test_agent_calibration import Clock, TmpCase, run_cli  # noqa: E402

VERDICT_STARTS = ("LEANS YES", "LEANS NO", "TOO SURE", "NOT SURE ENOUGH", NO_FLAG, "too few to tell")


class TestVerdicts(unittest.TestCase):
    def test_rare_events_with_no_hits_are_not_flagged(self):
        """A01: '5%, ten times, nothing happened' is what a calibrated agent mostly sees."""
        self.assertTrue(summarize([(0.05, 0)] * 10)["verdict"].startswith(NO_FLAG))
        self.assertTrue(summarize([(0.9, 0)] * 20)["verdict"].startswith("LEANS YES"))

    def test_no_student_t_left_in_the_package(self):
        """A05: the t test and its table are gone (benchmarks/retired.py keeps a copy to measure it)."""
        for name in ("t_critical", "mean_t", "T_CRIT"):
            self.assertFalse(hasattr(score, name), name)
        for src in (ROOT / "agent_calibration").glob("*.py"):
            self.assertNotIn("retired", src.read_text(encoding="utf-8"), src.name)

    def test_rewording_never_changes_the_confidence_cell(self):
        """A03: every forecast restated as its complement gives the same confidence text."""
        rng = random.Random(5)
        for _ in range(1500):
            n = rng.choice([10, 30, 60])
            pairs = [(round(rng.uniform(0.01, 0.99), 3), rng.randint(0, 1)) for _ in range(n)]
            comp = [(round(1 - p, 3), 1 - o) for p, o in pairs]
            self.assertEqual(summarize(pairs)["confidence_verdict"], summarize(comp)["confidence_verdict"])

    def test_cluster_never_adds_a_flag(self):
        """A17: with --cluster each p-value is at least the plain one, whatever the batches are."""
        rng = random.Random(17)
        for _ in range(1500):
            n = rng.choice([10, 24, 45])
            pairs = [(round(rng.uniform(0.02, 0.98), 2), rng.randint(0, 1)) for _ in range(n)]
            cl = ["b%d" % rng.randrange(rng.choice([2, 5, 12, 20])) for _ in range(n)]
            plain, clustered = summarize(pairs), summarize(pairs, cl)
            self.assertGreaterEqual(clustered["p_value"], plain["p_value"])
            self.assertGreaterEqual(clustered["confidence_p_value"], plain["confidence_p_value"])
            for key in ("verdict", "confidence_verdict"):
                if clustered[key].startswith(("LEANS", "TOO SURE", "NOT SURE")):
                    self.assertEqual(clustered[key].split(" (")[0].split(":")[0],
                                     plain[key].split(" (")[0].split(":")[0])

    def test_report_states_power_and_never_says_calibrated(self):
        """A19, A28: no cell reads as a finding of calibration; the power is printed next to the verdicts."""
        rng = random.Random(19)
        for _ in range(1500):
            n = rng.choice([3, 10, 30, 80])
            pairs = [(round(rng.uniform(0.0, 1.0), 2), rng.randint(0, 1)) for _ in range(n)]
            cl = None if rng.random() < 0.5 else ["b%d" % rng.randrange(15) for _ in range(n)]
            s = summarize(pairs, cl)
            for cell in (s["verdict"], s["confidence_verdict"]):
                self.assertTrue(cell.startswith(VERDICT_STARTS), cell)
                self.assertNotIn("calibrated", cell.lower())
                self.assertNotIn("no clear", cell)
        text = markdown(build(Log(ROOT / "examples" / "demo-log.jsonl")))
        from agent_calibration import measured
        for n, row in measured.TEXTBOOK_TOO_SURE.items():
            self.assertIn("%.0f%%" % row["confidence"], text)
        self.assertIn('"%s" is not "calibrated"' % NO_FLAG, text)
        self.assertIn("Not tested at all", text)
        self.assertIn("%.1f%% of calibrated logs showed at least one flag" % measured.WORST_EITHER, text)

    def test_probabilities_are_never_rounded(self):
        """A30: 0.9999999 used to be stored as 1.0."""
        for bad in ("0.9999999", "0.0000001", 0.12345678, "12.34567%"):
            with self.assertRaises(LogError):
                parse_probability(bad)
        self.assertEqual(parse_probability("0.999999"), 0.999999)
        self.assertEqual(parse_probability("12.3456%"), 0.123456)
        self.assertEqual(parse_probability(1 / 4), 0.25)


class TestLogAttacks(TmpCase):
    def test_rechained_edit_passes_verify_and_fails_a_saved_head(self):
        """A06: the chain has no key. A rewritten outcome with later hashes recomputed passes
        plain verify; only a head saved outside the log catches it."""
        a = self.log.add("80%", "a", agent="x")
        b = self.log.add("80%", "b", agent="x")
        self.log.resolve(a["id"], "no")
        self.log.resolve(b["id"], "no")
        head = self.log.head()
        forged, prev = [], "0" * 64
        for line in self.path.read_text(encoding="utf-8").splitlines():
            e = json.loads(line)
            if e["type"] == "resolve":
                e["outcome"] = "yes"
            e["prev"] = prev
            e["entry_hash"] = entry_hash(e)
            prev = e["entry_hash"]
            forged.append(canonical(e).decode("utf-8"))
        self.path.write_text("\n".join(forged) + "\n", encoding="utf-8")
        self.assertEqual(self.log.verify(), [])
        self.assertEqual(len(self.log.verify(head=head)), 1)

    def test_clock_stepping_back_does_not_break_verify(self):
        """A16."""
        times = [datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)]
        log = Log(self.path, clock=lambda: times[0])
        f = log.add("30%", "a", agent="x")
        times[0] -= timedelta(hours=5)
        log.add("30%", "b", agent="x")
        log.resolve(f["id"], "yes")
        self.assertEqual(log.verify(), [])

    def test_unknown_format_number_fails_verify(self):
        """A33."""
        self.log.add("30%", "a", agent="x")
        e = json.loads(self.path.read_text(encoding="utf-8"))
        e["fmt"] = 2
        e["entry_hash"] = entry_hash(e)
        self.path.write_bytes(canonical(e) + b"\n")
        self.assertTrue(any("format" in p for p in self.log.verify()))
        with self.assertRaises(LogError):
            self.log.add("30%", "b", agent="x")

    def test_certain_and_wrong_is_called_out(self):
        """A29: a 100% forecast that failed is impossible under the null; the report says so."""
        f = self.log.add("100%", "sure thing", agent="x")
        self.log.resolve(f["id"], "no")
        g = self.log.add("0%", "never", agent="x")
        self.log.resolve(g["id"], "no")
        text = markdown(build(self.log))
        self.assertIn("1 forecast(s) said 0% or 100% and turned out wrong", text)
        self.assertEqual(build(self.log)["counts"]["certain_and_wrong"], 1)

    def test_report_marks_imports_as_experimental(self):
        f = self.log.add("30%", "imported", agent="x", source="import", at="2026-01-01T00:00:00Z")
        self.log.resolve(f["id"], "no")
        g = self.log.add("30%", "live", agent="x")
        self.log.resolve(g["id"], "no")
        text = markdown(build(self.log))
        self.assertIn("**Experimental, outside the verdict guarantee:** 1 imported forecast(s) are scored", text)
        self.assertNotIn("Experimental", markdown(build(self.log, live_only=True)))
        self.assertIn("**Experimental, outside the verdict guarantee:** `--cluster batch`",
                      markdown(build(self.log, cluster="batch")))

    def test_report_has_no_doubled_percent_sign(self):
        """A23."""
        for i in range(12):
            f = self.log.add("30%", "c%d" % i, agent="x", batch="b%d" % i)
            self.log.resolve(f["id"], "no")
        for kw in ({}, {"cluster": "batch"}, {"by": ("tag", "batch", "source")}):
            self.assertNotIn("%%", markdown(build(self.log, **kw)))
        rc, out, err = run_cli("--log", str(self.path), "report")
        self.assertNotIn("%%", out)


class TestCaptureAttacks(unittest.TestCase):
    def test_near_miss_forecast_lines_are_not_skipped(self):
        """A31: other spellings are recorded if they state one number, and stop the capture if not."""
        got, problems = parse_forecast_lines("My forecast: 30% | x\nForecast — 45% | y\n")
        self.assertEqual([g["probability"] for g in got], [0.3, 0.45])
        self.assertEqual(problems, [])
        for bad in ("FORECASTS: 30% | x", "Forecasts: 30% | x and 40% | y", "our forecast is 3 of 5 | maybe",
                    "forecast (30%) | x", "Final Forecast: <40% for the suite", "Forecast: 30% chance it passes"):
            got, problems = parse_forecast_lines(bad)
            self.assertEqual(got, [], bad)
            self.assertEqual(len(problems), 1, bad)
        got, problems = parse_forecast_lines("Our forecast is that it works.\nThe forecast changed twice.\n")
        self.assertEqual((got, problems), ([], []))

    def test_capture_records_only_what_the_line_states(self):
        """A21: seeded fuzz. Whenever a line is recorded, the text between the word and the first
        '|' is, after markup and one separator, exactly one probability, and it is the one stored."""
        rng = random.Random(21)
        lead = ["", "- ", "1. ", "> ", "### ", "| ", "`", "**", "  * ", "My ", "Final "]
        word = ["FORECAST", "forecast", "Forecast", "FORECASTS", "**FORECAST**", "`FORECAST`"]
        sep = [": ", ":", " = ", " - ", " — ", " ", "", ": - ", " -", ": >", ": <", ": ~", ": ≥", ": about ",
               ": +", ": ≈", ":  ", ": (", ": p="]
        num = ["40%", "0.4", "40 %", ".05", "7.5%", "100%", "0,4", "40", "1", "140%", "40-60%", "40% 50%",
               "4e-1", "40%)", "forty", "0.1234567", "٤٠%", "", "40%%"]
        mid = [" | ", "| ", " |", "|", " ", " || "]
        tail = ["the suite passes", "x | y", "", "a; FORECAST: 30% | b", "it is 90% likely", "`code`"]
        recorded = skipped = 0
        for _ in range(6000):
            line = rng.choice(lead) + rng.choice(word) + rng.choice(sep) + rng.choice(num) + rng.choice(mid) + rng.choice(tail)
            got, problems = parse_forecast_lines(line)
            self.assertLessEqual(len(got), 1, line)
            if not got and not problems:
                # skipped only when the word forecast(s) does not stand alone, or there is no digit,
                # or there is neither a "|" nor a "forecast:" label
                self.assertIsNone(re.search(r"(?<![A-Za-z])FORECAST(?![A-Za-z])", line), line)
                alone = re.search(r"(?<![A-Za-z])forecast", line, re.I)
                self.assertTrue(alone is None or not re.search(r"[0-9]", line) or
                                ("|" not in line and not re.search(r"forecast[a-z]*[*_`]*\s*[:=]", line, re.I)), line)
                skipped += 1
                continue
            self.assertEqual(len(got) + len(problems), 1, line)
            if not got:
                continue
            recorded += 1
            m = re.search(r"forecast", line, re.IGNORECASE)
            self.assertEqual(len(re.findall(r"forecast", line, re.IGNORECASE)), 1, line)
            self.assertFalse(line[m.end():m.end() + 1].isalpha(), line)  # not FORECASTS
            between = line[m.end():line.index("|", m.end())].strip(" \t*_`")
            between = re.sub(r"^(?:[:=]|[-–—](?=\s))", "", between).strip(" \t*_`")
            self.assertEqual(parse_probability(between), got[0]["probability"], line)
        self.assertGreater(recorded, 300)


class TestRound3(TmpCase):
    """Findings of the third blind review (ATTACKS.md A36 to A43)."""

    def test_list_and_head_say_when_the_log_was_cut(self):
        """A36: three forecasts, a junk line after the first; list showed one with no warning."""
        for i in range(3):
            self.log.add("30%", "c%d" % i, agent="a")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        lines.insert(1, '{"torn')
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for argv in (["list"], ["list", "--open"], ["list", "--json"]):
            rc, out, err = run_cli("--log", str(self.path), *argv)
            self.assertEqual(rc, 0)
            self.assertIn("WARNING", err)
            self.assertIn("forecasts may be missing", err)
        rc, out, err = run_cli("--log", str(self.path), "head")
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("no head worth saving", err)
        self.log2 = Log(self.dir / "ok.jsonl", clock=Clock())
        self.log2.add("30%", "x", agent="a")
        rc, out, err = run_cli("--log", str(self.dir / "ok.jsonl"), "list")
        self.assertNotIn("WARNING", err)

    def test_a_forecast_repeated_inside_one_reply_is_refused(self):
        """A37: a closing summary that restates the forecasts doubled them."""
        reply = self.dir / "r.md"
        reply.write_text("FORECAST: 30% | the patch fixes test_parse\nFORECAST: 80% | lint stays clean\n\n"
                         "## Summary\n- FORECAST: 30% | the patch fixes test_parse\n", encoding="utf-8")
        rc, out, err = run_cli("--log", str(self.path), "capture", str(reply), "--agent", "s")
        self.assertEqual(rc, 1)
        self.assertIn("appears twice", err)
        self.assertFalse(self.path.exists() and self.path.read_text())
        rc, out, err = run_cli("--log", str(self.path), "capture", str(reply), "--agent", "s", "--again")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.log.state()), 3)

    def test_wrapped_or_split_claims_are_refused(self):
        """A38: a claim that wraps onto the next line, or holds a Unicode line separator, was cut."""
        got, problems = parse_forecast_lines("FORECAST: 70% | all tests pass on the first run after\n"
                                             "  the patch is applied and the linter is clean\n")
        self.assertEqual(got, [])
        self.assertIn("claim may continue there", problems[0][2])
        got, problems = parse_forecast_lines("- FORECAST: 70% | a\n  - FORECAST: 20% | b\n\n  1. next\n")
        self.assertEqual((len(got), problems), (2, []))
        for sep in ("\u2028", "\x0b", "\x1c", "\x85"):
            got, _ = parse_forecast_lines("FORECAST: 30%% | tests pass%sand lint is clean" % sep)
            self.assertEqual(len(got), 1)
            self.assertIn("and lint is clean", got[0]["text"])  # not cut here...
            with self.assertRaises(LogError):  # ...and refused when recorded
                self.log.add(got[0]["probability"], got[0]["text"], agent="a")

    def test_other_spellings_of_the_word_stop_the_capture(self):
        """A39: 'Forecasting: 60% | b' next to a valid line was dropped in silence."""
        for bad in ("Forecasting: 60% | b", "Forecasted: 30% | x", "forecasting 60% | b"):
            got, problems = parse_forecast_lines("FORECAST: 30% | a\n" + bad + "\n")
            self.assertEqual(len(got), 1, bad)
            self.assertEqual(len(problems), 1, bad)

    def test_salvage_leaves_out_lines_that_fail_their_own_hash(self):
        """A40: a hand-edited outcome was carried into a new log that then verified."""
        a = self.log.add("90%", "release ships friday", agent="a")
        self.log.resolve(a["id"], "no")
        b = self.log.add("20%", "untouched", agent="a")
        self.log.resolve(b["id"], "no")
        text = self.path.read_text(encoding="utf-8")
        self.path.write_text(text.replace('"outcome":"no"', '"outcome":"yes"', 1), encoding="utf-8")
        self.assertTrue(self.log.verify())
        new = self.dir / "new.jsonl"
        rc, out, err = run_cli("--log", str(self.path), "salvage", "--to", str(new))
        self.assertEqual(rc, 3)  # a line was left out: not a clean exit
        self.assertIn("1 line(s) that do not match their own hash", out)
        self.assertIn("WARNING: lines were left out", out)
        st = {r["forecast"]["text"]: r["resolution"] for r in Log(new).state().values()}
        self.assertIsNone(st["release ships friday"])  # the edited outcome is not carried over
        self.assertEqual(st["untouched"]["outcome"], "no")

    def test_reimport_with_a_changed_outcome_is_reported(self):
        """A41: the row was counted as 'already in the log' and the change was lost without a word."""
        head = "agent,probability,text,outcome,said_at\n"
        c = self.dir / "c.csv"
        c.write_text(head + "bot,0.3,claim one,yes,2026-01-01T00:00:00Z\n", encoding="utf-8")
        run_cli("--log", str(self.path), "import", "--csv", str(c))
        c.write_text(head + "bot,0.3,claim one,no,2026-01-01T00:00:00Z\n", encoding="utf-8")
        rc, out, err = run_cli("--log", str(self.path), "import", "--csv", str(c))
        self.assertEqual(rc, 0)
        self.assertIn("WARNING: 1 of those row(s) carry an outcome different", out)
        fid = list(self.log.state())[0]
        self.assertIn(fid, out)
        self.assertEqual(self.log.state()[fid]["resolution"]["outcome"], "yes")
        c.write_text(head + "bot,0.3,claim one,yes,2026-01-01T00:00:00Z\n", encoding="utf-8")
        rc, out, err = run_cli("--log", str(self.path), "import", "--csv", str(c))
        self.assertNotIn("WARNING", out)

    def test_closed_pipe_is_quiet(self):
        """A42: 'list | true' printed 'Exception ignored ... BrokenPipeError' and exited 120."""
        import os
        import subprocess
        for i in range(3):
            self.log.add("30%", "c%d" % i, agent="a")
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        for cmd in ("list", "report"):
            r = subprocess.run("set -o pipefail; %s -m agent_calibration --log '%s' %s | true"
                               % (sys.executable, self.path, cmd), shell=True, executable="/bin/bash",
                               env=env, capture_output=True)
            self.assertEqual(r.stderr, b"", cmd)
            self.assertEqual(r.returncode, 0, cmd)

    def test_api_edges(self):
        """A43: a tag given as one string became one tag per letter; resolve(id, True) raised AttributeError;
        a sealbook probability of a bare 1 was read as certainty."""
        f = self.log.add("30%", "x", agent="a", tags="urgent")
        self.assertEqual(f["tags"], ["urgent"])
        with self.assertRaises(LogError):
            self.log.resolve(f["id"], True)
        from agent_calibration.importers import import_seal
        import hashlib
        book = self.dir / "book"
        (book / "claims").mkdir(parents=True)
        raw = json.dumps({"kind": "prediction", "probability": 1, "text": "t", "author": "s"}).encode()
        cid = hashlib.sha256(raw).hexdigest()[:12]
        (book / "claims" / (cid + ".json")).write_bytes(raw)
        (book / "ledger.jsonl").write_text(
            json.dumps({"type": "seal", "id": cid, "at": "2026-01-01T00:00:00Z", "visibility": "public"}) + "\n"
            + json.dumps({"type": "resolve", "id": cid, "outcome": "yes", "at": "2026-01-02T00:00:00Z"}) + "\n",
            encoding="utf-8")
        with self.assertRaises(LogError):
            import_seal(self.log, book)


class TestExperimentalNotice(TmpCase):
    def test_experimental_commands_say_so(self):
        """capture, salvage, import and --cluster print EXPERIMENTAL on standard error, whether they
        succeed or fail; the report carries it in its text and its JSON."""
        f = self.log.add("30%", "x", agent="a", batch="b")
        self.log.resolve(f["id"], "no")
        reply = self.dir / "r.txt"
        reply.write_text("FORECAST: 30% | y\n", encoding="utf-8")
        bad = self.dir / "bad.txt"
        bad.write_text("FORECAST: >30% | y\n", encoding="utf-8")
        c = self.dir / "c.csv"
        c.write_text("agent,probability,text,outcome,said_at\nbot,0.3,z,yes,2026-01-01T00:00:00Z\n", encoding="utf-8")
        for argv in (["capture", str(reply), "--agent", "a"], ["capture", str(bad), "--agent", "a"],
                     ["import", "--csv", str(c)], ["import", "--csv", str(self.dir / "missing.csv")],
                     ["salvage", "--to", str(self.dir / "n.jsonl")], ["salvage", "--to", str(self.path)],
                     ["report", "--cluster", "batch"], ["report", "--cluster", "batch", "--json"]):
            rc, out, err = run_cli("--log", str(self.path), *argv)
            self.assertIn("EXPERIMENTAL", err, argv)
        for argv in (["add", "30%", "w", "--agent", "a"], ["list"], ["report"], ["verify"], ["head"]):
            rc, out, err = run_cli("--log", str(self.path), *argv)
            self.assertNotIn("EXPERIMENTAL", err, argv)
        rc, out, err = run_cli("--log", str(self.path), "report", "--cluster", "batch", "--json")
        self.assertEqual(len(json.loads(out)["experimental"]), 2)  # --cluster, and the imported forecast
        rc, out, err = run_cli("--log", str(self.path), "report", "--live-only", "--json")
        self.assertEqual(json.loads(out)["experimental"], [])
        rc, out, err = run_cli("--log", str(self.path), "report")
        self.assertIn("**Experimental, outside the verdict guarantee:** 1 imported forecast(s)", out)


class TestRound4(TmpCase):
    """Findings of the fourth blind review (ATTACKS.md A47 on)."""

    def test_no_probability_is_rounded_however_close(self):
        """A47: 0.9999999999999 was stored as 100%; the check had a tolerance."""
        for bad in ("0.9999999999999", "0.00000000001%", "0.0000000000001", "99.99999999999%", "0.1234567",
                    0.9999999999999, 1e-13, 0.1 + 0.2, "0.30000000000000004"):
            with self.assertRaises(LogError, msg=repr(bad)):
                parse_probability(bad)
        for good, want in (("0.999999", 0.999999), ("99.9999%", 0.999999), ("0.000001", 0.000001), (0.3, 0.3),
                           ("100%", 1.0), ("0%", 0.0), ("1.000000", 1.0), ("40.0000%", 0.4), ("0,4", 0.4)):
            self.assertEqual(parse_probability(good), want)
        rc, out, err = run_cli("--log", str(self.path), "add", "0.9999999999999", "deploy succeeds", "--agent", "a")
        self.assertEqual(rc, 1)
        self.assertFalse(self.path.exists())  # and a refused first write leaves no empty log
        c = self.dir / "c.csv"
        c.write_text("agent,probability,text,outcome,said_at\na,0.9999999999999,x,no,2026-01-01T00:00:00Z\n")
        rc, out, err = run_cli("--log", str(self.path), "import", "--csv", str(c))
        self.assertEqual(rc, 1)
        got, problems = parse_forecast_lines("FORECAST: 0.00000000001% | the cache is ever wrong")
        self.assertEqual((got, len(problems)), ([], 1))
        rng = random.Random(47)
        for _ in range(3000):  # whatever is accepted is stored exactly as written
            digits = rng.randint(1, 16)
            text = "0." + "".join(rng.choice("0123456789") for _ in range(digits))
            try:
                p = parse_probability(text)
            except LogError:
                self.assertGreater(len(text.rstrip("0")) - 2, 6, text)
                continue
            self.assertEqual(p, float(text))
            self.assertLessEqual(len(text.rstrip("0")) - 2, 6, text)

    def test_salvage_keeps_intact_lines_after_a_bad_one_and_counts_what_it_drops(self):
        """A48: a junk line in the middle made salvage drop every line after it, with no count."""
        ids = [self.log.add("30%", "claim %d" % i, agent="a")["id"] for i in range(6)]
        for i in ids:
            self.log.resolve(i, "no")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        for at in (2, 9):
            lines.insert(at, '{"torn')
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        new = self.dir / "new.jsonl"
        rc, out, err = run_cli("--log", str(self.path), "salvage", "--to", str(new))
        self.assertEqual(rc, 3)
        self.assertIn("EXPERIMENTAL", err)
        st = Log(new).state()
        self.assertEqual(len(st), 6)
        self.assertEqual([r["resolution"]["outcome"] for r in st.values()], ["no"] * 6)
        self.assertIn("copied 6 forecast(s) (0 still open)", out)
        self.assertIn("2 line(s) that are not readable JSON", out)
        self.assertIn("WARNING: lines were left out", out)
        self.assertEqual(Log(new).verify(), [])

    def test_salvage_after_the_clock_stepped_back_and_with_odd_notes(self):
        """A49: one resolution dated before its forecast blocked the whole salvage; a note that is not
        text made it print a traceback."""
        from datetime import datetime, timedelta, timezone
        t = [datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)]
        log = Log(self.path, clock=lambda: t[0])
        f = log.add("30%", "a", agent="x")
        g = log.add("30%", "b", agent="x")
        t[0] -= timedelta(hours=5)
        log.resolve(f["id"], "yes")
        log.resolve(g["id"], "no")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        e = json.loads(lines[-1])
        e["note"] = 5
        e["entry_hash"] = entry_hash(e)
        lines[-1] = canonical(e).decode("utf-8")
        self.path.write_text("\n".join(lines) + "\n" + '{"torn', encoding="utf-8")
        new = self.dir / "new.jsonl"
        rc, out, err = run_cli("--log", str(self.path), "salvage", "--to", str(new))
        self.assertEqual(rc, 3)  # the torn line
        self.assertNotIn("Traceback", err)
        self.assertIn("2 outcome(s) were kept without their time", out)
        self.assertEqual(sorted(r["resolution"]["outcome"] for r in Log(new).state().values()), ["no", "yes"])

    def test_retry_after_salvage_is_still_refused(self):
        """A50: the duplicate guard looked only at live forecasts; salvage marks everything imported."""
        reply = self.dir / "r.txt"
        reply.write_text("FORECAST: 30% | ok\nFORECAST: 40% | second\n", encoding="utf-8")
        run_cli("--log", str(self.path), "capture", str(reply), "--agent", "b")
        with open(self.path, "ab") as fh:
            fh.write(b'{"torn')
        new = self.dir / "new.jsonl"
        run_cli("--log", str(self.path), "salvage", "--to", str(new))
        rc, out, err = run_cli("--log", str(new), "capture", str(reply), "--agent", "b")
        self.assertEqual(rc, 1)
        self.assertIn("already has this forecast open", err)
        self.assertEqual(len(Log(new).state()), 2)

    def test_any_indented_line_after_a_forecast_stops_the_capture(self):
        """A51: a continuation that looked like a list item or a quote, held the word forecast, or was
        indented with other spaces, let the cut claim through."""
        for cont in ("  30. and no rollback is needed", "  > 200 ms after the deploy",
                     "  forecast dashboard stays stale", "  - 5 per run", "\u00a0\u00a0and more", "\tand more",
                     "    * item"):
            got, problems = parse_forecast_lines("FORECAST: 40% | the release ships before June\n" + cont + "\n")
            self.assertEqual(got, [], cont)
            self.assertEqual(len(problems), 1, cont)
        got, problems = parse_forecast_lines("- FORECAST: 40% | a\n  - FORECAST: 30% | b\n  - forecast: 20% | c\n"
                                             "\nnotes are fine here\n")
        self.assertEqual(([g["probability"] for g in got], problems), ([0.4, 0.3, 0.2], []))

    def test_the_claim_is_stored_as_written(self):
        """A52: trailing _ * ` and | were stripped from every claim."""
        cases = {"FORECAST: 30% | no change is needed in __init__": "no change is needed in __init__",
                 "FORECAST: 60% | CI passes for tests/*": "CI passes for tests/*",
                 "FORECAST: 50% | the fix is in `parse_args`": "the fix is in `parse_args`",
                 "- FORECAST: 50% | a or b |": "a or b |",
                 "`FORECAST: 70% | wrapped in backticks`": "wrapped in backticks",
                 "**FORECAST: 70% | wrapped in bold**": "wrapped in bold",
                 "- **FORECAST**: 15% | uses **kwargs": "uses **kwargs",
                 "`FORECAST: 70% | runs `make test``": "runs `make test`",
                 "| FORECAST: 42% | a table cell | reviewer |": "a table cell"}
        for line, want in cases.items():
            got, problems = parse_forecast_lines(line)
            self.assertEqual(problems, [], line)
            self.assertEqual(got[0]["text"], want, line)

    def test_restated_quoted_and_withdrawn_lines_stop_the_capture(self):
        """A53, A54: a forecast restated with a full stop or a capital, or at another probability, was
        recorded twice; quoted, struck-through and placeholder lines were recorded as the agent's own."""
        for second in ("- **FORECAST: 30% | the patch fixes test_parse.**", "FORECAST: 30% | The patch  fixes test_parse",
                       "FORECAST: 60% | the patch fixes test_parse"):
            reply = self.dir / "r.md"
            reply.write_text("FORECAST: 30% | the patch fixes test_parse\n\n## Summary\n" + second + "\n",
                             encoding="utf-8")
            rc, out, err = run_cli("--log", str(self.path), "capture", str(reply), "--agent", "s")
            self.assertEqual(rc, 1, second)
            self.assertIn("same claim appears twice", err)
            self.assertEqual(self.path.read_bytes() if self.path.exists() else b"", b"", second)
        for bad in ("> FORECAST: 90% | tests pass (the other agent said this)", "~~FORECAST: 85% | tests pass~~ withdrawn",
                    "You asked for lines like `FORECAST: 30% | <claim>`.",
                    "FORECAST: <probability, e.g. 30%> | <claim a stranger could check>"):
            got, problems = parse_forecast_lines(bad + "\nFORECAST: 20% | tests pass\n")
            self.assertEqual([g["probability"] for g in got], [0.2], bad)
            self.assertEqual(len(problems), 1, bad)

    def test_long_lines_and_short_rows_are_refused(self):
        """A55: a very long run of spaces made capture slow; a CSV row cut short was imported as open;
        a sealbook entry with no commitment skipped the check of its claim file."""
        import time
        t0 = time.time()
        got, problems = parse_forecast_lines("FORECAST:" + " " * 200000 + "30% | x")
        self.assertEqual((got, len(problems)), ([], 1))
        self.assertLess(time.time() - t0, 2.0)
        c = self.dir / "c.csv"
        c.write_text("agent,probability,text,outcome,said_at\na,0.3,x\n", encoding="utf-8")
        rc, out, err = run_cli("--log", str(self.path), "import", "--csv", str(c))
        self.assertEqual(rc, 1)
        self.assertIn("cut short", err)
        import hashlib
        from agent_calibration.importers import import_seal
        book = self.dir / "book"
        (book / "claims").mkdir(parents=True)
        raw = json.dumps({"kind": "prediction", "probability": 0.99, "text": "t", "author": "s"}).encode()
        cid = hashlib.sha256(raw).hexdigest()[:12]
        (book / "claims" / (cid + ".json")).write_bytes(raw)
        for seal in ({"type": "seal", "id": cid, "at": "2026-01-01T00:00:00Z"},
                     {"type": "seal", "id": cid, "at": "2026-01-01T00:00:00Z", "commitment": None}):
            (book / "ledger.jsonl").write_text(
                json.dumps(seal) + "\n" + json.dumps({"type": "resolve", "id": cid, "outcome": "yes",
                                                      "at": "2026-01-02T00:00:00Z"}) + "\n", encoding="utf-8")
            with self.assertRaises(LogError) as cm:
                import_seal(self.log, book)
            self.assertIn("no commitment", str(cm.exception))

    def test_a_closed_pipe_keeps_the_exit_code_of_verify(self):
        """A56: 'verify | true' exited zero on a log that fails verification."""
        import os
        import subprocess
        self.log.add("30%", "a", agent="x")
        with open(self.path, "ab") as fh:
            fh.write(b'{"torn\n')
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        r = subprocess.run("set -o pipefail; %s -m agent_calibration --log '%s' verify | true"
                           % (sys.executable, self.path), shell=True, executable="/bin/bash", env=env,
                           capture_output=True)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stderr, b"")


class TestRound5(TmpCase):
    """Findings of the fifth blind review (ATTACKS.md A59 on)."""

    def test_writers_racing_on_a_new_log_lose_nothing(self):
        """A60: a refused first write removed the empty file while another writer held it, and that
        writer's forecast was lost though it got an id. Refused and accepted writes start together
        on a log that does not exist yet; every id that was printed must be in the log."""
        import os
        import subprocess
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        base = [sys.executable, "-m", "agent_calibration"]
        for trial in range(12):
            log = self.dir / ("race%d.jsonl" % trial)
            procs = []
            for i in range(6):
                if i % 2:  # refused inside the write: the same claim twice in one batch
                    procs.append(subprocess.Popen(base + ["--log", str(log), "capture", "-", "--agent", "r%d" % i],
                                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                  stderr=subprocess.PIPE, env=env))
                else:
                    procs.append(subprocess.Popen(base + ["--log", str(log), "add", "30%", "claim %d" % i,
                                                          "--agent", "w%d" % i, "--quiet"],
                                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                  stderr=subprocess.PIPE, env=env))
            ids = []
            for i, pr in enumerate(procs):
                out, err = pr.communicate(b"FORECAST: 30% | same\nFORECAST: 40% | same\n" if i % 2 else None)
                if i % 2:
                    self.assertEqual(pr.returncode, 1, err)
                else:
                    self.assertEqual(pr.returncode, 0, err)
                    ids.append(out.decode().strip())
            st = Log(log).state()
            self.assertEqual(sorted(st), sorted(ids), trial)
            self.assertEqual(Log(log).verify(), [], trial)

    def test_a_refused_first_write_never_removes_the_log_file(self):
        with self.assertRaises(LogError):
            self.log.add_many([dict(probability="30%", text="same", agent="a"),
                               dict(probability="40%", text="same", agent="a")])
        self.assertTrue(self.path.exists())
        self.assertEqual(self.path.read_bytes(), b"")
        self.log.add("30%", "x", agent="a")
        self.assertEqual(self.log.verify(), [])

    def test_salvage_counts_intact_lines_it_does_not_use(self):
        """A61: two copies of a log joined (the same forecast resolved twice), or an outcome above
        its forecast: intact lines were dropped, the count said zero and the exit code was zero."""
        f = self.log.add("30%", "x", agent="a")
        g = self.log.add("30%", "y", agent="a")
        self.log.resolve(f["id"], "yes")
        lines = self.path.read_text(encoding="utf-8").splitlines()
        copy = self.dir / "copy.jsonl"
        copy.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
        Log(copy, clock=self.log.clock).resolve(f["id"], "no", note="CI log: 3 errors")
        joined = self.dir / "joined.jsonl"
        joined.write_text("\n".join(lines + [copy.read_text(encoding="utf-8").splitlines()[-1]]) + "\n",
                          encoding="utf-8")
        rc, out, err = run_cli("--log", str(joined), "salvage", "--to", str(self.dir / "n1.jsonl"))
        self.assertEqual(rc, 3)
        self.assertIn("1 intact line(s) that conflict with an earlier line", out)
        self.assertIn("WARNING: lines were left out", out)
        moved = self.dir / "moved.jsonl"
        moved.write_text("\n".join([lines[2], lines[0], lines[1]]) + "\n", encoding="utf-8")
        rc, out, err = run_cli("--log", str(moved), "salvage", "--to", str(self.dir / "n2.jsonl"))
        self.assertEqual(rc, 3)
        self.assertIn("1 outcome line(s) with no forecast before them", out)
        rng = random.Random(61)  # generated: any shuffle or duplication that loses a line is counted
        for trial in range(60):
            p = self.dir / ("s%d.jsonl" % trial)
            body = list(lines)
            rng.shuffle(body)
            body += [rng.choice(lines) for _ in range(rng.randint(0, 2))]
            p.write_text("\n".join(body) + "\n", encoding="utf-8")
            new = self.dir / ("s%d-new.jsonl" % trial)
            rc, out, err = run_cli("--log", str(p), "salvage", "--to", str(new))
            carried = sum(1 + (r["resolution"] is not None) for r in Log(new).state().values())
            self.assertEqual(rc, 0 if carried == len(body) else 3, (trial, out))

    def test_json_report_of_a_broken_log_carries_a_warning(self):
        """A62."""
        self.log.add("30%", "x", agent="a")
        rc, out, err = run_cli("--log", str(self.path), "report", "--json")
        self.assertIsNone(json.loads(out)["warning"])
        with open(self.path, "ab") as fh:
            fh.write(b'{"torn\n')
        rc, out, err = run_cli("--log", str(self.path), "report", "--json")
        self.assertIn("failed verification", json.loads(out)["warning"])


if __name__ == "__main__":
    unittest.main()
