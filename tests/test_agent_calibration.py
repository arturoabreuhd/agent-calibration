import csv
import io
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent_calibration.cli import main  # noqa: E402
from agent_calibration.importers import import_csv, import_seal, parse_forecast_lines  # noqa: E402
from agent_calibration.log import Log, LogError, entry_hash, canonical, parse_probability  # noqa: E402
from agent_calibration.report import build, markdown  # noqa: E402
from agent_calibration.score import (ALPHA, brier, calibration_test, count_distribution,  # noqa: E402
                                     poisson_binomial, reliability_table, summarize, wilson)


class Clock:
    def __init__(self, start=datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)):
        self.t = start

    def __call__(self):
        self.t += timedelta(minutes=1)
        return self.t


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = main(list(argv))
    return rc, out.getvalue(), err.getvalue()


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "log.jsonl"
        self.log = Log(self.path, clock=Clock())

    def tearDown(self):
        self.tmp.cleanup()


class TestProbability(unittest.TestCase):
    def test_accepted_forms(self):
        for v, want in [(0.4, 0.4), ("0.4", 0.4), ("40%", 0.4), ("40 %", 0.4), ("0,4", 0.4),
                        ("12.5%", 0.125), (0.0, 0.0), (1.0, 1.0), ("1.0", 1.0), (".05", 0.05),
                        ("100%", 1.0)]:
            self.assertAlmostEqual(parse_probability(v), want, msg=repr(v))

    def test_refused_forms(self):
        for v in ["40", "150", "1", "0", 1, 0, "-0.1", "-0%", "101%", "nan", "maybe", "", True,
                  "1,000.5", "1,000", "1_0%", "1e-1"]:
            with self.assertRaises(LogError, msg=repr(v)):
                parse_probability(v)


class TestLog(TmpCase):
    def test_add_resolve_verify_roundtrip(self):
        f = self.log.add("30%", "tests pass", agent="rev", model="m1")
        self.log.resolve(f["id"][:6], "no", note="pytest: 2 failed")
        self.assertEqual(self.log.verify(), [])
        st = self.log.state()[f["id"]]
        self.assertEqual(st["resolution"]["outcome"], "no")

    def test_double_resolution_refused(self):
        f = self.log.add(0.3, "x", agent="a")
        self.log.resolve(f["id"], "yes")
        with self.assertRaises(LogError):
            self.log.resolve(f["id"], "no")

    def test_edge_inputs_give_clear_errors(self):
        with self.assertRaises(LogError):
            self.log.add(0.3, "   ", agent="a")
        with self.assertRaises(LogError):
            self.log.add(0.3, "x", agent="")
        with self.assertRaises(LogError):
            self.log.add(0.3, "x", agent="a", due="31/12/2026")
        with self.assertRaises(LogError):
            self.log.add(0.3, "x", agent="a", due="2026-02-30")
        with self.assertRaises(LogError):
            self.log.add(0.3, "x", agent="bad\nname")
        f = self.log.add(0.3, "x", agent="a")
        with self.assertRaises(LogError):
            self.log.resolve(f["id"], "maybe")
        with self.assertRaises(LogError):
            self.log.resolve("zzzz", "yes")

    def test_missing_log_and_folder(self):
        with self.assertRaises(LogError):
            Log(self.dir / "nope.jsonl").entries()
        with self.assertRaises(LogError):
            Log(self.dir).entries()

    def test_add_many_is_all_or_nothing(self):
        self.log.add(0.3, "first", agent="a")
        before = self.path.read_bytes()
        with self.assertRaises(LogError):
            self.log.add_many([dict(probability=0.1, text="ok", agent="a"),
                               dict(probability=0.2, text="z" * 2001, agent="a")])
        self.assertEqual(self.path.read_bytes(), before)

    def test_unterminated_last_line_is_not_glued(self):
        self.log.add(0.3, "x", agent="a")
        self.path.write_bytes(self.path.read_bytes().rstrip(b"\n"))
        self.log.add(0.3, "y", agent="a")
        self.assertEqual(self.log.verify(), [])
        self.assertEqual(len(self.log.entries()), 2)


class TestRepairs(TmpCase):
    def test_correct_keeps_the_first_outcome_and_is_counted(self):
        f = self.log.add(0.3, "x", agent="a")
        self.log.resolve(f["id"], "yes")
        with self.assertRaises(LogError):
            self.log.correct(f["id"], "no", note="")
        self.log.correct(f["id"], "no", note="misread the CI page")
        self.assertEqual(self.log.verify(), [])
        rec = self.log.state()[f["id"]]
        self.assertEqual((rec["resolution"]["outcome"], rec["corrected_from"]), ("no", "yes"))
        rep = build(self.log)
        self.assertEqual((rep["counts"]["corrected"], rep["overall"]["hits"]), (1, 0))
        self.assertIn("were corrected", markdown(rep))
        types = [e["type"] for e in self.log.entries()]
        self.assertEqual(types, ["forecast", "resolve", "correct"])

    def test_correct_needs_a_resolution(self):
        f = self.log.add(0.3, "x", agent="a")
        with self.assertRaises(LogError):
            self.log.correct(f["id"], "no", note="why")

    def test_salvage_copies_the_readable_part_into_a_new_log(self):
        a = self.log.add(0.3, "open one", agent="a")
        b = self.log.add(0.6, "resolved one", agent="a")
        self.log.resolve(b["id"], "no")
        with self.path.open("ab") as fh:
            fh.write(b'{"torn')
        new = self.dir / "new.jsonl"
        rc, out, err = run_cli("--log", str(self.path), "salvage", "--to", str(new))
        self.assertEqual(rc, 0, err)
        rep = build(Log(new))
        self.assertEqual((rep["counts"]["forecasts"], rep["counts"]["open"], rep["counts"]["import"]), (2, 1, 2))
        self.assertEqual(Log(new).verify(), [])
        rc, _, err = run_cli("--log", str(self.path), "salvage", "--to", str(new))
        self.assertEqual(rc, 1)  # never overwrites

    def test_retrying_add_or_capture_does_not_duplicate(self):
        self.log.add(0.3, "x", agent="a")
        with self.assertRaises(LogError):
            self.log.add(0.3, "x", agent="a")
        self.log.add(0.3, "x", agent="a", allow_repeat=True)
        src = self.dir / "r.txt"
        src.write_text("FORECAST: 30% | ok\nFORECAST: 40% | second\n")
        self.assertEqual(run_cli("--log", str(self.path), "capture", str(src), "--agent", "b")[0], 0)
        rc, _, err = run_cli("--log", str(self.path), "capture", str(src), "--agent", "b")
        self.assertEqual(rc, 1)
        self.assertIn("--again", err)
        self.assertEqual(len(self.log.state()), 4)


class TestConcurrency(TmpCase):
    def test_parallel_processes_keep_the_chain(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT), AGENT_CAL_LOG=str(self.path))
        procs = [subprocess.Popen([sys.executable, "-m", "agent_calibration", "add", "30%",
                                   "parallel claim %d" % i, "--agent", "sub%d" % i, "--quiet"],
                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for i in range(40)]
        for p in procs:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, err)
        self.assertEqual(self.log.verify(), [])
        self.assertEqual(len(self.log.state()), 40)


class TestTamper(TmpCase):
    def fill(self):
        ids = [self.log.add(0.4, "claim %d" % i, agent="a")["id"] for i in range(3)]
        self.log.resolve(ids[0], "no")
        return self.path.read_text().splitlines()

    def write(self, lines):
        self.path.write_text("\n".join(lines) + "\n")

    def test_edited_probability(self):
        lines = self.fill()
        lines[0] = lines[0].replace('"probability":0.4', '"probability":0.1')
        self.write(lines)
        self.assertTrue(any("hash mismatch" in p for p in self.log.verify()))

    def test_deleted_middle_line(self):
        lines = self.fill()
        del lines[1]
        self.write(lines)
        self.assertTrue(self.log.verify())

    def test_reordered_lines(self):
        lines = self.fill()
        lines[0], lines[1] = lines[1], lines[0]
        self.write(lines)
        self.assertTrue(self.log.verify())

    def test_flipped_outcome(self):
        lines = self.fill()
        lines[3] = lines[3].replace('"outcome":"no"', '"outcome":"yes"')
        self.write(lines)
        self.assertTrue(any("hash mismatch" in p for p in self.log.verify()))

    def test_second_resolution_and_orphan_resolution_caught(self):
        self.fill()
        entries = self.log.entries()
        last = entries[-1]
        fid = entries[0]["id"]

        def chained(body, prev, seq):
            e = dict(body, prev=prev, seq=seq)
            e.pop("entry_hash", None)
            e["entry_hash"] = entry_hash(e)
            return e
        e1 = chained({"type": "resolve", "id": fid, "outcome": "yes", "at": last["at"], "fmt": 1, "note": None},
                     last["entry_hash"], last["seq"] + 1)
        e2 = chained({"type": "resolve", "id": "abcdefabcdef", "outcome": "yes", "at": last["at"], "fmt": 1,
                      "note": None}, e1["entry_hash"], e1["seq"] + 1)
        with self.path.open("ab") as fh:
            fh.write(canonical(e1) + b"\n" + canonical(e2) + b"\n")
        problems = " ".join(self.log.verify())
        self.assertIn("a second time", problems)
        self.assertIn("no earlier forecast", problems)

    def test_tail_cut_needs_a_saved_head(self):
        """Declared limit: cutting the end passes plain verify; --head catches it."""
        self.fill()
        head = self.log.head()
        lines = self.path.read_text().splitlines()
        self.write(lines[:-1])
        self.assertEqual(self.log.verify(), [])
        self.assertTrue(self.log.verify(head=head))
        rc, out, _ = run_cli("--log", str(self.path), "verify", "--head", head)
        self.assertEqual(rc, 1)

    def test_writes_refused_on_a_broken_log(self):
        lines = self.fill()
        lines[0] = lines[0].replace('"probability":0.4', '"probability":0.1')
        self.write(lines)
        before = self.path.read_bytes()
        rc, _, err = run_cli("--log", str(self.path), "add", "30%", "x", "--agent", "a")
        self.assertEqual(rc, 1)
        self.assertIn("fails verification", err)
        self.assertEqual(self.path.read_bytes(), before)

    def test_report_banner_when_tampered(self):
        lines = self.fill()
        lines[0] = lines[0].replace('"probability":0.4', '"probability":0.1')
        self.write(lines)
        rc, out, _ = run_cli("--log", str(self.path), "report")
        self.assertIn("failed verification", out)
        rc, out, _ = run_cli("--log", str(self.path), "verify")
        self.assertEqual(rc, 1)

    def test_malformed_lines_give_errors_not_tracebacks(self):
        self.fill()
        for junk in ['{"type":"forecast"}', '{"seq":"x"}', '{"type":"resolve","id":5}']:
            good = self.path.read_bytes()
            with self.path.open("a") as fh:
                fh.write(junk + "\n")
            for argv in (["report"], ["list"], ["verify"], ["add", "30%", "y", "--agent", "a"]):
                rc, out, err = run_cli("--log", str(self.path), *argv)
                self.assertNotIn("Traceback", err, (junk, argv))
            rc, out, _ = run_cli("--log", str(self.path), "report")
            self.assertIn("failed verification", out)
            self.path.write_bytes(good)

    def test_torn_line_keeps_the_readable_prefix(self):
        self.fill()
        good = self.path.read_bytes()
        last = good.splitlines()[-1]
        self.path.write_bytes(good + last[:57] + b"\n")  # a write cut off half way
        rc, out, err = run_cli("--log", str(self.path), "verify")
        self.assertEqual(rc, 1)
        self.assertIn("line 5 is not valid JSON", out)
        self.assertNotIn("Traceback", err)
        for argv in (["report"], ["list"], ["head"]):
            rc, out, err = run_cli("--log", str(self.path), *argv)
            self.assertEqual(rc, 0, argv)
            self.assertNotIn("Traceback", err)
        rc, out, _ = run_cli("--log", str(self.path), "report")
        self.assertIn("failed verification", out)
        self.assertEqual(len(self.log.state()), 3)
        rc, _, err = run_cli("--log", str(self.path), "add", "30%", "x", "--agent", "a")
        self.assertEqual(rc, 1)  # writes stay refused


class TestScore(unittest.TestCase):
    def test_brier_by_hand(self):
        self.assertAlmostEqual(brier([(0.4, 0), (0.8, 1)]), (0.16 + 0.04) / 2)

    def test_poisson_binomial_matches_binomial(self):
        d = poisson_binomial([0.3] * 5)
        for k in range(6):
            self.assertAlmostEqual(d[k], math.comb(5, k) * 0.3 ** k * 0.7 ** (5 - k))

    def test_exact_p_value_by_hand(self):
        # Says 5% ten times, nothing happens: P(K <= 0) = 0.95^10 = 0.599 -> no verdict.
        self.assertAlmostEqual(calibration_test([(0.05, 0)] * 10)["p_value"], 1.0)
        self.assertIn("no clear", summarize([(0.05, 0)] * 10)["verdict"])
        # Says 40% ten times, nothing happens: two-sided p = 2 x 0.6^10 = 0.012.
        self.assertAlmostEqual(calibration_test([(0.4, 0)] * 10)["p_value"], 2 * 0.6 ** 10)
        self.assertIn("LEANS YES", summarize([(0.4, 0)] * 10)["verdict"])

    def test_identical_gaps_still_get_a_verdict(self):
        self.assertIn("LEANS YES", summarize([(0.9, 0)] * 20)["verdict"])
        self.assertIn("LEANS NO", summarize([(0.1, 1)] * 20)["verdict"])

    def test_wilson_known_value(self):
        lo, hi = wilson(3, 24)
        self.assertAlmostEqual(lo, 0.0434, places=3)
        self.assertAlmostEqual(hi, 0.3100, places=3)

    def test_no_verdict_under_ten(self):
        self.assertIn("too few", summarize([(0.9, 0)] * 5 + [(0.9, 1)] * 4)["verdict"])

    def test_too_high_example(self):
        pairs = [(0.40, 1)] * 2 + [(0.40, 0)] * 18  # says 40%, 2 of 20 come true
        s = summarize(pairs)
        self.assertAlmostEqual(s["hit_rate"], 2 / 20)
        self.assertGreater(s["bias"], 0)
        self.assertIn("LEANS YES", s["verdict"])
        self.assertGreater(s["brier"], s["brier_base_rate"])  # worse than one fixed number

    def test_calibrated_example_not_flagged(self):
        pairs = [(0.2, 1)] * 4 + [(0.2, 0)] * 16 + [(0.7, 1)] * 7 + [(0.7, 0)] * 3
        self.assertIn("no clear lean", summarize(pairs)["verdict"])

    def test_too_extreme_has_no_lean_but_is_too_sure(self):
        """90% -> 60% and 10% -> 40%: no lean, but the confidence verdict sees it."""
        s = summarize([(0.9, 1)] * 12 + [(0.9, 0)] * 8 + [(0.1, 1)] * 8 + [(0.1, 0)] * 12)
        self.assertIn("no clear lean", s["verdict"])
        self.assertIn("TOO SURE", s["confidence_verdict"])
        self.assertGreater(s["brier"], s["brier_base_rate"])

    def test_coin_flips_called_at_90_or_10_are_too_sure(self):
        pairs = [(0.9, i % 2) for i in range(20)] + [(0.1, i % 2) for i in range(20)]
        s = summarize(pairs)
        self.assertIn("no clear lean", s["verdict"])
        self.assertIn("TOO SURE", s["confidence_verdict"])

    def test_confidence_does_not_depend_on_wording(self):
        """'tests fail: 10%' and 'tests pass: 90%' are the same forecast."""
        rng = random.Random(3)
        for _ in range(50):
            pairs = [(round(rng.uniform(0.02, 0.98), 2), rng.randint(0, 1)) for _ in range(rng.randint(10, 40))]
            flipped = [(round(1 - p, 2), 1 - o) for p, o in pairs]
            a, b = summarize(pairs), summarize(flipped)
            self.assertEqual(a["confidence_verdict"], b["confidence_verdict"])
            self.assertAlmostEqual(a["confidence_p_value"], b["confidence_p_value"])
        # the lean verdict does depend on wording, as the README says
        fail = [(0.1, 1)] * 9 + [(0.1, 0)] * 6
        passes = [(0.9, 0)] * 9 + [(0.9, 1)] * 6
        self.assertIn("LEANS NO", summarize(fail)["verdict"])
        self.assertIn("LEANS YES", summarize(passes)["verdict"])
        self.assertEqual(summarize(fail)["confidence_verdict"], summarize(passes)["confidence_verdict"])

    def test_false_alarm_rate_is_at_most_5_percent(self):
        """Seeded simulation: calibrated agents at low, middle and high probabilities."""
        for n, lo, hi, seed in [(10, 0.05, 0.15, 1), (30, 0.01, 0.10, 2), (30, 0.25, 0.60, 3),
                                (30, 0.85, 0.99, 4), (60, 0.05, 0.30, 5)]:
            rng = random.Random(seed)
            runs, flagged = 1500, 0
            for _ in range(runs):
                ps = [rng.uniform(lo, hi) for _ in range(n)]
                flagged += calibration_test([(p, 1 if rng.random() < p else 0) for p in ps])["p_value"] < ALPHA
            self.assertLessEqual(flagged / runs, 0.05, (n, lo, hi))

    def test_confidence_false_alarm_rate_is_at_most_5_percent(self):
        for n, lo, hi, seed in [(10, 0.05, 0.95, 11), (30, 0.05, 0.30, 12), (30, 0.70, 0.99, 13)]:
            rng = random.Random(seed)
            runs, flagged = 1500, 0
            for _ in range(runs):
                ps = [rng.uniform(lo, hi) for _ in range(n)]
                s = summarize([(p, 1 if rng.random() < p else 0) for p in ps])
                flagged += s["confidence_p_value"] < ALPHA
            self.assertLessEqual(flagged / runs, 0.05, (n, lo, hi))

    def test_trimmed_distribution_matches_the_full_one(self):
        rng = random.Random(1)
        ps = [rng.random() for _ in range(300)]
        off, d = count_distribution([[p] for p in ps])
        full = poisson_binomial(ps)
        self.assertLess(max(abs(full[off + i] - x) for i, x in enumerate(d)), 1e-15)

    def test_large_logs_stay_exact(self):
        """Above 2,000 forecasts the test used to switch to a normal approximation (6.9% false alarms)."""
        rng = random.Random(21)
        runs, flagged = 600, 0
        for _ in range(runs):
            pairs = [(0.002, 1 if rng.random() < 0.002 else 0) for _ in range(2001)]
            flagged += calibration_test(pairs)["p_value"] < ALPHA
        self.assertLessEqual(flagged / runs, 0.05)
        self.assertEqual(calibration_test([(0.5, 1)] * 2500 + [(0.5, 0)] * 2500)["method"], "exact Poisson-binomial")

    def test_clustered_false_alarms_in_the_reviewers_setups(self):
        """Fully linked batches: 4x10 at 30%, 5x10 at 10%, 10x3 at 30% (were 7.7-8.5%)."""
        for nb, size, p, seed in [(4, 10, 0.3, 31), (5, 10, 0.1, 32), (10, 3, 0.3, 33), (4, 10, 0.7, 34)]:
            rng = random.Random(seed)
            runs, flagged = 2000, 0
            for _ in range(runs):
                pairs, cl = [], []
                for b in range(nb):
                    o = 1 if rng.random() < p else 0
                    pairs += [(p, o)] * size
                    cl += ["b%d" % b] * size
                flagged += calibration_test(pairs, cl)["p_value"] < ALPHA
            self.assertLessEqual(flagged / runs, 0.05, (nb, size, p))

    def test_clustered_false_alarm_rate_with_fully_linked_batches(self):
        """Batches of 5 whose outcomes are identical (one coin per batch)."""
        rng = random.Random(9)
        runs, flagged = 1500, 0
        for _ in range(runs):
            pairs, cl = [], []
            for b in range(8):
                p = rng.uniform(0.1, 0.6)
                o = 1 if rng.random() < p else 0
                pairs += [(p, o)] * 5
                cl += ["b%d" % b] * 5
            flagged += calibration_test(pairs, cl)["p_value"] < ALPHA
        self.assertLessEqual(flagged / runs, 0.05)

    def test_cluster_verdict_needs_ten_clusters(self):
        pairs = [(0.05, 1)] * 5 + [(0.05, 0)] * 5
        cl = ["r1"] * 5 + ["r2"] * 5
        s = summarize(pairs, cl)
        self.assertIn("2 clusters", s["verdict"])
        self.assertIn("2 clusters", s["confidence_verdict"])
        self.assertIn("LEANS NO", summarize(pairs)["verdict"])  # without --cluster it is flagged

    def test_lean_flag_next_to_too_sure_carries_a_caveat(self):
        pairs = [(0.9, i % 2) for i in range(30)] + [(0.1, 0)] * 2 + [(0.6, 0)] * 8
        s = summarize(pairs)
        self.assertIn("TOO SURE", s["confidence_verdict"])
        if s["verdict"].startswith("LEANS"):
            self.assertIn("also TOO SURE", s["verdict"])
        s = summarize([(0.4, 0)] * 10)
        self.assertNotIn("also TOO SURE", s["verdict"])

    def test_cluster_keeps_bias_per_forecast(self):
        pairs = [(0.8, 0)] * 12 + [(0.8, 1)] * 8 + [(0.5, 1)] * 7 + [(0.5, 0)] * 3 + [(0.6, 1)] * 2
        cl = ["big"] * 20 + ["s%d" % i for i in range(12)]
        a, b = summarize(pairs), summarize(pairs, cl)
        self.assertAlmostEqual(a["bias"], b["bias"])
        self.assertAlmostEqual(b["bias"], b["mean_p"] - b["hit_rate"])
        self.assertEqual(b["test_units"], 13)
        self.assertGreater(b["p_value"], a["p_value"])  # worst-case correlation is more conservative

    def test_clustering_never_easier_than_exact(self):
        ps = [.45, .5, .4, .55, .35, .45, .5, .4, .45, .6, .35, .4]
        pairs = list(zip(ps, [1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0]))
        exact = calibration_test(pairs)["p_value"]
        singles = calibration_test(pairs, ["c%d" % i for i in range(12)])["p_value"]
        self.assertGreaterEqual(singles, exact)

    def test_reliability_bins(self):
        rows = reliability_table([(0.05, 0), (0.15, 1), (0.2, 0), (1.0, 1)], bins=5)
        self.assertEqual([r["n"] for r in rows], [2, 1, 1])
        self.assertEqual(rows[1]["lo"], 0.2)  # 20% falls in 20%-40%
        self.assertEqual(rows[-1]["lo"], 0.8)


class TestReport(TmpCase):
    def test_void_and_open_not_scored_and_past_due_warned(self):
        a = self.log.add(0.3, "a", agent="x", due="2026-01-01")
        b = self.log.add(0.3, "b", agent="x")
        c = self.log.add(0.3, "c", agent="x")
        self.log.resolve(b["id"], "void")
        self.log.resolve(c["id"], "no")
        rep = build(self.log, today=date(2026, 6, 1))
        self.assertEqual(rep["overall"]["n"], 1)
        self.assertEqual(rep["counts"]["open_past_due"], 1)
        self.assertEqual(rep["open_past_due"][0]["id"], a["id"])
        self.assertIn("past their due date and unresolved", markdown(rep))

    def test_nothing_to_score(self):
        self.log.add(0.3, "a", agent="x")
        self.assertIn("Nothing to score yet", markdown(build(self.log)))

    def test_groups_by_agent_model_tag_batch_source(self):
        for i in range(4):
            f = self.log.add(0.5, "c", agent="a%d" % (i % 2), model="m", tags=["t1", "t2"], batch="b%d" % (i // 2))
            self.log.resolve(f["id"], "yes")
        rep = build(self.log, by=("agent", "model", "tag", "batch", "source"))
        self.assertEqual(sorted(r["group"] for r in rep["groups"]["agent"]), ["a0", "a1"])
        self.assertEqual(rep["groups"]["model"][0]["n"], 4)
        self.assertEqual(sorted(r["n"] for r in rep["groups"]["tag"]), [4, 4])
        self.assertEqual(sorted(r["group"] for r in rep["groups"]["batch"]), ["b0", "b1"])
        self.assertEqual(rep["groups"]["source"][0]["group"], "live")

    def test_small_sample_and_multiple_test_lines(self):
        for i in range(24):
            f = self.log.add(0.5, "c%d" % i, agent="a%d" % (i % 2))
            self.log.resolve(f["id"], "yes" if i % 3 else "no")
        text = markdown(build(self.log, by=("agent",)))
        self.assertIn("Fewer than 30 resolved forecasts", text)
        self.assertIn("2 rows here have verdicts, 4 tests in all", text)

    def test_live_only_drops_imports(self):
        f = self.log.add(0.5, "live", agent="a")
        self.log.resolve(f["id"], "yes")
        g = self.log.add(0.5, "old", agent="a", source="import", at="2025-01-01T00:00:00Z")
        self.log.resolve(g["id"], "no")
        self.assertEqual(build(self.log)["overall"]["n"], 2)
        rep = build(self.log, live_only=True)
        self.assertEqual(rep["overall"]["n"], 1)
        self.assertIn("left out", markdown(rep))


class TestCapture(unittest.TestCase):
    def test_formats(self):
        text = ("intro\nFORECAST: 40% | tests pass\n- **FORECAST**: 0.15 | bug reproduces\n"
                "> forecast: 7 % | x\n1. FORECAST: 90% | numbered\n### FORECAST: 80% | heading\n"
                "`FORECAST: 70% | backticks`\nFORECAST - 60% | dash\n• FORECAST: 45% | bullet\n"
                "  1) FORECAST: 43% | paren\n| FORECAST: 42% | table |\n"
                "Our forecast is that it works.\n")
        got, problems = parse_forecast_lines(text)
        self.assertEqual(problems, [])
        self.assertEqual([g["probability"] for g in got],
                         [0.4, 0.15, 0.07, 0.9, 0.8, 0.7, 0.6, 0.45, 0.43, 0.42])
        self.assertEqual(got[5]["text"], "backticks")
        self.assertEqual(got[9]["text"], "table")

    def test_hedged_or_double_forecasts_are_refused(self):
        for bad in ["FORECAST: >90% | the suite passes", "FORECAST: <10% | x", "FORECAST: \u226580% | x",
                    "FORECAST: ~40% | x", "FORECAST: -40% | x", "FORECAST: +40% | x",
                    "FORECAST: 40% | a; FORECAST: 30% | b"]:
            got, problems = parse_forecast_lines(bad)
            self.assertEqual(got, [], bad)
            self.assertEqual(len(problems), 1, bad)
        got, _ = parse_forecast_lines("| FORECAST: 42% | claim | reviewer |")
        self.assertEqual(got[0]["text"], "claim")
        got, _ = parse_forecast_lines("FORECAST - 60% | spaced dash")
        self.assertEqual(got[0]["probability"], 0.6)

    def test_unreadable_forecast_lines_are_reported(self):
        for bad in ["FORECAST: 40% tests pass", "FORECAST: high | x", "FORECAST: 40 | x", "FORECAST: 1 | x",
                    "FORECAST: 20% | "]:
            got, problems = parse_forecast_lines(bad)
            self.assertEqual(got, [], bad)
            self.assertEqual(len(problems), 1, bad)

    def test_cli_capture_is_all_or_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            log = str(Path(d) / "l.jsonl")
            src = Path(d) / "r.md"
            src.write_text("FORECAST: 10% | ok one\nFORECAST: 20% | ok two\nFORECAST: 30% | " + "z" * 2001 + "\n")
            rc, _, err = run_cli("--log", log, "capture", str(src), "--agent", "x")
            self.assertEqual(rc, 1)
            self.assertFalse(Path(log).exists())
            src.write_text("FORECAST: 10% | ok one\nFORECAST: maybe | two\n")
            rc, _, err = run_cli("--log", log, "capture", str(src), "--agent", "x")
            self.assertEqual(rc, 1)
            self.assertIn("line 2", err)
            self.assertFalse(Path(log).exists())
            src.write_text("FORECAST: 25% | the migration runs cleanly\n")
            rc, out, _ = run_cli("--log", log, "capture", str(src), "--agent", "planner", "--model", "m")
            self.assertEqual(rc, 0)
            self.assertIn("planner said 25%", out)
            rc, _, err = run_cli("--log", log, "capture", str(Path(d) / "none.md"), "--agent", "p")
            self.assertEqual(rc, 1)
            self.assertIn("no file", err)
            src.write_text("Done, the patch looks good. Probability it passes: 70%\n")
            rc, _, err = run_cli("--log", log, "capture", str(src), "--agent", "p")
            self.assertEqual(rc, 1)
            self.assertIn("no 'FORECAST: 40% | claim' lines found", err)
            self.assertNotIn("Traceback", err)


class TestImport(TmpCase):
    HEAD = ["agent", "model", "probability", "text", "outcome", "said_at", "batch", "tags"]

    def write_csv(self, rows, delim=",", bom=False, raw=None):
        p = self.dir / "in.csv"
        if raw is not None:
            p.write_text(raw, encoding="utf-8")
            return p
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delim)
        for r in rows:
            w.writerow(r)
        p.write_text(("﻿" if bom else "") + buf.getvalue(), encoding="utf-8")
        return p

    def test_csv_import(self):
        p = self.write_csv([self.HEAD,
                            ["a", "m", "40%", "x", "no", "2026-01-01T10:00:00Z", "b1", "t1;t2"],
                            ["a", "m", "0.2", "y", "", "2026-01-01T10:00:00Z", "", ""]], bom=True)
        self.assertEqual(import_csv(self.log, p)["imported"], 2)
        rep = build(self.log)
        self.assertEqual(rep["counts"]["import"], 2)
        self.assertEqual(rep["overall"]["n"], 1)
        self.assertEqual(self.log.verify(), [])

    def test_import_twice_adds_nothing(self):
        p = self.write_csv([self.HEAD, ["a", "m", "60%", "x", "no", "2026-01-01T10:00:00Z", "", ""],
                            ["a", "m", "60%", "y", "no", "2026-01-01T10:00:00Z", "", ""]])
        self.assertEqual(import_csv(self.log, p)["imported"], 2)
        res = import_csv(self.log, p)
        self.assertEqual((res["imported"], res["already_in_log"]), (0, 2))
        self.assertEqual(build(self.log)["overall"]["n"], 2)

    def test_identical_rows_in_one_file_are_all_kept(self):
        row = ["a", "m", "40%", "the build passes", "yes", "2026-01-01T10:00:00Z", "", ""]
        p = self.write_csv([self.HEAD, row, row[:4] + ["no"] + row[5:]])
        self.assertEqual(import_csv(self.log, p)["imported"], 2)
        self.assertEqual(build(self.log)["overall"]["n"], 2)
        self.assertEqual(import_csv(self.log, p)["already_in_log"], 2)  # and a re-run still adds nothing

    def test_reimport_with_outcomes_resolves_open_forecasts(self):
        p = self.write_csv([self.HEAD, ["a", "m", "40%", "x", "", "2026-01-01T10:00:00Z", "", ""]])
        import_csv(self.log, p)
        self.assertEqual(build(self.log)["counts"]["open"], 1)
        p = self.write_csv([self.HEAD, ["a", "m", "40%", "x", "no", "2026-01-01T10:00:00Z", "", ""]])
        res = import_csv(self.log, p)
        self.assertEqual((res["imported"], res["resolved_existing"]), (0, 1))
        self.assertEqual(build(self.log)["overall"]["n"], 1)
        self.assertEqual(self.log.verify(), [])

    def test_quoted_newline_and_future_resolution_are_refused(self):
        p = self.write_csv(None, raw='agent,probability,text,outcome,said_at\na,40%,"line one\nline two",no,'
                                     '2026-01-01T10:00:00Z\n')
        with self.assertRaises(LogError):
            import_csv(self.log, p)
        p = self.write_csv([self.HEAD + ["resolved_at"],
                            ["a", "m", "0.4", "x", "no", "2026-01-01T10:00:00Z", "", "", "2031-01-01T10:00:00Z"]])
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("future", str(cm.exception))

    def test_semicolons_in_text_do_not_fool_the_delimiter(self):
        p = self.write_csv([self.HEAD, ["a", "m", "40%", "a; b; c; d", "no", "2026-01-01T10:00:00Z", "", "t1;t2;t3"]])
        self.assertEqual(import_csv(self.log, p)["imported"], 1)

    def test_future_said_at_refused(self):
        p = self.write_csv([self.HEAD, ["a", "m", "60%", "x", "yes", "2031-01-01T10:00:00Z", "", ""]])
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("future", str(cm.exception))

    def test_extra_field_is_a_clear_error(self):
        p = self.write_csv(None, raw="agent,probability,text,outcome,said_at\n"
                                     "a,60%,x, with comma,no,2026-01-01T10:00:00Z\n")
        rc, _, err = run_cli("--log", str(self.path), "import", "--csv", str(p))
        self.assertEqual(rc, 1)
        self.assertIn("6 fields but the header has 5", err)
        self.assertNotIn("Traceback", err)

    def test_semicolon_csv(self):
        p = self.write_csv([self.HEAD, ["a", "m", "0,4", "x", "yes", "2026-01-01T10:00:00Z", "", ""]], delim=";")
        self.assertEqual(import_csv(self.log, p)["imported"], 1)
        self.assertEqual(self.log.state().popitem()[1]["forecast"]["probability"], 0.4)

    def test_bad_row_imports_nothing(self):
        self.log.add(0.5, "existing", agent="a")
        before = self.path.read_bytes()
        p = self.write_csv([self.HEAD,
                            ["a", "m", "0.4", "x", "no", "2026-01-01T10:00:00Z", "", ""],
                            ["a", "m", "40", "y", "no", "2026-01-01T10:00:00Z", "", ""]])
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("row 3", str(cm.exception))
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_date_imports_nothing(self):
        p = self.write_csv([self.HEAD,
                            ["a", "m", "0.4", "x", "no", "2026-01-01T10:00:00Z", "", ""],
                            ["a", "m", "0.4", "y", "no", "01/01/2026", "", ""]])
        with self.assertRaises(LogError):
            import_csv(self.log, p)
        self.assertFalse(self.path.exists())

    def test_resolved_before_said_is_refused(self):
        p = self.write_csv([self.HEAD + ["resolved_at"],
                            ["a", "m", "0.4", "x", "no", "2026-01-02T10:00:00Z", "", "", "2026-01-01T10:00:00Z"]])
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("before it was said", str(cm.exception))
        self.assertFalse(self.path.exists())

    def test_repeated_column_refused(self):
        p = self.write_csv(None, raw="agent,probability,text,outcome,said_at,outcome\n"
                                     "a,40%,x,yes,2026-01-01T10:00:00Z,no\n")
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("more than once", str(cm.exception))

    def test_missing_columns(self):
        p = self.write_csv([["agent", "probability"], ["a", "0.4"]])
        with self.assertRaises(LogError) as cm:
            import_csv(self.log, p)
        self.assertIn("missing column", str(cm.exception))

    def make_sealbook(self, extra_claims=None, extra_ledger=None):
        sb = self.dir / "sealbook"
        (sb / "claims").mkdir(parents=True, exist_ok=True)
        claims = {
            "aaa111": {"kind": "prediction", "probability": 0.3, "text": "public resolved", "author": "alice",
                       "tags": ["eth"], "due": "2025-11-30"},
            "bbb222": {"kind": "prediction", "probability": 0.6, "text": "not resolved", "author": "alice"},
            "ccc333": {"kind": "rule", "text": "a rule"},
            "ddd444": {"kind": "prediction", "probability": 0.5, "text": "late", "author": "alice"},
        }
        claims.update(extra_claims or {})
        for cid, c in claims.items():
            (sb / "claims" / (cid + ".json")).write_text(c if isinstance(c, str) else json.dumps(c))
        ledger = [
            {"type": "seal", "id": "aaa111", "at": "2025-10-31T12:00:00Z", "visibility": "public"},
            {"type": "seal", "id": "bbb222", "at": "2025-10-31T12:00:00Z"},
            {"type": "seal", "id": "ccc333", "at": "2025-10-31T12:00:00Z"},
            {"type": "seal", "id": "ddd444", "at": "2025-11-02T12:00:00Z", "late": True},
            {"type": "seal", "id": "eee555", "at": "2025-10-31T12:00:00Z", "visibility": "hidden"},
            {"type": "resolve", "id": "aaa111", "outcome": "no", "at": "2025-12-01T09:00:00Z"},
            {"type": "resolve", "id": "ccc333", "outcome": "yes", "at": "2025-12-01T09:00:00Z"},
            {"type": "resolve", "id": "ddd444", "outcome": "yes", "at": "2025-12-01T09:00:00Z"},
            {"type": "resolve", "id": "eee555", "outcome": "yes", "at": "2025-12-01T09:00:00Z"},
        ] + (extra_ledger or [])
        (sb / "ledger.jsonl").write_text("\n".join(json.dumps(e) for e in ledger) + "\n")
        return sb

    def test_seal_sealbook_import(self):
        """A tiny sealbook in seal's on-disk format (ledger.jsonl + claims/<id>.json)."""
        sb = self.make_sealbook()
        self.assertEqual(import_seal(self.log, sb)["imported"], 1)
        f = list(self.log.state().values())[0]["forecast"]
        self.assertEqual((f["agent"], f["said_at"], f["source"], f["text"]),
                         ("alice", "2025-10-31T12:00:00Z", "import", "public resolved"))
        self.assertEqual(build(self.log)["overall"]["n"], 1)
        self.assertEqual(import_seal(self.log, sb)["imported"], 0)  # again: nothing added

    def test_seal_hidden_with_claim_file_and_string_tags(self):
        sb = self.make_sealbook(
            extra_claims={"abc123": {"kind": "prediction", "probability": 0.7, "text": "hidden", "author": "bob"},
                          "def456": {"kind": "prediction", "probability": 0.2, "text": "string tag",
                                     "author": "bob", "tags": "eth"}},
            extra_ledger=[{"type": "seal", "id": "abc123", "at": "2025-10-31T12:00:00Z", "visibility": "hidden"},
                          {"type": "resolve", "id": "abc123", "outcome": "yes", "at": "2025-12-01T09:00:00Z"},
                          {"type": "seal", "id": "def456", "at": "2025-10-31T12:00:00Z"},
                          {"type": "resolve", "id": "def456", "outcome": "no", "at": "2025-12-01T09:00:00Z"}])
        import_seal(self.log, sb)
        texts = {r["forecast"]["text"]: r["forecast"] for r in self.log.state().values()}
        self.assertNotIn("hidden", texts)
        self.assertEqual(texts["string tag"]["tags"], ["eth"])

    def test_sample_sealbook_written_by_seal(self):
        """examples/seal-sample/ was written by the seal tool itself (see its README)."""
        res = import_seal(self.log, ROOT / "examples" / "seal-sample")
        self.assertEqual(res["imported"], 4)
        forecasts = [r["forecast"] for r in self.log.state().values()]
        self.assertNotIn("a hidden call that was never revealed", [f["text"] for f in forecasts])
        self.assertEqual(build(self.log)["overall"]["n"], 4)

    def test_seal_claim_not_matching_its_commitment_is_refused(self):
        sb = self.make_sealbook(extra_claims={"abcdef": {"kind": "prediction", "probability": 0.3, "text": "t",
                                                          "author": "a"}},
                                extra_ledger=[{"type": "seal", "id": "abcdef", "at": "2025-10-31T12:00:00Z",
                                               "commitment": "0" * 64},
                                              {"type": "resolve", "id": "abcdef", "outcome": "no",
                                               "at": "2025-12-01T09:00:00Z"}])
        with self.assertRaises(LogError) as cm:
            import_seal(self.log, sb)
        self.assertIn("commitment", str(cm.exception))
        self.assertFalse(self.path.exists())

    def test_bad_sealbook_imports_nothing(self):
        sb = self.make_sealbook(extra_claims={"fff666": "{not json"},
                                extra_ledger=[{"type": "seal", "id": "fff666", "at": "2025-10-31T12:00:00Z"},
                                              {"type": "resolve", "id": "fff666", "outcome": "no",
                                               "at": "2025-12-01T09:00:00Z"}])
        rc, _, err = run_cli("--log", str(self.path), "import", "--seal", str(sb))
        self.assertEqual(rc, 1)
        self.assertNotIn("Traceback", err)
        self.assertFalse(self.path.exists())


class TestCli(TmpCase):
    def test_errors_have_no_traceback(self):
        cases = [
            ("report",),
            ("add", "40", "x", "--agent", "a"),
            ("add", "1", "x", "--agent", "a"),
            ("resolve", "abcd", "yes"),
            ("import", "--csv", str(self.dir / "none.csv")),
            ("verify", "--head", "nonsense"),
        ]
        for argv in cases:
            rc, out, err = run_cli("--log", str(self.path), *argv)
            self.assertEqual(rc, 1, argv)
            self.assertIn("agent-cal: error:", err)
            self.assertNotIn("Traceback", err)

    def test_file_system_errors_are_clear(self):
        self.log.add(0.4, "x", agent="a")
        rc, _, err = run_cli("--log", str(self.path), "report", "--out", str(self.dir / "missing" / "r.md"))
        self.assertEqual(rc, 1)
        self.assertNotIn("Traceback", err)
        if os.geteuid() != 0:
            os.chmod(self.path, 0)
            try:
                rc, _, err = run_cli("--log", str(self.path), "report")
            finally:
                os.chmod(self.path, 0o644)
            self.assertEqual(rc, 1)
            self.assertIn("agent-cal: error:", err)

    def test_bad_due_date_edited_by_hand(self):
        self.log.add(0.4, "x", agent="a", due="2026-01-01")
        self.path.write_text(self.path.read_text().replace("2026-01-01", "2026-13-45"))
        rc, out, err = run_cli("--log", str(self.path), "report")
        self.assertNotIn("Traceback", err)
        self.assertIn("failed verification", out)
        self.assertTrue(any("bad due date" in p for p in self.log.verify()))

    def test_log_option_after_the_command(self):
        rc, out, _ = run_cli("add", "40%", "x", "--agent", "a", "--log", str(self.path), "--quiet")
        self.assertEqual(rc, 0)
        rc, out, _ = run_cli("verify", "--log", str(self.path))
        self.assertEqual(rc, 0)

    def test_resolve_on_a_missing_log_creates_nothing(self):
        rc, _, err = run_cli("--log", str(self.path), "resolve", "abcd", "yes")
        self.assertEqual(rc, 1)
        self.assertFalse(self.path.exists())

    def test_control_characters_in_claims_refused(self):
        for text in ["two\nlines", "bell\x07", "ansi \x1b[31mred"]:
            with self.assertRaises(LogError):
                self.log.add(0.3, text, agent="a")

    def test_launcher_through_a_symlink(self):
        link = self.dir / "agent-cal"
        os.symlink(ROOT / "skills" / "agent-calibration" / "scripts" / "agent-cal.sh", link)
        out = subprocess.run(["sh", str(link), "--version"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("agent-cal", out.stdout)

    def test_bad_bytes_on_stdin_and_broken_pipe(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        r = subprocess.run([sys.executable, "-m", "agent_calibration", "--log", str(self.path), "capture", "-",
                            "--agent", "a"], input=b"FORECAST: 30% | caf\xe9\n", env=env, capture_output=True)
        self.assertEqual(r.returncode, 1)
        self.assertNotIn(b"Traceback", r.stderr)
        self.assertFalse(self.path.exists())
        for i in range(30):
            self.log.add(0.3, "claim %d" % i, agent="a")
        r = subprocess.run("%s -m agent_calibration --log %s list | head -1" % (sys.executable, self.path),
                           shell=True, env=env, capture_output=True)
        self.assertNotIn(b"Traceback", r.stderr)
        self.assertNotIn(b"Exception ignored", r.stderr)

    def test_bins_bounds(self):
        self.log.add(0.4, "x", agent="a")
        rc, _, err = run_cli("--log", str(self.path), "report", "--bins", "1")
        self.assertEqual(rc, 2)

    def test_env_var_log_path(self):
        os.environ["AGENT_CAL_LOG"] = str(self.path)
        try:
            rc, out, _ = run_cli("add", "0.25", "x", "--agent", "a")
        finally:
            del os.environ["AGENT_CAL_LOG"]
        self.assertEqual(rc, 0)
        self.assertTrue(self.path.exists())

    def test_quiet_add_prints_only_the_id(self):
        rc, out, _ = run_cli("--log", str(self.path), "add", "40%", "x", "--agent", "a", "--quiet")
        fid = out.strip()
        self.assertRegex(fid, r"^[0-9a-f]{12}$")
        rc, out, _ = run_cli("--log", str(self.path), "resolve", fid, "yes")
        self.assertEqual(rc, 0)

    def test_json_report(self):
        f = self.log.add(0.4, "x", agent="a")
        self.log.resolve(f["id"], "yes")
        rc, out, _ = run_cli("--log", str(self.path), "report", "--json")
        self.assertEqual(json.loads(out)["overall"]["n"], 1)


class TestDemoMatchesReadme(unittest.TestCase):
    def test_demo_regenerates_byte_for_byte_and_readme_quotes_it(self):  # noqa: D102
        sys.path.insert(0, str(ROOT / "examples"))
        import make_example
        demo = ROOT / "examples" / "demo-log.jsonl"
        with tempfile.TemporaryDirectory() as d:
            fresh = make_example.main(Path(d) / "demo.jsonl")
            self.assertEqual(fresh.read_bytes(), demo.read_bytes())
        self.assertEqual(Log(demo).verify(), [])
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        report = markdown(build(Log(demo))).replace(str(demo), "examples/demo-log.jsonl")
        for line in report.splitlines()[1:]:  # every line but the title
            if line.strip():
                self.assertIn(line.replace("## ", "#### ") if line.startswith("## ") else line, readme,
                              "README is out of date with the demo report")
        clustered = markdown(build(Log(demo), by=("agent",), cluster="batch"))
        for name in ("| explorer ", "| oracle "):
            row = [ln for ln in clustered.splitlines() if ln.startswith(name)][0]
            self.assertIn(row, readme)


class TestDocs(unittest.TestCase):
    def test_every_test_named_in_the_docs_exists(self):
        import re
        names = set(re.findall(r"def (test_\w+)", (ROOT / "tests" / "test_agent_calibration.py").read_text()))
        classes = set(re.findall(r"class (Test\w+)", (ROOT / "tests" / "test_agent_calibration.py").read_text()))
        for doc in ("README.md", "AGENTS.md"):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for n in set(re.findall(r"`(test_\w+)`", text)):
                self.assertIn(n, names, "%s cites %s" % (doc, n))
            for c in set(re.findall(r"class `(Test\w+)`", text)):
                self.assertIn(c, classes, "%s cites %s" % (doc, c))


if __name__ == "__main__":
    unittest.main()
