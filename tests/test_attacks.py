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
                alone = re.search(r"(?<![A-Za-z])forecasts?(?![A-Za-z])", line, re.I)
                self.assertTrue(alone is None or not re.search(r"[0-9]", line) or
                                ("|" not in line and not re.search(r"forecasts?[*_`]*\s*[:=]", line, re.I)), line)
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


if __name__ == "__main__":
    unittest.main()
