#!/bin/sh
# Runs every check this repo has. The last line is PASS or FAIL.
cd "$(dirname "$0")" || exit 1
ok=1
python3 -m unittest discover -s tests || ok=0
PYTHONPATH=. python3 -m agent_calibration --log examples/demo-log.jsonl verify || ok=0
python3 tools/docs.py --check || ok=0
sh skills/agent-calibration/scripts/agent-cal.sh --version >/dev/null || ok=0
if command -v claude >/dev/null 2>&1; then
  claude plugin validate . >/dev/null || ok=0
fi
if [ "$ok" = 1 ]; then echo PASS; else echo FAIL; exit 1; fi
