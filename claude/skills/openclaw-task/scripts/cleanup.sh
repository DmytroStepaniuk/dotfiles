#!/usr/bin/env bash
# Report what makes the OpenClaw stack grow, and optionally remove leftovers of
# finished tasks. Report-only unless --apply is given.
#
# Usage: cleanup.sh [--apply] [--task-dir NAME]... [--tmp-hours N] [--log-days N]
#
#   --task-dir NAME  delete workspace/coordinator/NAME (a finished task's output;
#                    harvest it to the host first). Repeatable.
#   --tmp-hours N    container /tmp entries older than N hours (default 12; 0 = all)
#   --log-days N     log files older than N days (default 7)
#
# Never touched: volumes, Ollama models, sessions, agent identity files, Docker
# images/volumes outside this stack. Those are reported only.
set -uo pipefail
. "$(dirname "$0")/_lib.sh"

apply=0; tmp_hours=12; log_days=7; task_dirs=()
while [ $# -gt 0 ]; do
  case "$1" in
    --apply) apply=1 ;;
    --task-dir) shift; oc_safe_name "${1:-}" || exit 1; task_dirs+=("$1") ;;
    --tmp-hours) shift; tmp_hours=${1:?}; case "$tmp_hours" in *[!0-9]*) echo "bad --tmp-hours" >&2; exit 1 ;; esac ;;
    --log-days) shift; log_days=${1:?}; case "$log_days" in *[!0-9]*) echo "bad --log-days" >&2; exit 1 ;; esac ;;
    *) echo "unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done
OC_DIR=$(oc_stack_dir) || { echo "no stack found" >&2; exit 2; }
gw() { dc exec -T openclaw-gateway sh -c "$1"; }
gw_root() { dc exec -T -u root openclaw-gateway sh -c "$1"; }

# Names that must never be removed through --task-dir (agent identity/memory files).
protected=" AGENTS.md IDENTITY.md SOUL.md USER.md DREAMS.md memory skills .git "

echo "== sizes inside the gateway container =="
gw 'du -sh /home/node/.openclaw/agents /home/node/.openclaw/state /home/node/.openclaw/logs /home/node/.openclaw/workspace /home/node/.cache /home/node/.local /tmp 2>/dev/null'

echo; echo "== workspace/coordinator top-level =="
gw 'du -sh /home/node/.openclaw/workspace/coordinator/* 2>/dev/null | sort -h'

echo; echo "== sessions =="
oc sessions --all-agents --json 2>/dev/null | python3 -I -c 'import json,sys,collections
try:
    d=json.load(sys.stdin)
    c=collections.Counter(s["key"].split(":")[1] for s in d.get("sessions",[]))
    print("total", d.get("totalCount"), dict(c))
except Exception as e:
    print("unreadable:", e)'
echo "(sessions are never deleted here; use: openclaw sessions delete --dry-run <keys>)"

if dc ps -q ollama 2>/dev/null | grep -q .; then
  echo; echo "== ollama models (never deleted here) =="
  dc exec -T ollama ollama list 2>/dev/null
fi

echo; echo "== docker overall (never pruned here) =="
docker system df 2>/dev/null

# Candidates ---------------------------------------------------------------
tmp_find="find /tmp -mindepth 1 -maxdepth 1 -mmin +$((tmp_hours * 60)) ! -name 'openclaw*' ! -name 'oc-*' ! -name 'node-compile-cache' ! -name '.*'"
log_find="find /home/node/.openclaw/logs -type f -mtime +$log_days"

echo; echo "== candidates: container /tmp older than $tmp_hours hour(s) =="
gw "$tmp_find -exec du -sh {} + 2>/dev/null | sort -h"
echo; echo "== candidates: log files older than $log_days day(s) =="
gw "$log_find -exec du -sh {} + 2>/dev/null | sort -h"

echo; echo "== candidates: task dirs =="
for t in ${task_dirs[@]+"${task_dirs[@]}"}; do
  case "$protected" in *" $t "*) echo "REFUSED (protected): $t"; continue ;; esac
  gw "du -sh '/home/node/.openclaw/workspace/coordinator/$t' 2>/dev/null || echo 'not found: $t'"
done

if [ "$apply" -ne 1 ]; then
  echo; echo "REPORT ONLY. Re-run with --apply to delete the candidates above."
  exit 0
fi

# Refuse while any session was active in the last 2 minutes: a running task may
# still be using its workspace and /tmp files.
busy=$(oc sessions --all-agents --active 2 --json 2>/dev/null | python3 -I -c 'import json,sys
try:
    print(json.load(sys.stdin).get("count", 0))
except Exception:
    print(-1)')
if [ "$busy" != "0" ]; then
  echo; echo "REFUSED: sessions active in the last 2 min (count=$busy). Wait for the run to finish."
  exit 3
fi

echo; echo "== applying =="
for t in ${task_dirs[@]+"${task_dirs[@]}"}; do
  case "$protected" in *" $t "*) continue ;; esac
  gw "rm -rf -- '/home/node/.openclaw/workspace/coordinator/$t' && echo removed task dir $t"
done
gw_root "$tmp_find -exec rm -rf -- {} + ; echo tmp cleaned"
gw "$log_find -delete; echo logs cleaned"
echo; gw 'du -sh /home/node/.openclaw/workspace /home/node/.openclaw/logs /tmp 2>/dev/null'
