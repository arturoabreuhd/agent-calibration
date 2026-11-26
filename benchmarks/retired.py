"""The tests earlier versions used, kept only to measure what they did.

Nothing in ``agent_calibration`` imports this file. ``false_alarm.py`` runs
these on calibrated logs next to the current test, so ATTACKS.md can state the
size of each retired defect from this repository instead of quoting a review.

Each function returns True when the retired test would have flagged the log.
"""
import math

from agent_calibration.score import ALPHA, calibration_test

# Two-sided 5% critical values of Student t for the degrees of freedom used here.
T_CRIT = {9: 2.262, 29: 2.045}


def student_t(pairs, clusters=None):
    """0.1.0: one-sample t on the gaps (probability - outcome), with the
    variance estimated from the sample. Identical gaps gave "no spread"."""
    n = len(pairs)
    gaps = [p - o for p, o in pairs]
    mean = sum(gaps) / n
    var = sum((g - mean) ** 2 for g in gaps) / (n - 1)
    se = math.sqrt(var / n)
    if se == 0:
        return False
    return abs(mean / se) >= T_CRIT[n - 1]


def normal_large_n(pairs, clusters=None):
    """0.2.0 above 2,000 forecasts: a normal approximation with the null
    variance and no continuity correction."""
    k = sum(o for _, o in pairs)
    mean = sum(p for p, _ in pairs)
    var = sum(p * (1 - p) for p, _ in pairs)
    z = (k - mean) / math.sqrt(var)
    return math.erfc(abs(z) / math.sqrt(2)) < ALPHA


def cluster_normal(pairs, clusters):
    """0.2.0 with --cluster: the larger of the exact independent p-value and a
    normal p-value with the worst-case variance (each cluster fully linked),
    with a verdict from any number of clusters."""
    groups = {}
    for (p, _), c in zip(pairs, clusters):
        groups.setdefault(c, []).append(p)
    var = sum(sum(math.sqrt(p * (1 - p)) for p in ps) ** 2 for ps in groups.values())
    k = sum(o for _, o in pairs)
    mean = sum(p for p, _ in pairs)
    z = (k - mean) / math.sqrt(var)
    normal_p = math.erfc(abs(z) / math.sqrt(2))
    return max(calibration_test(pairs)["p_value"], normal_p) < ALPHA
