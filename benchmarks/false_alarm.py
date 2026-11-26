"""How often do the verdicts fire? Seeded Monte Carlo, standard library only.

1. False alarms, independent forecasts: agents calibrated by construction
   (each claim comes true with exactly the stated probability). "either" is
   the share of rows showing at least one flag (lean or confidence).
2. False alarms with --cluster batch: calibrated agents whose batches are
   fully linked (one draw decides every forecast in a batch: forecast i comes
   true when U < p_i) or half linked (each forecast uses its batch's draw with
   probability 1/2, its own otherwise).
3. Looking again and again: a calibrated agent whose report is read after
   every resolution from 10 on (or every 10th, for 300); share of logs flagged
   at least once by then.
4. Detection:
   - "half": claims come true at half the stated probability;
   - "extreme": says 80-95% or 5-20%, true chance 0.5 + 0.3 x (stated - 0.5);
   - "slope g": the textbook model of over/under-confidence, stated p uniform
     on 5-95%, true chance expit(g x logit(p)); g < 1 is too sure, g > 1 not
     sure enough.

Run:  python3 benchmarks/false_alarm.py [runs]     (default 5000 per row,
about 15 minutes; rows with 2,000+ forecasts use a tenth of that). The README tables come from
the default run.
"""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent_calibration.score import ALPHA, MIN_N_FOR_VERDICT, summarize  # noqa: E402

FALSE_ALARM_ROWS = [  # (n, low, high) ; low None = constant high
    (10, 0.05, 0.05), (10, 0.05, 0.15), (10, 0.05, 0.95), (30, 0.01, 0.10), (30, 0.05, 0.30),
    (30, 0.25, 0.60), (30, 0.50, 0.90), (30, 0.85, 0.99), (30, 0.05, 0.95), (100, 0.05, 0.95),
    (300, 0.05, 0.95), (2001, 0.002, 0.002), (3000, 0.003, 0.003),
]
CLUSTER_ROWS = [  # (batches, size, p, link)
    (4, 10, 0.30, "full"), (5, 10, 0.10, "full"), (10, 3, 0.30, "full"), (4, 10, 0.70, "full"),
    (30, 10, 0.70, "full"), (100, 3, 0.30, "full"), (10, 3, 0.30, "half"), (30, 10, 0.70, "half"),
]
POWER_ROWS = [  # (n, kind, label)
    (10, "half", "25–60%"), (30, "half", "25–60%"), (100, "half", "25–60%"),
    (30, "extreme", "80–95% or 5–20%"), (100, "extreme", "80–95% or 5–20%"),
    (30, 0.5, "5–95%"), (100, 0.5, "5–95%"), (300, 0.5, "5–95%"),
    (30, 0.7, "5–95%"), (100, 0.7, "5–95%"), (300, 0.7, "5–95%"),
    (30, 2.0, "5–95%"), (100, 2.0, "5–95%"),
]


def flags(pairs, clusters=None):
    s = summarize(pairs, clusters)
    if s["n"] < MIN_N_FOR_VERDICT:
        return False, False
    lean = s["p_value"] < ALPHA
    conf = s["confidence_n"] >= MIN_N_FOR_VERDICT and s["confidence_p_value"] < ALPHA
    return lean, conf


def tally(make, runs, seed):
    rng = random.Random(seed)
    a = b = c = 0
    for _ in range(runs):
        pairs, clusters = make(rng)
        lean, conf = flags(pairs, clusters)
        a += lean
        b += conf
        c += lean or conf
    return 100.0 * a / runs, 100.0 * b / runs, 100.0 * c / runs


def expit(x):
    return 1.0 / (1.0 + math.exp(-x))


def main(runs=5000):
    print("False alarms, independent forecasts (calibrated agents)")
    print("| n | stated probabilities | logs | lean | confidence | either |\n|---|---|---|---|---|---|")
    for i, (n, lo, hi) in enumerate(FALSE_ALARM_ROWS):
        r = runs if n < 2000 else max(200, runs // 10)

        def make(rng, n=n, lo=lo, hi=hi):
            ps = [round(rng.uniform(lo, hi), 3) for _ in range(n)]
            return [(p, 1 if rng.random() < p else 0) for p in ps], None
        a, b, c = tally(make, r, 1 + i)
        label = "%g%%" % (100 * lo) if lo == hi else "%g–%g%%" % (100 * lo, 100 * hi)
        print("| %d | %s | %d | %.1f%% | %.1f%% | %.1f%% |" % (n, label, r, a, b, c))

    print("\nFalse alarms with --cluster batch (calibrated agents, linked batches)")
    print("| batches × size | p | link | lean | confidence |\n|---|---|---|---|---|")
    for i, (nb, size, p, link) in enumerate(CLUSTER_ROWS):
        def make(rng, nb=nb, size=size, p=p, link=link):
            pairs, cl = [], []
            for b in range(nb):
                u = rng.random()
                for _ in range(size):
                    shared = link == "full" or rng.random() < 0.5
                    pairs.append((p, 1 if (u if shared else rng.random()) < p else 0))
                    cl.append("b%d" % b)
            return pairs, cl
        a, b, _ = tally(make, runs, 51 + i)
        print("| %d × %d | %g%% | %s | %.1f%% | %.1f%% |" % (nb, size, 100 * p, link, a, b))

    print("\nLooking after every resolution (calibrated agents, stated 5–95%%), %d logs per row" % max(200, runs // 10))
    print("| looked up to n | every | lean flagged at least once | confidence flagged at least once |\n|---|---|---|---|")
    for i, (upto, step) in enumerate([(50, 1), (100, 1), (300, 10)]):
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
        print("| %d | %s | %.0f%% | %.0f%% |" % (upto, "resolution" if step == 1 else "%d resolutions" % step,
                                                100.0 * a / r, 100.0 * b / r))

    print("\nDetection")
    print("| n | agent | stated probabilities | lean flagged | confidence flagged |\n|---|---|---|---|---|")
    for i, (n, kind, label) in enumerate(POWER_ROWS):
        def make(rng, n=n, kind=kind):
            pairs = []
            for _ in range(n):
                if kind == "half":
                    p = round(rng.uniform(0.25, 0.60), 2)
                    t = 0.5 * p
                elif kind == "extreme":
                    p = round(rng.choice([rng.uniform(0.80, 0.95), rng.uniform(0.05, 0.20)]), 2)
                    t = 0.5 + 0.3 * (p - 0.5)
                else:
                    p = round(rng.uniform(0.05, 0.95), 2)
                    t = expit(kind * math.log(p / (1 - p)))
                pairs.append((p, 1 if rng.random() < t else 0))
            return pairs, None
        a, b, _ = tally(make, runs, 101 + i)
        if kind == "half":
            who = "comes true at half the stated chance"
        elif kind == "extreme":
            who = "too extreme (90% is really 62%)"
        else:
            who = "slope %g (%s)" % (kind, "too sure" if kind < 1 else "not sure enough")
        print("| %d | %s | %s | %.0f%% | %.0f%% |" % (n, who, label, a, b))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 5000)
