"""How often do the verdicts fire? Seeded Monte Carlo, standard library only.

False alarms: agents calibrated by construction (each claim comes true with
exactly the stated probability). Any lean or confidence flag is a false
alarm; each test promises at most 5%.

Detection, lean: claims come true at half the stated probability.
Detection, confidence: agents that say 80-95% or 5-20%, when the truth is
only 0.5 + 0.3 x (stated - 0.5) (90% is really 62%).

Run:  python3 benchmarks/false_alarm.py [runs]     (default 20000 per row)
The README table comes from the default run.
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent_calibration.score import ALPHA, MIN_N_FOR_VERDICT, summarize  # noqa: E402

FALSE_ALARM_ROWS = [  # (n, low, high)
    (10, 0.05, 0.05), (10, 0.05, 0.15), (10, 0.05, 0.30), (20, 0.05, 0.15), (30, 0.01, 0.10),
    (30, 0.05, 0.30), (30, 0.25, 0.60), (30, 0.50, 0.90), (30, 0.85, 0.99), (50, 0.05, 0.15),
    (100, 0.01, 0.10), (100, 0.25, 0.60),
]
POWER_ROWS = [(10, 0.25, 0.60, "half"), (30, 0.25, 0.60, "half"), (100, 0.25, 0.60, "half"),
              (30, 0.05, 0.30, "half"), (100, 0.05, 0.30, "half"),
              (10, None, None, "extreme"), (30, None, None, "extreme"), (100, None, None, "extreme")]


def stated(rng, lo, hi):
    if lo is None:  # extreme agent: high or low
        return round(rng.choice([rng.uniform(0.80, 0.95), rng.uniform(0.05, 0.20)]), 2)
    return round(rng.uniform(lo, hi), 2)


def rates(n, lo, hi, truth, runs, seed):
    rng = random.Random(seed)
    lean = conf = 0
    for _ in range(runs):
        ps = [stated(rng, lo, hi) for _ in range(n)]
        s = summarize([(p, 1 if rng.random() < truth(p) else 0) for p in ps])
        if n >= MIN_N_FOR_VERDICT:
            lean += s["p_value"] < ALPHA
            conf += s["confidence_n"] >= MIN_N_FOR_VERDICT and s["confidence_p_value"] < ALPHA
    return lean / runs, conf / runs


def label(lo, hi):
    if lo is None:
        return "80–95% or 5–20%"
    return "%.0f%%" % (100 * lo) if lo == hi else "%.0f–%.0f%%" % (100 * lo, 100 * hi)


def main(runs=20000):
    print("False alarms (calibrated agents), %d logs per row" % runs)
    print("| n | stated probabilities | lean flagged | confidence flagged |\n|---|---|---|---|")
    for i, (n, lo, hi) in enumerate(FALSE_ALARM_ROWS):
        a, b = rates(n, lo, hi, lambda p: p, runs, 1 + i)
        print("| %d | %s | %.1f%% | %.1f%% |" % (n, label(lo, hi), 100 * a, 100 * b))
    print("\nDetection, %d logs per row" % runs)
    print("| n | agent | stated probabilities | lean flagged | confidence flagged |\n|---|---|---|---|---|")
    for i, (n, lo, hi, kind) in enumerate(POWER_ROWS):
        truth = (lambda p: 0.5 * p) if kind == "half" else (lambda p: 0.5 + 0.3 * (p - 0.5))
        a, b = rates(n, lo, hi, truth, runs, 101 + i)
        who = "comes true at half the stated chance" if kind == "half" else "too extreme (90% is really 62%)"
        print("| %d | %s | %s | %.0f%% | %.0f%% |" % (n, who, label(lo, hi), 100 * a, 100 * b))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20000)
