#!/bin/sh
# Runs agent-cal from this plugin's copy, with no install. Needs python3 >= 3.9.
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "agent-cal: python3 (3.9 or newer) is required" >&2
  exit 1
fi
PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m agent_calibration "$@"
