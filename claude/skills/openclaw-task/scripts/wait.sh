#!/usr/bin/env bash
# Wait for a delegated run to finish.
# Usage: wait.sh <run-id> <expected-file-relative-to-coordinator-workspace> [timeout-min=30] [agent-id=coordinator]
#
# Done = expected file exists AND no session in any agent was updated in the last
# 2 minutes (the pipeline may still be reviewing after the file first appears).
# Also stops early with "FAILED" when the CLI exited non-zero AND nothing has
# been active for 10 minutes AND the expected file is still missing.
# Output ends with one of: DONE, TIMEOUT, FAILED.
set -uo pipefail
. "$(dirname "$0")/_lib.sh"

run_id=${1:?usage: wait.sh <run-id> <expected-file> [timeout-min] [agent-id]}
expected=${2:?expected file}
timeout_min=${3:-30}
agent=${4:-coordinator}
oc_safe_name "$run_id" || exit 1
oc_safe_name "$agent" || exit 1
case "$expected" in /*|*..*|*"'"*|*'"'*|*' '*) echo "unsafe expected path" >&2; exit 1 ;; esac
OC_DIR=$(oc_stack_dir) || { echo "no stack found" >&2; exit 2; }

ws="/home/node/.openclaw/workspace/$agent"
deadline=$(( $(date +%s) + timeout_min * 60 ))
idle_since=""
have_file=0
active=-1
cli_exit=""

while [ "$(date +%s)" -lt "$deadline" ]; do
  have_file=0
  dc exec -T openclaw-gateway test -s "$ws/$expected" 2>/dev/null && have_file=1

  active=$(oc sessions --all-agents --active 2 --json 2>/dev/null | python3 -I -c 'import json,sys
try:
    print(json.load(sys.stdin).get("count", 0))
except Exception:
    print(-1)')
  cli_exit=$(dc exec -T openclaw-gateway sh -c "grep -h '^exit=' /tmp/$run_id.out 2>/dev/null | tail -1" 2>/dev/null | tr -d '\r')

  if [ "$have_file" = 1 ] && [ "$active" = "0" ]; then
    echo "DONE cli=${cli_exit:-running} file=$expected"
    exit 0
  fi

  if [ "$active" = "0" ] && [ "$have_file" = 0 ] && [ -n "$cli_exit" ] && [ "$cli_exit" != "exit=0" ]; then
    [ -z "$idle_since" ] && idle_since=$(date +%s)
    if [ $(( $(date +%s) - idle_since )) -ge 600 ]; then
      echo "FAILED cli=$cli_exit file missing, idle 10 min"
      dc exec -T openclaw-gateway sh -c "tail -c 1500 /tmp/$run_id.out" 2>/dev/null
      exit 3
    fi
  else
    idle_since=""
  fi
  sleep 20
done

echo "TIMEOUT after ${timeout_min} min (file=$have_file active_sessions=$active cli=${cli_exit:-running})"
exit 4
