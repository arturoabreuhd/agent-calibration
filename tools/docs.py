"""Write every measured number into the documents, from the scripts that measure it.

    python3 tools/docs.py --write    # rewrite the generated blocks and files
    python3 tools/docs.py --check    # exit 1 if any of them is out of date

Sources:
  * benchmarks/results.json   written by  python3 benchmarks/false_alarm.py --write
  * examples/demo-log.jsonl   written by  python3 examples/make_example.py
  * constants in agent_calibration/

Targets:
  * blocks between  <!-- gen:NAME -->  and  <!-- /gen:NAME -->  in README.md,
    skills/agent-calibration/SKILL.md and CHANGELOG.md;
  * ATTACKS.md and agent_calibration/measured.py, written whole.

Numbers outside those blocks must be in FIXED below (constants and syntax
examples, each with its reason); tests/test_docs.py enforces it.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from agent_calibration import measured  # noqa: E402
from agent_calibration.log import PROBABILITY_DECIMALS, Log  # noqa: E402
from agent_calibration.report import ROUGH_N, build, markdown  # noqa: E402
from agent_calibration.score import ALPHA, MIN_N_FOR_VERDICT  # noqa: E402

RESULTS = ROOT / "benchmarks" / "results.json"
DEMO = ROOT / "examples" / "demo-log.jsonl"
BLOCK_FILES = ["README.md", "skills/agent-calibration/SKILL.md", "CHANGELOG.md"]
PROSE_FILES = BLOCK_FILES  # the files where a hand-typed number is refused

A = "%g%%" % (100 * ALPHA)

# Every number allowed in prose outside the generated blocks, and why.
FIXED = {
    A: "ALPHA in agent_calibration/score.py",
    str(MIN_N_FOR_VERDICT): "MIN_N_FOR_VERDICT in agent_calibration/score.py",
    str(ROUGH_N): "ROUGH_N in agent_calibration/report.py",
    str(PROBABILITY_DECIMALS): "PROBABILITY_DECIMALS in agent_calibration/log.py",
    "3.9": "requires-python in pyproject.toml",
    "1950": "year of the Brier paper", "1927": "year of the Wilson paper",
    "3": "example threshold in a sentence (\"at least 3 bugs\")",
    "0%": "a forecast of certainty, as an example", "100%": "a forecast of certainty, as an example",
    "50%": "the probability that favours no side",
    "40%": "syntax example", "60%": "the complement of the 40% example", "0.4": "syntax example",
    "1.0": "syntax example", "0,4": "syntax example", "40": "syntax example (refused)",
    "1": "syntax example (refused)", "30%": "syntax example", "15%": "syntax example",
    "90%": "wording example", "10%": "wording example", "80%": "wording example", "20%": "wording example",
    "214": "made-up test count in an example note", "17": "made-up task name in an example",
    "0.5": "the slope of the textbook too-sure agent in benchmarks/false_alarm.py",
    "2,000": "the size above which 0.2.0 stopped being exact (history; benchmarks/retired.py)",
    "1,000": "the size from which benchmarks/false_alarm.py uses a tenth of the logs",
    "15": "the size of the distortion in the bands row of benchmarks/false_alarm.py",
    "97%": "the easy task of the adaptive rows of benchmarks/false_alarm.py",
    "0.1.0": "version", "0.2.0": "version", "0.3.0": "version", "0.4.0": "version",
}


def load():
    return json.loads(RESULTS.read_text(encoding="utf-8"))


def p1(x):
    return "%.1f%%" % x


def p0(x):
    return "%.0f%%" % x


def det(res, n, kind):
    return [r for r in res["detection"] if r["n"] == n and r["kind"] == kind][0]


def worst(rows, key):
    return max(rows, key=lambda r: r[key])


def where(r):
    return "%d forecasts stated at %s" % (r["n"], r["stated"])


def figures(res):
    fa = res["false_alarm"]
    one = max(fa, key=lambda r: max(r["lean"], r["confidence"]))
    either = worst(fa, "either")
    full = [r for r in res["cluster"] if r["link"] == "full"]
    half = [r for r in res["cluster"] if r["link"] == "half"]
    return {
        "logs": res["runs"], "one": max(one["lean"], one["confidence"]), "one_row": one,
        "either": either["either"], "either_row": either,
        "cluster_full": max(max(r["lean_p_below_5"], r["confidence_p_below_5"]) for r in full),
        "cluster_half": max(max(r["lean_p_below_5"], r["confidence_p_below_5"]) for r in half),
        "looks": res["looks"],
        "text": {n: det(res, n, 0.5) for n in (30, 100, 300)},
        "mild": {n: det(res, n, 0.7) for n in (30, 100, 300)},
        "half": {n: det(res, n, "half") for n in (10, 30, 100)},
        "extreme": {n: det(res, n, "extreme") for n in (30, 100)},
        "bands": {n: det(res, n, "bands") for n in (100, 300)},
        "linked": res["linked"],
        "adaptive": {r["policy"]: r for r in res["adaptive"]},
        "linked_worst": max((r for r in res["linked"] if r["agent"] == "calibrated"), key=lambda r: r["plain_either"]),
        "cluster_cost": max((r for r in res["linked"] if r["agent"] == "too sure"),
                            key=lambda r: r["plain_confidence"] - r["cluster_confidence"]),
        "retired": {t: [r for r in res["retired"] if r["test"] == t]
                    for t in ("student_t", "normal_large_n", "cluster_normal")},
    }


def three(d, key):
    ns = sorted(d)
    return "%s of logs of %d forecasts, %s of %d and %s of %d" % (
        p0(d[ns[0]][key]), ns[0], p0(d[ns[1]][key]), ns[1], p0(d[ns[2]][key]), ns[2])


def looks_sentence(f):
    parts = []
    for r in f["looks"]:
        every = "every resolution" if r["every"] == 1 else "every %d resolutions" % r["every"]
        parts.append("looking %s up to %d forecasts, the lean test fired at least once in %s of calibrated "
                     "logs and the confidence test in %s" % (every, r["upto"], p0(r["lean"]), p0(r["confidence"])))
    return "; ".join(parts)


def block_limits(res):
    f = figures(res)
    return "\n".join([
        "- **\"No flag\" is weak evidence.** Under %d forecasts there is no verdict; under %d the report says "
        "to treat every number as rough. Against the textbook too-sure agent (true log-odds = 0.5 × stated "
        "log-odds, stated 5–95%%), TOO SURE fired in %s. The lean test fired on that agent in %s. Against a "
        "milder distortion (0.7 ×), TOO SURE fired in %s. An agent whose claims come true at half the stated "
        "chance (stated 25–60%%) was flagged by the lean test in %s of logs of 30 forecasts and by the "
        "confidence test in %s." % (
            MIN_N_FOR_VERDICT, ROUGH_N, three(f["text"], "confidence"), three(f["text"], "lean"),
            three(f["mild"], "confidence"), p0(f["half"][30]["lean"]), p0(f["half"][30]["confidence"])),
        "- **Two tests per row, so more than %s of calibrated rows show a flag.** Each test alone stays at or "
        "under %s when both conditions of the bound hold; its worst measured row was %s (%s). At least one of the two can fire in up "
        "to %s of calibrated rows; in the worst row measured here it fired in %s (%s)." % (
            A, A, p1(f["one"]), where(f["one_row"]), "%g%%" % (200 * ALPHA), p1(f["either"]), where(f["either_row"])),
        "- **Errors that cancel across probability bands are invisible.** An agent too sure above 80%% and not "
        "sure enough below it, by 15 points each way, showed a confidence flag in %s of logs of %d forecasts "
        "and %s of logs of %d: about what a calibrated agent shows. Only the reliability table can show it." % (
            p1(f["bands"][100]["confidence"]), 100, p1(f["bands"][300]["confidence"]), 300),
        "- **Linked outcomes break the bound.** The tests assume independent outcomes. The same question asked "
        "several times, or several results of one run, make flags easier to get, and the tool cannot detect "
        "that. Measured on calibrated agents: with %d batches of %d forecasts, %s linked, the plain report "
        "showed at least one flag in %s of logs. `--cluster batch` is an experimental answer (below) and costs "
        "most of the power: on a textbook too-sure agent with %d forecasts in %d batches, TOO SURE fired in %s "
        "of logs with it and %s without." % (
            f["linked_worst"]["batches"], f["linked_worst"]["size"],
            "fully" if f["linked_worst"]["link"] == "full" else "half", p1(f["linked_worst"]["plain_either"]),
            f["cluster_cost"]["batches"] * f["cluster_cost"]["size"], f["cluster_cost"]["batches"],
            p0(f["cluster_cost"]["cluster_confidence"]), p0(f["cluster_cost"]["plain_confidence"])),
        "- **Choosing what to forecast in the light of the record breaks the bound.** The %s is proven for "
        "stated probabilities that do not depend on earlier outcomes. A calibrated agent that changes what it "
        "takes on after a bad run is flagged more often, even with one look at a size chosen in advance. "
        "Measured at %d forecasts, on agents that state 5–95%% until their record shows a flag: one that then "
        "takes only easy tasks (stated 97%%, true 97%%) was flagged by the lean test in %s of logs and by the "
        "confidence test in %s; one that then states only certain claims (100%%, always true) in %s and %s. "
        "The tool cannot see this from the log." % (
            A, f["adaptive"]["easy"]["n"], p1(f["adaptive"]["easy"]["lean"]), p1(f["adaptive"]["easy"]["confidence"]),
            p1(f["adaptive"]["certain"]["lean"]), p1(f["adaptive"]["certain"]["confidence"])),
        "- **Looking again and again breaks the bound.** The %s holds for one look at a size chosen in advance. "
        "Measured: %s. Decide in advance when to look." % (A, looks_sentence(f)),
        "- **A lean flag next to TOO SURE says nothing about direction.** On an agent built to be too extreme "
        "with no lean at all, the lean test fired in %s of logs of 30 forecasts and %s of logs of 100. The "
        "label then carries a caveat." % (p0(f["extreme"][30]["lean"]), p0(f["extreme"][100]["lean"])),
    ])


def demo_report():
    return markdown(build(Log(DEMO))).replace(str(DEMO), "examples/demo-log.jsonl")


def block_demo(res):
    lines = []
    for line in demo_report().splitlines()[2:]:  # without the title
        lines.append(("##" + line) if line.startswith("## ") else line)
    clustered = markdown(build(Log(DEMO), by=("agent",), cluster="batch")).replace(str(DEMO), "examples/demo-log.jsonl")
    banner = [ln for ln in clustered.splitlines() if ln.startswith("**Experimental")][0]
    rows = [ln for ln in clustered.splitlines() if ln.startswith(("| explorer ", "| oracle "))]
    lines += ["#### The same two flagged agents with `--cluster batch` (experimental)", "",
              "The batches here are not really linked, so this shows what `--cluster` costs: both flags go.",
              "", "> " + banner, "", "```"] + rows + ["```"]
    return "\n".join(lines).rstrip("\n")


def table(header, rows):
    return "\n".join(["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def block_rates(res):
    out = ["From `python3 benchmarks/false_alarm.py` (seeded; %d simulated logs per row, a tenth of that for "
           "rows of 1,000+ forecasts and for repeated looks; stated probabilities drawn uniformly in the range, or "
           "each one of two values where the row says \"or\"). Rows are seeded separately, so the same setup "
           "measured in two tables gives slightly different figures. The script takes a long time." % res["runs"], "",
           "**False flags, independent forecasts** (agents calibrated by construction; \"either\" = at least "
           "one of the two flags):", "",
           table(["n", "stated probabilities", "logs", "lean", "confidence", "either"],
                 [(r["n"], r["stated"], r["logs"], p1(r["lean"]), p1(r["confidence"]), p1(r["either"]))
                  for r in res["false_alarm"]]), "",
           "**Experimental `--cluster batch`, calibrated agents with linked batches** (\"full\": each batch "
           "decided by one draw; \"half\": each forecast uses its batch's draw half of the time; \"p below %s\" "
           "measures the test itself, \"flagged\" is what the report prints, which gives no verdict under %d "
           "batches):" % (A, MIN_N_FOR_VERDICT), "",
           table(["batches × size", "stated", "link", "lean: p below " + A, "confidence: p below " + A,
                  "lean flagged", "confidence flagged"],
                 [("%d × %d" % (r["batches"], r["size"]), r["p"], r["link"], p1(r["lean_p_below_5"]),
                   p1(r["confidence_p_below_5"]),
                   p1(r["lean_flagged"]) if r["verdict_given"] else "no verdict",
                   p1(r["confidence_flagged"]) if r["verdict_given"] else "no verdict") for r in res["cluster"]]), "",
           "**Linked outcomes, plain report and `--cluster batch` on the same logs** (\"calibrated\": share of "
           "logs with at least one false flag; \"too sure\": the textbook too-sure agent with independent "
           "outcomes filed in batches, share of logs with a confidence flag):", "",
           table(["agent", "batches × size", "stated", "link", "logs", "plain report", "with --cluster"],
                 [(r["agent"], "%d × %d" % (r["batches"], r["size"]), r["stated"], r["link"], r["logs"],
                   p1(r["plain_either"] if r["agent"] == "calibrated" else r["plain_confidence"]),
                   p1(r["cluster_either"] if r["agent"] == "calibrated" else r["cluster_confidence"]))
                  for r in res["linked"]]), "",
           "**A calibrated agent that chooses its next forecast by its record** (states 5–95%% until its record "
           "shows a flag, then only \"easy\" tasks stated and true at 97%%, or only \"certain\" claims at 100%%; "
           "one look at n):".replace("%%", "%"), "",
           table(["n", "after a flag the agent takes", "logs", "lean", "confidence", "either"],
                 [(r["n"], r["policy"], r["logs"], p1(r["lean"]), p1(r["confidence"]), p1(r["either"]))
                  for r in res["adaptive"]]), "",
           "**Looking again and again** (calibrated agents, stated 5–95%; share of logs flagged at least once):", "",
           table(["looked up to n", "every", "logs", "lean flagged at least once", "confidence flagged at least once"],
                 [(r["upto"], "resolution" if r["every"] == 1 else "%d resolutions" % r["every"], r["logs"],
                   p0(r["lean"]), p0(r["confidence"])) for r in res["looks"]]), "",
           "**Detection** (\"slope g\": stated 5–95%, true chance = expit(g × logit(stated)); g below 1 is too "
           "sure, g above 1 not sure enough):", "",
           table(["n", "agent", "stated probabilities", "lean flagged", "confidence flagged"],
                 [(r["n"], r["agent"], r["stated"], p0(r["lean"]), p0(r["confidence"])) for r in res["detection"]])]
    return "\n".join(out)


def block_skill(res):
    f = figures(res)
    return "\n".join([
        "- \"no flag at this sample size\" is **not** \"calibrated\". Never say an agent is calibrated. Say the",
        "  two tests did not fire, and give the power the report prints: against a textbook too-sure agent the",
        "  confidence test fired in %s." % three(f["text"], "confidence"),
        "- A calibrated row shows at least one of the two flags more often than %s, because it is tested twice:" % A,
        "  up to %s; %s of calibrated logs in the worst row measured." % ("%g%%" % (200 * ALPHA), p1(f["either"])),
        "- When a flagged row is mostly linked forecasts, say the flag may be an artefact: on calibrated agents with",
        "  %d batches of %d %s linked forecasts, the plain report showed a flag in %s of logs." % (
            f["linked_worst"]["batches"], f["linked_worst"]["size"],
            "fully" if f["linked_worst"]["link"] == "full" else "half", p1(f["linked_worst"]["plain_either"])),
        "- Read the report at points decided in advance (for example every %d new resolutions), not after every" % ROUGH_N,
        "  resolution. Measured: %s." % looks_sentence(f),
        "- A flag assumes the agent did not choose what to forecast by looking at its record. If it switched to",
        "  safer claims after a bad run, say the flag may be an artefact: a calibrated agent doing that was",
        "  flagged by the confidence test in %s to %s of logs of %d forecasts." % (
            p1(min(r["confidence"] for r in res["adaptive"])), p1(max(r["confidence"] for r in res["adaptive"])),
            res["adaptive"][0]["n"]),
        "- If LEANS YES/NO appears together with TOO SURE, say the lean may come from being too sure: on an agent",
        "  built to be too extreme with no lean, the lean test still fired in %s of logs of 30 forecasts." % p0(f["extreme"][30]["lean"]),
    ])


def block_changelog(res):
    f = figures(res)
    return ("- Measured in this version (worst rows of `benchmarks/results.json`): one test on calibrated, "
            "independent forecasts %s; at least one of a row's two tests %s; TOO SURE against the textbook "
            "too-sure agent fired in %s." % (p1(f["one"]), p1(f["either"]), three(f["text"], "confidence")))


BLOCKS = {"limits": block_limits, "demo": block_demo, "rates": block_rates, "skill": block_skill,
          "changelog": block_changelog}
_BLOCK = re.compile(r"(<!-- gen:(\w+) -->\n)(.*?)(<!-- /gen:\2 -->)", re.S)


def fill(text, res):
    def sub(m):
        return m.group(1) + BLOCKS[m.group(2)](res) + "\n" + m.group(4)
    return _BLOCK.sub(sub, text)


def strip_blocks(text):
    return _BLOCK.sub("", text)


def measured_py(res):
    f = figures(res)
    t = {n: {"lean": r["lean"], "confidence": r["confidence"]} for n, r in f["text"].items()}
    return ('"""Generated by tools/docs.py from benchmarks/results.json. Do not edit by hand."""\n'
            "LOGS_PER_ROW = %d\n"
            "# Share of simulated logs (%%) flagged for a textbook too-sure agent: true log-odds =\n"
            "# 0.5 x stated log-odds, stated probabilities uniform on 5-95%%. Keyed by forecasts per log.\n"
            "TEXTBOOK_TOO_SURE = %r\n"
            "# Worst measured rows for calibrated agents with independent forecasts (%% of logs flagged).\n"
            "WORST_ONE_TEST = %r\n"
            "WORST_EITHER = %r\n"
            "# What --cluster costs: confidence flags (%%) on a textbook too-sure agent, same logs.\n"
            "CLUSTER_COST = %r\n" % (res["runs"], t, f["one"], f["either"],
                                     {"forecasts": f["cluster_cost"]["batches"] * f["cluster_cost"]["size"],
                                      "batches": f["cluster_cost"]["batches"],
                                      "with_cluster": f["cluster_cost"]["cluster_confidence"],
                                      "without": f["cluster_cost"]["plain_confidence"]}))


def attacks_md(res):
    import attacks
    return attacks.render(res, figures(res))


def targets(res):
    """path -> the text it must hold."""
    out = {}
    exec(measured_py(res), measured.__dict__)  # the demo report below reads these values
    for name in BLOCK_FILES:
        out[ROOT / name] = fill((ROOT / name).read_text(encoding="utf-8"), res)
    out[ROOT / "agent_calibration" / "measured.py"] = measured_py(res)
    out[ROOT / "ATTACKS.md"] = attacks_md(res)
    return out


def main(argv):
    res = load()
    stale = []
    for path, text in targets(res).items():
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(path)
            if "--write" in argv:
                path.write_text(text, encoding="utf-8")
    if "--write" in argv:
        print("rewrote %d file(s)%s" % (len(stale), ": " + ", ".join(str(p.relative_to(ROOT)) for p in stale) if stale else ""))
        return 0
    for p in stale:
        print("out of date: %s (run python3 tools/docs.py --write)" % p.relative_to(ROOT))
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
