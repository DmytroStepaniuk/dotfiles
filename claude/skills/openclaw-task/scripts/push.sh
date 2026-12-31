#!/usr/bin/env bash
# Copy a host directory into the coordinator workspace as a read-write snapshot.
# Usage: push.sh <host-dir> <workspace-name> [subdir=input]
# Result: /home/node/.openclaw/workspace/coordinator/<workspace-name>/<subdir>/...
# Refuses to overwrite an existing target. macOS metadata (._* files, xattrs) is not copied.
set -euo pipefail
. "$(dirname "$0")/_lib.sh"

src=${1:?usage: push.sh <host-dir> <workspace-name> [subdir]}
name=${2:?workspace name}
sub=${3:-input}
oc_safe_name "$name"; oc_safe_name "$sub"
[ -d "$src" ] || { echo "not a directory: $src" >&2; exit 1; }
OC_DIR=$(oc_stack_dir) || { echo "no stack found" >&2; exit 2; }

target="/home/node/.openclaw/workspace/coordinator/$name/$sub"
if dc exec -T openclaw-gateway test -e "$target"; then
  echo "target exists, refusing to overwrite: $target" >&2; exit 1
fi
dc exec -T openclaw-gateway mkdir -p "$target"
COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata --exclude='._*' --exclude='.DS_Store' -C "$src" -cf - . \
  | dc exec -T openclaw-gateway tar -C "$target" -xf -
echo "pushed=$target files=$(dc exec -T openclaw-gateway find "$target" -type f | wc -l | tr -d ' ')"
