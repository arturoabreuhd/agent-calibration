"""The documents say only what the scripts measured."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "benchmarks"))

import attacks  # noqa: E402
import docs  # noqa: E402
import false_alarm  # noqa: E402


def test_names():
    names, classes = set(), set()
    for f in (ROOT / "tests").glob("test_*.py"):
        text = f.read_text(encoding="utf-8")
        names |= set(re.findall(r"def (test_\w+)", text))
        classes |= set(re.findall(r"class (Test\w+)", text))
    return names, classes


def prose(text):
    """The text a reader sees as prose: no generated blocks, code, link targets or comments."""
    text = docs.strip_blocks(text)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"https?://[^\s]+", " ", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", text)  # dates of releases
    text = re.sub(r"(?m)^\s*\d+\. ", "", text)  # numbers of an ordered list
    text = re.sub(r"\b(UTF|SHA)-\d+\b", " ", text)
    return text


class TestGenerated(unittest.TestCase):
    def test_generated_blocks_match_the_scripts(self):
        """README, SKILL, CHANGELOG blocks, ATTACKS.md and measured.py equal what tools/docs.py writes
        from benchmarks/results.json and a fresh report of the demo log."""
        res = docs.load()
        for path, text in docs.targets(res).items():
            self.assertTrue(path.exists(), path)
            self.assertEqual(path.read_text(encoding="utf-8"), text,
                             "%s is out of date: run python3 tools/docs.py --write" % path.relative_to(ROOT))
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("limits", "demo", "rates"):
            self.assertIn("<!-- gen:%s -->" % name, readme)
        self.assertIn("<!-- gen:skill -->", (ROOT / "skills/agent-calibration/SKILL.md").read_text(encoding="utf-8"))

    def test_results_file_matches_a_fresh_run_of_sampled_rows(self):
        """Reruns the cheap rows of the benchmark with their seeds. `false_alarm.py --check` reruns all."""
        res = docs.load()
        self.assertEqual(res["runs"], false_alarm.RUNS)
        self.assertEqual(json.dumps(res, indent=1, ensure_ascii=False, sort_keys=True) + "\n",
                         docs.RESULTS.read_text(encoding="utf-8"))
        for name, fn, rows in false_alarm.SECTIONS:
            self.assertEqual(len(res[name]), len(rows), name)
        for name, fn, idx in (("false_alarm", false_alarm.row_false_alarm, (0, 2, 5, 13)),
                              ("linked", false_alarm.row_linked, (0, 6)),
                              ("looks", false_alarm.row_looks, (0,)),
                              ("adaptive", false_alarm.row_adaptive, (0,)),
                              ("cluster", false_alarm.row_cluster, (2, 8)),
                              ("detection", false_alarm.row_detection, (5,)),
                              ("retired", false_alarm.row_retired, (0, 9))):
            for i in idx:
                self.assertEqual(fn(i), res[name][i], "%s row %d" % (name, i))

    def test_no_hand_typed_numbers(self):
        """Outside the generated blocks, every number in README, SKILL and CHANGELOG is one of the
        constants and syntax examples listed, with its reason, in tools/docs.py (FIXED). The list
        holds a few round percentages used as examples, so this catches a stray measurement only
        when its value is not one of them."""
        for name in docs.PROSE_FILES:
            text = prose((ROOT / name).read_text(encoding="utf-8"))
            for tok in re.findall(r"(?<![\w.,])\d[\d.,]*\d%?|(?<![\w.,])\d%?", text):
                tok = tok.rstrip(".,")
                self.assertIn(tok, docs.FIXED, "%s: the number %r is typed by hand; generate it in "
                              "tools/docs.py or list it in FIXED with its reason" % (name, tok))

    def test_fixed_constants_come_from_the_code(self):
        from agent_calibration.report import ROUGH_N
        from agent_calibration.score import ALPHA, MIN_N_FOR_VERDICT
        self.assertIn("%g%%" % (100 * ALPHA), docs.FIXED)
        self.assertIn(str(MIN_N_FOR_VERDICT), docs.FIXED)
        self.assertIn(str(ROUGH_N), docs.FIXED)
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.9"', pyproject)
        import agent_calibration
        self.assertIn('version = "%s"' % agent_calibration.__version__, pyproject)
        self.assertIn(agent_calibration.__version__, docs.FIXED)
        self.assertIn("## %s " % agent_calibration.__version__, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        self.assertIn('"version": "%s"' % agent_calibration.__version__,
                      (ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))

    def test_known_limits_carry_their_measured_size(self):
        """A24 and the other declared limits: the README states each with the benchmark's number."""
        res = docs.load()
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for r in res["looks"]:
            self.assertIn("up to %d forecasts, the lean test fired at least once in %.0f%%" % (r["upto"], r["lean"]), readme)
        f = docs.figures(res)
        self.assertIn("in the worst row measured here it fired in %.1f%%" % f["either"], readme)
        self.assertIn("showed a confidence flag in %.1f%% of logs of 100 forecasts" % f["bands"][100]["confidence"], readme)
        self.assertIn("the plain report showed at least one flag in %.1f%% of logs" % f["linked_worst"]["plain_either"], readme)
        self.assertGreater(f["cluster_cost"]["plain_confidence"], f["cluster_cost"]["cluster_confidence"])
        for r in res["adaptive"]:  # the condition the bound needs is stated with its measured size
            self.assertIn("%.1f%%" % r["confidence"], readme)
        for doc, words in (("README.md", "do not depend on"), ("AGENTS.md", "do not depend on"),
                           ("agent_calibration/score.py", "without regard to earlier outcomes")):
            text = " ".join((ROOT / doc).read_text(encoding="utf-8").split())
            self.assertIn(words, text, doc)
        worst = max(max(r["lean"], r["confidence"]) for r in res["false_alarm"])
        self.assertEqual(f["one"], worst)
        self.assertLessEqual(worst, 5.0)  # the bound itself, on every measured row
        self.assertEqual(f["either"], max(r["either"] for r in res["false_alarm"]))


class TestDocs(unittest.TestCase):
    def test_every_test_named_in_the_docs_exists(self):
        names, classes = test_names()
        for doc in ("README.md", "AGENTS.md", "ATTACKS.md", "CHANGELOG.md"):
            text = (ROOT / doc).read_text(encoding="utf-8")
            for n in set(re.findall(r"`(test_\w+)`", text)):
                self.assertIn(n, names, "%s cites %s" % (doc, n))
            for c in set(re.findall(r"class `(Test\w+)`", text)):
                self.assertIn(c, classes, "%s cites %s" % (doc, c))

    def test_every_attack_has_a_status_and_existing_tests(self):
        names, _ = test_names()
        ids = [a["id"] for a in attacks.ATTACKS]
        self.assertEqual(len(ids), len(set(ids)))
        for a in attacks.ATTACKS:
            self.assertIn(a["status"], (attacks.FIXED, attacks.DECLARED, attacks.EXPERIMENTAL, attacks.OPEN))
            for t in a["tests"]:
                self.assertIn(t, names, a["id"])
            if a["status"] == attacks.FIXED:
                self.assertTrue(a["tests"], a["id"])
                self.assertNotIn(a["id"], attacks.EXPERIMENTAL_IDS)
        text = (ROOT / "ATTACKS.md").read_text(encoding="utf-8")
        for block in text.split("\n## ")[1:]:  # no entry about an experimental command says "fixed"
            if block[:3] in attacks.EXPERIMENTAL_IDS:
                self.assertNotIn("(fixed)", block)
                self.assertIn("known limit, experimental feature", block)

    def test_log_format_lines_in_the_readme_are_in_the_demo_log(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        demo = (ROOT / "examples" / "demo-log.jsonl").read_text(encoding="utf-8").splitlines()
        block = re.search(r"```json\n(.*?)```", readme, re.S).group(1).strip().splitlines()
        self.assertEqual(len(block), 2)
        for line in block:
            self.assertIn(line, demo)

    def test_readme_opens_with_what_it_is_and_links_the_attacks(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        order = [readme.index(h) for h in ("## What it is\n", "## What it is not\n", "## Known limits\n", "## Install\n")]
        self.assertEqual(order, sorted(order))
        head = readme[:order[0]]
        self.assertIn("reviewed blind by AI models", head)
        self.assertIn("marked experimental", head)
        self.assertIn("have not been reviewed blind", head)
        self.assertIn("(ATTACKS.md)", head)


if __name__ == "__main__":
    unittest.main()
