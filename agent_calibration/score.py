"""Calibration arithmetic on (probability, outcome) pairs.

probability: what the agent said *before* (0..1) that the claim comes true.
outcome: 1 if it came true, 0 if not. Voided forecasts never get here.

The verdict tests calibration-in-the-large: did the claims come true about
as often, in total, as the probabilities said? If every probability were
right, the number of claims that came true, K, would follow a
Poisson-binomial distribution with those probabilities. The two-sided
p-value is twice the smaller tail of that exact distribution (capped at 1);
the verdict needs p < 0.05. Because K is discrete the test is conservative:
for a set of stated probabilities fixed without regard to earlier outcomes,
and independent outcomes, its false-alarm rate is at most 5% at any n
(``benchmarks/false_alarm.py`` measures it). If the agent chooses what to
forecast next in the light of its record, that bound no longer holds (the
``adaptive`` rows of the benchmark). Negligible tail mass (under
1e-17 per step) is trimmed for speed.

With clusters (``--cluster``), forecasts in one cluster may be correlated in
an unknown way. The test then also computes the exact distribution when every
cluster is decided by a single draw (forecast i in the cluster comes true when
U < p_i), and reports the larger of the two p-values, so --cluster can remove
a flag and never adds one. It is EXPERIMENTAL and outside the verdict
guarantee: the 5% bound holds for independent forecasts and for fully linked
clusters; for any other dependence it is measured at a few points
(benchmarks/false_alarm.py), not proven.

Two verdicts use this test:

* **Lean** (on the "yes" side as written): did the claims come true as often
  as the probabilities said? This one depends on how the claim is worded:
  "tests pass: 90%" and "tests fail: 10%" lean opposite ways.
* **Confidence**, which does not depend on wording: each forecast is folded
  to the side the agent favoured (40% that X happens is 60% that it does not),
  and the test asks whether the favoured side happened as often as stated.
  Too seldom: TOO SURE (overconfident in the usual sense, too extreme). Too
  often: NOT SURE ENOUGH. A forecast of exactly 50% favours no side and is
  left out of this test (it is still in every other column).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

Pair = Tuple[float, int]
MIN_N_FOR_VERDICT = 10
ALPHA = 0.05
# What a row says when a test did not fire. It is never "calibrated": the tests
# have low power (benchmarks/results.json), so no flag is not a finding.
NO_FLAG = "no flag at this sample size"


def brier(pairs: Sequence[Pair]) -> Optional[float]:
    if not pairs:
        return None
    return sum((p - o) ** 2 for p, o in pairs) / len(pairs)


def wilson(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """95% Wilson interval for k successes in n trials."""
    if n == 0:
        return (0.0, 1.0)
    phat = k / n
    denom = 1 + z * z / n
    centre = (phat + z * z / (2 * n)) / denom
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


_TRIM = 1e-17  # probability mass below this at either end is dropped (total error < n x 1e-17)


def _convolve(a: Tuple[int, List[float]], b: Tuple[int, List[float]]) -> Tuple[int, List[float]]:
    """Distribution of the sum of two independent counts, each given as
    (offset, probabilities), with negligible tails trimmed."""
    oa, da = a
    ob, db = b
    out = [0.0] * (len(da) + len(db) - 1)
    for i, x in enumerate(da):
        if x == 0.0:
            continue
        for j, y in enumerate(db):
            out[i + j] += x * y
    lo, hi = 0, len(out)
    while lo < hi - 1 and out[lo] < _TRIM:
        lo += 1
    while hi - 1 > lo and out[hi - 1] < _TRIM:
        hi -= 1
    return oa + ob + lo, out[lo:hi]


def _unit_distribution(ps: Sequence[float]) -> Tuple[int, List[float]]:
    """Number of hits in one unit whose forecasts are all decided together
    (one uniform draw U, forecast i comes true when U < p_i). One forecast is
    a plain Bernoulli."""
    q = sorted(ps, reverse=True) + [0.0]
    dist = [1.0 - q[0]] + [q[k] - q[k + 1] for k in range(len(ps))]
    return 0, [max(0.0, d) for d in dist]


def count_distribution(units: Sequence[Sequence[float]]) -> Tuple[int, List[float]]:
    """Exact distribution of the total hits over independent units."""
    acc: Tuple[int, List[float]] = (0, [1.0])
    for u in units:
        acc = _convolve(acc, _unit_distribution(u))
    return acc


def poisson_binomial(ps: Sequence[float]) -> List[float]:
    """P(K = k) for k = 0..n when each claim i comes true with probability ps[i]
    (untrimmed; used to check the trimmed version)."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for k, d in enumerate(dist):
            nxt[k] += d * (1.0 - p)
            nxt[k + 1] += d * p
        dist = nxt
    return dist


def _two_sided(dist: Tuple[int, List[float]], k: int) -> float:
    off, d = dist
    i = k - off
    lower = sum(d[: i + 1]) if i >= 0 else 0.0
    upper = sum(d[max(i, 0):]) if i < len(d) else 0.0
    return min(1.0, 2.0 * min(lower, upper))


def calibration_test(pairs: Sequence[Pair], clusters: Optional[Sequence[str]] = None) -> dict:
    """Two-sided test that the claims came true as often as stated, in total.

    Without clusters: exact Poisson-binomial, at any n. With clusters: the
    larger of that p-value and the exact p-value when every cluster is decided
    by one draw (all its forecasts together). Returns expected and observed
    hits, z (for reference), the p-value and the method used."""
    ps = [p for p, _ in pairs]
    k = sum(o for _, o in pairs)
    expected = sum(ps)
    var = sum(p * (1 - p) for p in ps)
    z = (k - expected) / math.sqrt(var) if var > 0 else None
    pval = _two_sided(count_distribution([[p] for p in ps]), k)
    method, units = "exact Poisson-binomial", len(ps)
    if clusters is not None:
        groups: Dict[str, List[float]] = {}
        for p, c in zip(ps, clusters):
            groups.setdefault(c, []).append(p)
        linked = _two_sided(count_distribution(list(groups.values())), k)
        pval = max(pval, linked)
        method = "exact, larger of independent and fully linked clusters"
        units = len(groups)
    return {"hits": k, "expected": expected, "z": z, "p_value": pval, "method": method, "units": units}


def reliability_table(pairs: Sequence[Pair], bins: int = 5) -> List[dict]:
    """Bins are half-open [lo, hi), except the last, which includes 100%."""
    rows = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        inside = [(p, o) for p, o in pairs if (lo <= p < hi) or (b == bins - 1 and p == 1.0)]
        if not inside:
            continue
        k = sum(o for _, o in inside)
        n = len(inside)
        ci = wilson(k, n)
        rows.append({"lo": lo, "hi": hi, "n": n, "mean_p": sum(p for p, _ in inside) / n,
                     "hits": k, "hit_rate": k / n, "ci_lo": ci[0], "ci_hi": ci[1]})
    return rows


def _fmt_p(p: float) -> str:
    if p < 0.001:
        return "p < 0.001"
    return "p %.3f" % p


def fold(pairs: Sequence[Pair], clusters: Optional[Sequence[str]] = None):
    """Each forecast as (confidence in the favoured side, 1 if that side
    happened). Forecasts of exactly 50% favour no side and are dropped.
    Returns (folded pairs, their cluster labels or None)."""
    out, cl = [], []
    for i, (p, o) in enumerate(pairs):
        if p == 0.5:
            continue
        out.append((p, o) if p > 0.5 else (round(1.0 - p, 9), 1 - o))
        if clusters is not None:
            cl.append(clusters[i])
    return out, (cl if clusters is not None else None)


def _too_few(n: int, units: int, clustered: bool) -> Optional[str]:
    if n < MIN_N_FOR_VERDICT:
        return "too few to tell (%d resolved; a verdict needs %d)" % (n, MIN_N_FOR_VERDICT)
    if clustered and units < MIN_N_FOR_VERDICT:
        return "too few to tell (%d clusters; a verdict with --cluster needs %d)" % (units, MIN_N_FOR_VERDICT)
    return None


def lean_verdict(n: int, test: dict, clustered: bool = False, too_sure: bool = False) -> str:
    few = _too_few(n, test["units"], clustered)
    if few:
        return few
    p = test["p_value"]
    caveat = "; the row is also TOO SURE, which can trip this test without any lean" if too_sure else ""
    if p < ALPHA and test["hits"] < test["expected"]:
        return "LEANS YES: came true less often than said (%s%s)" % (_fmt_p(p), caveat)
    if p < ALPHA and test["hits"] > test["expected"]:
        return "LEANS NO: came true more often than said (%s%s)" % (_fmt_p(p), caveat)
    return "%s (%s)" % (NO_FLAG, _fmt_p(p))


def confidence_verdict(n: int, test: dict, sure: float, right: float, clustered: bool = False) -> str:
    if n < MIN_N_FOR_VERDICT:
        return "too few to tell (%d not at 50%%)" % n
    if clustered and test.get("units", 0) < MIN_N_FOR_VERDICT:
        return "too few to tell (%d clusters)" % test.get("units", 0)
    p = test["p_value"]
    nums = "sure %.0f%%, right %.0f%%, %s" % (100 * sure, 100 * right, _fmt_p(p))
    if p < ALPHA and test["hits"] < test["expected"]:
        return "TOO SURE (%s)" % nums
    if p < ALPHA and test["hits"] > test["expected"]:
        return "NOT SURE ENOUGH (%s)" % nums
    return "%s (%s)" % (NO_FLAG, nums)


def summarize(pairs: Sequence[Pair], clusters: Optional[Sequence[str]] = None) -> dict:
    n = len(pairs)
    if n == 0:
        return {"n": 0}
    hits = sum(o for _, o in pairs)
    rate = hits / n
    mean_p = sum(p for p, _ in pairs) / n
    bs = brier(pairs)
    bs_base = rate * (1 - rate)  # Brier of always saying this group's final hit rate
    ci = wilson(hits, n)
    test = calibration_test(pairs, clusters)
    folded, fclusters = fold(pairs, clusters)
    nf = len(folded)
    ftest = (calibration_test(folded, fclusters) if nf else
             {"z": None, "p_value": 1.0, "hits": 0, "expected": 0, "units": 0, "method": "none"})
    sure = sum(q for q, _ in folded) / nf if nf else 0.5
    right = sum(h for _, h in folded) / nf if nf else 0.5
    out = {
        "n": n,
        "hits": hits,
        "mean_p": mean_p,
        "hit_rate": rate,
        "hit_rate_ci": [ci[0], ci[1]],
        "brier": bs,
        "brier_base_rate": bs_base,
        "brier_coin": 0.25,
        "beats_base_rate": (bs < bs_base) if bs_base > 0 else None,
        "observed_over_said": (rate / mean_p) if mean_p > 0 else None,
        "bias": mean_p - rate,  # mean of (probability - outcome), always per forecast
        "expected_hits": test["expected"],
        "z": test["z"],
        "p_value": test["p_value"],
        "test": test["method"],
        "test_units": test["units"],
        "verdict": None,  # set below
        "sure": sure,
        "right": right,
        "confidence_z": ftest["z"],
        "confidence_p_value": ftest["p_value"],
        "confidence_n": nf,
        "confidence_test": ftest["method"],
        "confidence_verdict": confidence_verdict(nf, ftest, sure, right, clusters is not None),
    }
    out["verdict"] = lean_verdict(n, test, clusters is not None, out["confidence_verdict"].startswith("TOO SURE"))
    return out
