import sys, shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
sys.path.insert(0, sys.argv[1])  # seal checkout (read only)
from seal.ledger import Book
out = Path(sys.argv[2])
if out.exists():
    shutil.rmtree(out)
t = [datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc)]
def clock():
    return t[0]
b = Book(out, clock=clock); b.init()
calls = [("the release candidate passes the full test suite on its first CI run", 0.35, "2026-01-20", "yes"),
         ("the data migration finishes in under one hour on the staging copy", 0.6, "2026-01-21", "no"),
         ("the new cache cuts median page load by at least 20%", 0.45, "2026-01-22", "no"),
         ("the flaky login test fails again within 20 reruns", 0.8, "2026-01-23", "yes")]
ids = []
for text, p, due, _ in calls:
    t[0] += timedelta(minutes=5)
    ids.append(b.seal(text, probability=p, due=due, author="demo-agent", tags=["sample"])["id"])
t[0] += timedelta(minutes=5)
b.seal("a call that stays unresolved", probability=0.5, due="2026-01-25", author="demo-agent")
t[0] += timedelta(minutes=5)
b.seal("a hidden call that was never revealed", probability=0.7, due="2026-01-24", author="demo-agent", hidden=True)
t[0] += timedelta(minutes=5)
b.seal("deploy only after two approvals", kind="rule", author="demo-agent")
t[0] = datetime(2026, 1, 26, 9, 0, tzinfo=timezone.utc)
for cid, (_, _, _, outcome) in zip(ids, calls):
    t[0] += timedelta(minutes=1)
    b.record_resolution(cid, outcome, "manual", note="made-up outcome for this sample")
problems = b.verify()
print("seal verify:", problems or "OK")
