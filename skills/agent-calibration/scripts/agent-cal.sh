#!/bin/sh
# Runs agent-cal from this plugin's copy, with no install. Needs python3 >= 3.9.
src="$0"
while [ -L "$src" ]; do  # follow symlinks to the real launcher
  link="$(readlink "$src")"
  case "$link" in /*) src="$link" ;; *) src="$(dirname "$src")/$link" ;; esac
done
here="$(cd "$(dirname "$src")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "agent-cal: python3 (3.9 or newer) is required" >&2
  exit 1
fi
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
  echo "agent-cal: python3 is $(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])'); 3.9 or newer is required" >&2
  exit 1
fi
PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m agent_calibration "$@"
