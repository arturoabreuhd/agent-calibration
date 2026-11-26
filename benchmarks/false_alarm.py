"""How often do the verdicts fire? Seeded Monte Carlo, standard library only.

Every measured rate quoted in README.md, SKILL.md, CHANGELOG.md, ATTACKS.md
and in the report itself comes from this script, through
``benchmarks/results.json`` (see ``tools/docs.py``).

Sections:

1. ``false_alarm``: independent forecasts, agents calibrated by construction
   (each claim comes true with exactly the stated probability). "either" is
   the share of logs showing at least one flag (lean or confidence).
2. ``cluster``: calibrated agents with --cluster batch, batches fully linked
   (one draw decides every forecast in a batch) or half linked (each forecast
   uses its batch's draw with probability 1/2, its own otherwise).
3. ``looks``: a calibrated agent whose report is read after every resolution
   from 10 on (or every 10th, for 300); share of logs flagged at least once.
4. ``detection``:
   - "half": claims come true at half the stated probability;
   - "extreme": says 80-95% or 5-20%, true chance 0.5 + 0.3 x (stated - 0.5);
   - "slope g": the textbook model of over/under-confidence, stated p uniform
     on 5-95%, true chance expit(g x logit(p)); g < 1 is too sure.
   - "bands": too sure above 80% and not sure enough below, by 15 points.
5. ``linked``: what linked outcomes do to the plain report, and what
   --cluster batch costs in detection.
6. ``adaptive``: a calibrated agent whose next forecast depends on how its
   record looks so far; the bound on false flags does not cover it.
7. ``retired``: the tests earlier versions used (benchmarks/retired.py), on
   the same calibrated logs as the current test, to give ATTACKS.md its sizes.

Run:
    python3 benchmarks/false_alarm.py            # print the tables (5,000 logs per row; several minutes)
    python3 benchmarks/false_alarm.py --write    # also rewrite benchmarks/results.json
    python3 benchmarks/false_alarm.py --check    # rerun everything and compare with results.json

Rows with 1,000+ forecasts and the ``looks`` rows use a tenth of the logs.
"""
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from agent_calibration.score import ALPHA, MIN_N_FOR_VERDICT, summarize  # noqa: E402
import retired  # noqa: E402

RESULTS = HERE / "results.json"
RUNS = 5000

FALSE_ALARM_ROWS = [  # (n, low, high)
    (10, 0.05, 0.05), (10, 0.05, 0.15), (10, 0.05, 0.95), (30, 0.01, 0.10), (30, 0.05, 0.30),
    (30, 0.25, 0.60), (30, 0.50, 0.90), (30, 0.85, 0.99), (30, 0.05, 0.95), (100, 0.05, 0.95),
    (300, 0.05, 0.95), (2001, 0.002, 0.002), (3000, 0.003, 0.003),
    (300, 0.10, 0.90, "ends"), (1000, 0.10, 0.90, "ends"),  # each forecast is exactly the low or the high value
]
CLUSTER_ROWS = [  # (batches, size, p, link)
    (4, 10, 0.30, "full"), (5, 10, 0.10, "full"), (10, 3, 0.30, "full"), (4, 10, 0.70, "full"),
    (30, 10, 0.70, "full"), (100, 3, 0.30, "full"), (10, 3, 0.30, "half"), (30, 10, 0.70, "half"),
    (2, 5, 0.05, "full"), (20, 3, 0.05, "full"),
]
LOOK_ROWS = [(50, 1), (100, 1), (300, 10)]  # (looked up to n, every k resolutions)
POWER_ROWS = [  # (n, kind, stated label)
    (10, "half", "25–60%"), (30, "half", "25–60%"), (100, "half", "25–60%"),
    (30, "extreme", "80–95% or 5–20%"), (100, "extreme", "80–95% or 5–20%"),
    (30, 0.5, "5–95%"), (100, 0.5, "5–95%"), (300, 0.5, "5–95%"),
    (30, 0.7, "5–95%"), (100, 0.7, "5–95%"), (300, 0.7, "5–95%"),
    (30, 2.0, "5–95%"), (100, 2.0, "5–95%"),
    (100, "bands", "55–75% or 80–95%"), (300, "bands", "55–75% or 80–95%"),
]
LINKED_ROWS = [  # (batches, size, p, link, what): linked outcomes and the tests that ignore or allow for them
    (10, 3, 0.30, "full", "calibrated"), (30, 10, 0.70, "half", "calibrated"), (30, 10, 0.70, "full", "calibrated"),
    (10, 3, None, "none", "too sure"), (30, 10, None, "none", "too sure"), (100, 3, None, "none", "too sure"),
    (5, 10, 0.10, "full", "calibrated"), (4, 10, 0.30, "full", "calibrated"),
]
ADAPTIVE_ROWS = [(100, "easy"), (100, "certain")]  # (n, what the agent does once its record shows a flag)
RETIRED_ROWS = [  # (which retired test, setup); the setup reuses the generators above
    ("student_t", (10, 0.05, 0.05)), ("student_t", (10, 0.05, 0.15)), ("student_t", (30, 0.01, 0.10)),
    ("student_t", (30, 0.25, 0.60)),
    ("normal_large_n", (2001, 0.002, 0.002)), ("normal_large_n", (3000, 0.003, 0.003)),
    ("cluster_normal", (4, 10, 0.30, "full")), ("cluster_normal", (5, 10, 0.10, "full")),
    ("cluster_normal", (10, 3, 0.30, "full")), ("cluster_normal", (2, 5, 0.05, "full")),
]


def flags(pairs, clusters=None, raw=False):
    """(lean flagged, confidence flagged) as the report would print them.
    With raw=True, clusters below the minimum still count when p < 5%, to
    measure the test itself where the report gives no verdict."""
    s = summarize(pairs, clusters)
    if s["n"] < MIN_N_FOR_VERDICT:
        return False, False
    if clusters is not None and s["test_units"] < MIN_N_FOR_VERDICT and not raw:
        return False, False
    lean = s["p_value"] < ALPHA
    conf = s["confidence_n"] >= MIN_N_FOR_VERDICT and s["confidence_p_value"] < ALPHA
    return lean, conf


def expit(x):
    return 1.0 / (1.0 + math.exp(-x))


def pct(count, runs):
    return round(100.0 * count / runs, 1)


def make_independent(rng, n, lo, hi, mode=None):
    if mode == "ends":
        ps = [rng.choice((lo, hi)) for _ in range(n)]
    else:
        ps = [round(rng.uniform(lo, hi), 3) for _ in range(n)]
    return [(p, 1 if rng.random() < p else 0) for p in ps], None


def make_cluster(rng, nb, size, p, link):
    pairs, cl = [], []
    for b in range(nb):
        u = rng.random()
        for _ in range(size):
            shared = link == "full" or rng.random() < 0.5
            pairs.append((p, 1 if (u if shared else rng.random()) < p else 0))
            cl.append("b%d" % b)
    return pairs, cl


def make_power(rng, n, kind):
    pairs = []
    for _ in range(n):
        if kind == "half":
            p = round(rng.uniform(0.25, 0.60), 2)
            t = 0.5 * p
        elif kind == "extreme":
            p = round(rng.choice([rng.uniform(0.80, 0.95), rng.uniform(0.05, 0.20)]), 2)
            t = 0.5 + 0.3 * (p - 0.5)
        elif kind == "bands":  # too sure when very sure, not sure enough when mildly sure
            if rng.random() < 0.5:
                p = round(rng.uniform(0.80, 0.95), 2)
                t = p - 0.15
            else:
                p = round(rng.uniform(0.55, 0.75), 2)
                t = p + 0.15
        else:
            p = round(rng.uniform(0.05, 0.95), 2)
            t = expit(kind * math.log(p / (1 - p)))
        pairs.append((p, 1 if rng.random() < t else 0))
    return pairs, None


def tally(make, runs, seed, raw=False):
    rng = random.Random(seed)
    a = b = c = 0
    for _ in range(runs):
        pairs, clusters = make(rng)
        lean, conf = flags(pairs, clusters, raw)
        a += lean
        b += conf
        c += lean or conf
    return pct(a, runs), pct(b, runs), pct(c, runs)


def stated_label(lo, hi):
    return "%g%%" % (100 * lo) if lo == hi else "%g–%g%%" % (100 * lo, 100 * hi)


def row_false_alarm(i, runs=RUNS):
    n, lo, hi = FALSE_ALARM_ROWS[i][:3]
    mode = FALSE_ALARM_ROWS[i][3] if len(FALSE_ALARM_ROWS[i]) > 3 else None
    r = runs if n < 1000 else max(200, runs // 10)
    a, b, c = tally(lambda rng: make_independent(rng, n, lo, hi, mode), r, 1 + i)
    label = "%g%% or %g%%" % (100 * lo, 100 * hi) if mode == "ends" else stated_label(lo, hi)
    return {"n": n, "stated": label, "logs": r, "lean": a, "confidence": b, "either": c}


def row_cluster(i, runs=RUNS):
    nb, size, p, link = CLUSTER_ROWS[i]
    a, b, _ = tally(lambda rng: make_cluster(rng, nb, size, p, link), runs, 51 + i, raw=True)
    given = nb >= MIN_N_FOR_VERDICT
    # "p_below_5" measures the test itself; "flagged" is what the report prints
    # (no verdict, so no flag, under the minimum number of clusters).
    return {"batches": nb, "size": size, "p": "%g%%" % (100 * p), "link": link, "logs": runs,
            "lean_p_below_5": a, "confidence_p_below_5": b, "verdict_given": given,
            "lean_flagged": a if given else 0.0, "confidence_flagged": b if given else 0.0}


def row_looks(i, runs=RUNS):
    upto, step = LOOK_ROWS[i]
    r = max(200, runs // 10)
    rng = random.Random(201 + i)
    a = b = 0
    for _ in range(r):
        pairs = []
        seen_a = seen_b = False
        for n in range(1, upto + 1):
            p = round(rng.uniform(0.05, 0.95), 2)
            pairs.append((p, 1 if rng.random() < p else 0))
            if n >= MIN_N_FOR_VERDICT and (n % step == 0) and not (seen_a and seen_b):
                lean, conf = flags(pairs)
                seen_a = seen_a or lean
                seen_b = seen_b or conf
        a += seen_a
        b += seen_b
    return {"upto": upto, "every": step, "logs": r, "lean": pct(a, r), "confidence": pct(b, r)}


def row_detection(i, runs=RUNS):
    n, kind, label = POWER_ROWS[i]
    a, b, _ = tally(lambda rng: make_power(rng, n, kind), runs, 101 + i)
    if kind == "half":
        who = "comes true at half the stated chance"
    elif kind == "extreme":
        who = "too extreme (90% is really 62%)"
    elif kind == "bands":
        who = "too sure above 80%, not sure enough below (15 points each way)"
    else:
        who = "slope %g (%s)" % (kind, "too sure" if kind < 1 else "not sure enough")
    return {"n": n, "kind": kind, "agent": who, "stated": label, "logs": runs, "lean": a, "confidence": b}


def row_linked(i, runs=RUNS):
    """The same logs scored by the plain report and with --cluster batch."""
    nb, size, p, link, what = LINKED_ROWS[i]
    rng = random.Random(401 + i)
    plain = clustered = plain_conf = clustered_conf = 0
    for _ in range(runs):
        if what == "calibrated":
            pairs, cl = make_cluster(rng, nb, size, p, link)
        else:  # textbook too-sure agent, independent outcomes, forecasts filed in batches
            pairs, _ = make_power(rng, nb * size, 0.5)
            cl = ["b%d" % (j // size) for j in range(nb * size)]
        a, b = flags(pairs)
        c, d = flags(pairs, cl)
        plain += a or b
        clustered += c or d
        plain_conf += b
        clustered_conf += d
    return {"batches": nb, "size": size, "stated": ("%g%%" % (100 * p)) if p else "5–95%", "link": link,
            "agent": what, "logs": runs, "plain_either": pct(plain, runs), "cluster_either": pct(clustered, runs),
            "plain_confidence": pct(plain_conf, runs), "cluster_confidence": pct(clustered_conf, runs)}


def row_adaptive(i, runs=RUNS):
    """A calibrated agent, independent outcomes, one look at n chosen in advance, but what the
    agent forecasts next depends on its record: it states 5-95% until its record so far shows a
    flag, and from then on only takes easy tasks (stated 97%, true 97%) or only states certain
    claims (stated 100%, always true). Every forecast is calibrated; the bound still fails."""
    n, policy = ADAPTIVE_ROWS[i]
    r = max(200, runs // 10)
    rng = random.Random(501 + i)
    a = b = c = 0
    for _ in range(r):
        pairs, switched = [], False
        for k in range(n):
            if not switched and k >= MIN_N_FOR_VERDICT:
                lean, conf = flags(pairs)
                switched = lean or conf
            if switched:
                p = 0.97 if policy == "easy" else 1.0
            else:
                p = round(rng.uniform(0.05, 0.95), 2)
            pairs.append((p, 1 if rng.random() < p else 0))
        lean, conf = flags(pairs)
        a += lean
        b += conf
        c += lean or conf
    return {"n": n, "policy": policy, "logs": r, "lean": pct(a, r), "confidence": pct(b, r), "either": pct(c, r)}


def row_retired(i, runs=RUNS):
    which, setup = RETIRED_ROWS[i]
    if which == "cluster_normal":
        nb, size, p, link = setup
        make = lambda rng: make_cluster(rng, nb, size, p, link)  # noqa: E731
        label, r = "%d batches × %d at %g%%, fully linked" % (nb, size, 100 * p), runs
    else:
        n, lo, hi = setup
        make = lambda rng: make_independent(rng, n, lo, hi)  # noqa: E731
        label, r = "%d forecasts at %s" % (n, stated_label(lo, hi)), (runs if n < 2000 else max(200, runs // 10))
    rng = random.Random(301 + i)
    old = new = 0
    for _ in range(r):
        pairs, clusters = make(rng)
        old += getattr(retired, which)(pairs, clusters)
        new += flags(pairs, clusters)[0]
    return {"test": which, "setup": label, "logs": r, "retired": pct(old, r), "current": pct(new, r)}


SECTIONS = [("false_alarm", row_false_alarm, FALSE_ALARM_ROWS), ("cluster", row_cluster, CLUSTER_ROWS),
            ("looks", row_looks, LOOK_ROWS), ("detection", row_detection, POWER_ROWS),
            ("retired", row_retired, RETIRED_ROWS), ("linked", row_linked, LINKED_ROWS),
            ("adaptive", row_adaptive, ADAPTIVE_ROWS)]


def run_all(runs=RUNS, progress=None):
    out = {"runs": runs, "alpha": ALPHA, "min_n": MIN_N_FOR_VERDICT}
    for name, fn, rows in SECTIONS:
        out[name] = []
        for i in range(len(rows)):
            out[name].append(fn(i, runs))
            if progress:
                progress(name, out[name][-1])
    return out


def dumps(results):
    return json.dumps(results, indent=1, ensure_ascii=False, sort_keys=True) + "\n"


def main(argv):
    mode = [a for a in argv if a.startswith("--")]
    runs = int([a for a in argv if not a.startswith("--")][0]) if [a for a in argv if not a.startswith("--")] else RUNS
    results = run_all(runs, progress=lambda name, row: print(name, json.dumps(row, ensure_ascii=False), flush=True))
    if "--write" in mode:
        if runs != RUNS:
            raise SystemExit("--write needs the default number of logs (%d)" % RUNS)
        RESULTS.write_text(dumps(results), encoding="utf-8")
        print("wrote %s; now run: python3 tools/docs.py --write" % RESULTS)
    if "--check" in mode:
        same = RESULTS.read_text(encoding="utf-8") == dumps(results)
        print("results.json %s a fresh run" % ("matches" if same else "DOES NOT MATCH"))
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
