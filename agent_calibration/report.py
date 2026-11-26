"""Turn a log into numbers: overall, per agent, per model, reliability table."""
from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from .log import Log
from .score import MIN_N_FOR_VERDICT, reliability_table, summarize

GROUP_FIELDS = ("agent", "model", "batch", "tag", "source")
CLUSTER_FIELDS = ("batch", "agent", "model")


def _keys(f: dict, field: str) -> List[str]:
    if field == "tag":
        return list(f.get("tags") or []) or ["(no tag)"]
    v = f.get(field)
    return [v if v else "(none)"]


def collect(log: Log, live_only: bool = False, today: Optional[date] = None) -> dict:
    today = today or log.clock().date()
    st = log.state()
    scored, counts = [], {"forecasts": 0, "yes": 0, "no": 0, "void": 0, "open": 0,
                          "open_past_due": 0, "live": 0, "import": 0, "excluded_import": 0, "corrected": 0}
    open_past_due = []
    for fid, rec in st.items():
        f, r = rec["forecast"], rec["resolution"]
        counts["forecasts"] += 1
        src = f.get("source", "live")
        counts[src if src in ("live", "import") else "live"] += 1
        if live_only and src == "import":
            counts["excluded_import"] += 1
            continue
        if r is None:
            counts["open"] += 1
            try:
                due = date.fromisoformat(f["due"]) if f.get("due") else None
            except (TypeError, ValueError):
                due = None  # malformed by hand; verify reports it
            if due is not None and due < today:
                counts["open_past_due"] += 1
                open_past_due.append(f)
            continue
        counts[r["outcome"]] += 1
        if "corrected_from" in rec:
            counts["corrected"] += 1
        if r["outcome"] in ("yes", "no"):
            scored.append((f, 1 if r["outcome"] == "yes" else 0))
    return {"scored": scored, "counts": counts, "open_past_due": open_past_due}


def _cluster_labels(scored, cluster: Optional[str]):
    if not cluster:
        return None
    # A forecast with no value for the field is its own cluster.
    return [(f.get(cluster) or ("_single_" + f["id"])) for f, _ in scored]


def build(log: Log, by=("agent", "model"), cluster: Optional[str] = None, bins: int = 5,
          live_only: bool = False, today: Optional[date] = None) -> dict:
    for field in by:
        if field not in GROUP_FIELDS:
            raise ValueError("cannot group by %r" % field)
    data = collect(log, live_only=live_only, today=today)
    scored = data["scored"]
    pairs = [(f["probability"], o) for f, o in scored]
    overall = summarize(pairs, _cluster_labels(scored, cluster))
    groups: Dict[str, List[dict]] = {}
    for field in by:
        buckets: Dict[str, list] = {}
        for f, o in scored:
            for k in _keys(f, field):
                buckets.setdefault(k, []).append((f, o))
        rows = []
        for k, items in buckets.items():
            s = summarize([(f["probability"], o) for f, o in items], _cluster_labels(items, cluster))
            s["group"] = k
            rows.append(s)
        rows.sort(key=lambda r: (-r["n"], r["group"]))
        groups[field] = rows
    return {
        "log": str(log.path),
        "counts": data["counts"],
        "open_past_due": [{"id": f["id"], "agent": f.get("agent"), "due": f.get("due"),
                           "text": f.get("text")} for f in data["open_past_due"]],
        "cluster": cluster,
        "overall": overall,
        "groups": groups,
        "reliability": reliability_table(pairs, bins=bins),
    }


def _pct(x: Optional[float]) -> str:
    return "—" if x is None else "%.0f%%" % (100 * x)


def _num(x: Optional[float], d: int = 3) -> str:  # noqa: D103
    return "—" if x is None else ("%." + str(d) + "f") % x


def _signed(x: Optional[float]) -> str:
    return "—" if x is None else "%+.2f" % x


def _row(name: str, s: dict) -> str:
    return "| %s | %d | %s | %s (%d) | %s | %s | %s | %s | %s |" % (
        name, s["n"], _pct(s["mean_p"]), _pct(s["hit_rate"]), s["hits"], _num(s["brier"]),
        _num(s["brier_base_rate"]), _signed(s["bias"]), s["verdict"], s["confidence_verdict"])


HEADER = ("| | n | said (mean) | happened | Brier | Brier, base rate | bias | lean, as worded (5% test) "
          "| confidence (5% test) |\n|---|---|---|---|---|---|---|---|---|")


def markdown(rep: dict) -> str:
    c = rep["counts"]
    out = ["# Agent calibration report", ""]
    used = c["forecasts"] - c["excluded_import"]
    out.append("Log: `%s` · %d forecasts%s: %d resolved yes/no, %d void, %d still open (%d past their due date)."
               % (rep["log"], used, (" (of %d; imported ones left out)" % c["forecasts"]) if c["excluded_import"] else "",
                  c["yes"] + c["no"], c["void"], c["open"], c["open_past_due"]))
    if c["corrected"]:
        out.append("%d outcome(s) were corrected after first being recorded (`agent-cal correct`); the report "
                   "uses the corrected outcome." % c["corrected"])
    out.append("Logged live: %d · imported: %d%s."
               % (c["live"], c["import"],
                  " (left out: --live-only)" if c["excluded_import"] else
                  (" (their timing was not checked by this tool)" if c["import"] else "")))
    if rep["cluster"]:
        out.append("Verdicts also allow forecasts with the same `%s` to be fully linked (--cluster): each "
                   "p-value is the larger of the exact test with independent forecasts and with each `%s` "
                   "decided by one draw. Bias and every other column are still per forecast."
                   % (rep["cluster"], rep["cluster"]))
    out.append("")
    if c["open_past_due"]:
        out.append("**Warning:** %d forecasts are past their due date and unresolved. Unresolved misses "
                   "make a log look better than it is; resolve them (yes, no or void) before trusting "
                   "these numbers." % c["open_past_due"])
        out.append("")
    o = rep["overall"]
    if o["n"] == 0:
        out.append("Nothing to score yet: no forecast has been resolved yes or no.")
        return "\n".join(out) + "\n"
    out += ["## Overall", "", HEADER, _row("all", o), ""]
    if o["n"] < 30:
        out.append("Fewer than 30 resolved forecasts: treat every number here as rough.")
        out.append("")
    if o["n"] >= MIN_N_FOR_VERDICT:
        out.append("Each row is tested twice (lean and confidence); each test flags a calibrated row at "
                   "most 5% of the time.")
        out.append("")
    if o["observed_over_said"] is not None and o["n"] >= MIN_N_FOR_VERDICT:
        out.append("In this log, claims came true %.2f times as often as their stated probability "
                   "(%s said, %s happened)." % (o["observed_over_said"], _pct(o["mean_p"]), _pct(o["hit_rate"])))
        out.append("")
    for field, rows in rep["groups"].items():
        out += ["## By %s" % field, "", HEADER]
        out += [_row(r["group"], r) for r in rows]
        tested = sum(1 for r in rows if r["n"] >= MIN_N_FOR_VERDICT)
        out.append("")
        if field == "tag":
            out.append("A forecast with several tags is counted in each of them.")
        if tested > 1:
            out.append("%d rows here have verdicts, %d tests in all. Each flags a calibrated row at most 5%% of "
                       "the time, so on average up to %.2f flags here could come from chance alone." % (tested, 2 * tested, 0.1 * tested))
        out.append("")
    out += ["## Reliability (all resolved forecasts)", "",
            "Bins include their lower edge, not their upper one (20% falls in 20%–40%).", "",
            "| said | n | said (mean) | happened | 95% range of happened |", "|---|---|---|---|---|"]
    for r in rep["reliability"]:
        out.append("| %s–%s | %d | %s | %s (%d) | %s–%s |" % (
            _pct(r["lo"]), _pct(r["hi"]), r["n"], _pct(r["mean_p"]), _pct(r["hit_rate"]), r["hits"],
            _pct(r["ci_lo"]), _pct(r["ci_hi"])))
    out += ["", "## How to read this", "",
            "- **said**: the average probability given before the outcome. **happened**: how often the claims came true.",
            "- **Brier**: mean squared gap between probability and outcome (the usual 0-1 binary form; 0 is perfect). "
            "**Brier, base rate**: the score of always saying that row's final hit rate. It uses a rate nobody "
            "knew in advance, so it is a demanding baseline; a Brier above it means the probabilities did "
            "worse than one fixed number would have.",
            "- **bias**: average of (probability − outcome). Positive: claims came true less often than said.",
            "- **lean, as worded**: an exact two-sided test (at most 5%% false alarms) of whether the claims "
            "came true as often, in total, as the probabilities said. It depends on wording: \"tests pass: 90%%\" "
            "and \"tests fail: 10%%\" lean opposite ways. No verdict under %d." % MIN_N_FOR_VERDICT,
            "- **confidence**: the same test after folding each forecast to the side the agent favoured "
            "(40% that X happens = 60% that it does not). **sure**: average confidence in the favoured side; "
            "**right**: how often that side happened. TOO SURE means too extreme (overconfident); it does not "
            "depend on wording. Neither verdict replaces the reliability table.",
            "- Forecasts whose outcomes are linked (the same question, or several results of one run) are "
            "not independent. Give them a shared `--batch` and use `--cluster batch`. Separate questions "
            "from one reply should not share a batch.",
            ""]
    return "\n".join(out) + "\n"
