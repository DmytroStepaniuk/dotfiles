#!/usr/bin/env bash
# Start an agent turn in the background inside the gateway container.
# Usage: dispatch.sh <task-file> [agent-id=coordinator]
# Prints: run_id=<id> (use it with wait.sh). Returns immediately.
#
# The CLI of a long delegated run often dies after ~8 min with
# "accepted continuation children could not transfer terminal delivery" while
# the gateway keeps working. So completion is judged by wait.sh from files and
# session activity, not by this command's exit code.
set -euo pipefail
. "$(dirname "$0")/_lib.sh"

task_file=${1:?usage: dispatch.sh <task-file> [agent-id]}
agent=${2:-coordinator}
[ -s "$task_file" ] || { echo "task file missing or empty: $task_file" >&2; exit 1; }
oc_safe_name "$agent"
OC_DIR=$(oc_stack_dir) || { echo "no stack found" >&2; exit 2; }

run_id="run-$(date +%Y%m%d-%H%M%S)-$$"
# Pipe through stdin so the file is owned by the node user (docker cp makes it root-owned).
dc exec -T openclaw-gateway sh -c "cat > /tmp/$run_id.task" < "$task_file"
dc exec -T -d openclaw-gateway sh -c \
  "node dist/index.js agent --agent '$agent' --message-file /tmp/$run_id.task --json > /tmp/$run_id.out 2>&1; echo \"exit=\$?\" >> /tmp/$run_id.out"

echo "stack_dir=$OC_DIR"
echo "run_id=$run_id"
