"""Build the synthetic demo log in this folder. Every forecast is made up.

Four made-up agents, each on a different made-up model:
  * "explorer" (model-A): states 25-60%; its claims really come true at
    0.45 x the stated chance (built to lean toward "yes").
  * "reviewer" (model-B): states 5-30%; true chance equals the stated one.
  * "planner"  (model-C): states 50-90%; true chance equals the stated one.
  * "oracle"   (model-D): states 80-95% or 5-20%; the true chance is only
    0.5 + 0.3 x (stated - 0.5), so 90% is really 62% (built to be too sure).
Forecasts carry batch labels of three, but every outcome is drawn on its own:
the batches show how --cluster works and what it costs, not a real
dependence. The outcomes are drawn with a fixed seed, so the numbers
and ids, and so every byte of the log, reproduce on any machine with the same
Python random module.

Run:  python3 examples/make_example.py   (rewrites examples/demo-log.jsonl)
"""
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from agent_calibration import Log  # noqa: E402

CLAIMS = [
    "the full test suite passes on the first run after the change",
    "the bug reproduces from the steps in the issue",
    "the refactor needs no changes outside the module",
    "the new query is at least 2x faster on the benchmark",
    "the dependency upgrade builds without code changes",
    "the flaky test fails again in 20 reruns",
    "the migration runs on the staging copy without errors",
    "the proposed fix also closes the second linked issue",
]

AGENTS = [  # agent, model, how the stated probability is drawn, true chance given it
    ("explorer", "model-A", lambda r: r.uniform(0.25, 0.60), lambda p: 0.45 * p),
    ("reviewer", "model-B", lambda r: r.uniform(0.05, 0.30), lambda p: p),
    ("planner", "model-C", lambda r: r.uniform(0.50, 0.90), lambda p: p),
    ("oracle", "model-D", lambda r: r.choice([r.uniform(0.80, 0.95), r.uniform(0.05, 0.20)]),
     lambda p: 0.5 + 0.3 * (p - 0.5)),
]


def main(path=HERE / "demo-log.jsonl", batches_per_agent=15, seed=7):
    rng = random.Random(seed)
    path = Path(path)
    if path.exists():
        path.unlink()
    t = [datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)]

    def clock():
        t[0] += timedelta(minutes=7)
        return t[0]

    ids = random.Random(seed + 1000)
    log = Log(path, clock=clock, new_id=lambda: "%012x" % ids.getrandbits(48))
    pending = []
    for b in range(batches_per_agent):
        for agent, model, stated, truth in AGENTS:
            batch = "%s-%02d" % (agent, b + 1)
            for _ in range(3):
                p = round(stated(rng), 2)
                f = log.add(p, rng.choice(CLAIMS), agent=agent, model=model, batch=batch, allow_repeat=True)
                pending.append((f["id"], rng.random() < truth(p)))
        for fid, came_true in pending:
            log.resolve(fid, "yes" if came_true else "no", note="synthetic outcome")
        pending = []
    return path


if __name__ == "__main__":
    print("wrote", main())
