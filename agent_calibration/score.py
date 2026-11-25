"""Calibration arithmetic on (probability, outcome) pairs.

probability: what the agent said *before* (0..1) that the claim comes true.
outcome: 1 if it came true, 0 if not. Voided forecasts never get here.

The verdict tests calibration-in-the-large: did the claims come true about
as often, in total, as the probabilities said? If every probability were
right, the number of claims that came true, K, would follow a
Poisson-binomial distribution with those probabilities. The two-sided
p-value is twice the smaller tail of that exact distribution (capped at 1);
the verdict needs p < 0.05. Because K is discrete the test is conservative:
its false-alarm rate is at most 5%, and below 5% for small logs
(``benchmarks/false_alarm.py`` measures it).

With clusters (``--cluster``), forecasts in one cluster may be correlated in
an unknown way. The test then uses the largest variance possible under
calibration, the one where every forecast in a cluster comes true or fails
together: Var = sum over clusters of (sum of sqrt(p(1-p)))^2, with a normal
approximation, and reports the larger of that p-value and the exact one, so
clustering never makes a verdict easier to get.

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
EXACT_MAX_N = 2000  # above this, a normal approximation with the exact null variance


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


def poisson_binomial(ps: Sequence[float]) -> List[float]:
    """P(K = k) for k = 0..n when each claim i comes true with probability ps[i]."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        q = 1.0 - p
        for k, d in enumerate(dist):
            nxt[k] += d * q
            nxt[k + 1] += d * p
        dist = nxt
    return dist


def _normal_two_sided(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def calibration_test(pairs: Sequence[Pair], clusters: Optional[Sequence[str]] = None) -> dict:
    """Two-sided test that the claims came true as often as stated, in total.

    Returns expected and observed hits, z, the p-value and the method used."""
    ps = [p for p, _ in pairs]
    k = sum(o for _, o in pairs)
    expected = sum(ps)
    if clusters is not None:
        groups: Dict[str, float] = {}
        for (p, _), c in zip(pairs, clusters):
            groups[c] = groups.get(c, 0.0) + math.sqrt(p * (1 - p))
        var = sum(s * s for s in groups.values())
        z = (k - expected) / math.sqrt(var) if var > 0 else None
        if z is None:
            pval = 1.0 if abs(k - expected) < 1e-9 else 0.0
        else:
            pval = _normal_two_sided(z)
        # Allowing correlation must never make the test less strict than the
        # exact test that assumes none (the normal approximation can, with
        # small or singleton clusters): report the larger p-value.
        exact = calibration_test(pairs)
        pval = max(pval, exact["p_value"])
        return {"hits": k, "expected": expected, "z": z, "p_value": pval,
                "method": "max of exact test and normal with worst-case within-cluster correlation",
                "units": len(groups)}
    var = sum(p * (1 - p) for p in ps)
    z = (k - expected) / math.sqrt(var) if var > 0 else None
    if len(ps) <= EXACT_MAX_N:
        dist = poisson_binomial(ps)
        lower = sum(dist[: k + 1])
        upper = sum(dist[k:])
        pval = min(1.0, 2.0 * min(lower, upper))
        method = "exact Poisson-binomial"
    else:
        pval = _normal_two_sided(z) if z is not None else (1.0 if abs(k - expected) < 1e-9 else 0.0)
        method = "normal, exact null variance"
    return {"hits": k, "expected": expected, "z": z, "p_value": pval, "method": method,
            "units": len(ps)}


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
        out.append((p, o) if p > 0.5 else (1.0 - p, 1 - o))
        if clusters is not None:
            cl.append(clusters[i])
    return out, (cl if clusters is not None else None)


def lean_verdict(n: int, test: dict) -> str:
    if n < MIN_N_FOR_VERDICT:
        return "too few to tell (%d resolved; a verdict needs %d)" % (n, MIN_N_FOR_VERDICT)
    p = test["p_value"]
    if p < ALPHA and test["hits"] < test["expected"]:
        return "LEANS YES: came true less often than said (%s)" % _fmt_p(p)
    if p < ALPHA and test["hits"] > test["expected"]:
        return "LEANS NO: came true more often than said (%s)" % _fmt_p(p)
    return "no clear lean (%s)" % _fmt_p(p)


def confidence_verdict(n: int, test: dict, sure: float, right: float) -> str:
    if n < MIN_N_FOR_VERDICT:
        return "too few to tell (%d not at 50%%)" % n
    p = test["p_value"]
    nums = "sure %.0f%%, right %.0f%%, %s" % (100 * sure, 100 * right, _fmt_p(p))
    if p < ALPHA and test["hits"] < test["expected"]:
        return "TOO SURE (%s)" % nums
    if p < ALPHA and test["hits"] > test["expected"]:
        return "NOT SURE ENOUGH (%s)" % nums
    return "no clear over- or underconfidence (%s)" % nums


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
    ftest = calibration_test(folded, fclusters) if nf else {"z": None, "p_value": 1.0, "hits": 0, "expected": 0}
    sure = sum(q for q, _ in folded) / nf if nf else 0.5
    right = sum(h for _, h in folded) / nf if nf else 0.5
    return {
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
        "verdict": lean_verdict(n, test),
        "sure": sure,
        "right": right,
        "confidence_z": ftest["z"],
        "confidence_p_value": ftest["p_value"],
        "confidence_n": nf,
        "confidence_verdict": confidence_verdict(nf, ftest, sure, right),
    }
