#!/usr/bin/env bash
# SessionStart hook: report git submodule state so Claude knows which ones are
# not initialized (empty directories). Read-only: never inits or checks out
# anything. Silent when the repo has no submodules.
#
# stdout of a SessionStart hook is added to the model's context.

root=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0
[ -f "$root/.gitmodules" ] || exit 0
cd "$root" || exit 0

status=$(git submodule status 2>/dev/null)
[ -n "$status" ] || exit 0

total=$(printf '%s\n' "$status" | wc -l | tr -d ' ')
uninit=$(printf '%s\n' "$status" | grep -c '^-')

echo "[submodules] $root: $total submodules, $uninit not initialized."

if [ "$uninit" -gt 0 ]; then
  echo "Not initialized (empty directory means 'not checked out', NOT 'no code there'):"
  printf '%s\n' "$status" | grep '^-' | awk '{print "  " $2}' | head -40
  [ "$uninit" -gt 40 ] && echo "  ... and $((uninit - 40)) more"
fi

if [ "$uninit" -lt "$total" ]; then
  echo "Initialized (current branch):"
  printf '%s\n' "$status" | grep -v '^-' | awk '{print $2}' | head -40 | while read -r p; do
    b=$(git -C "$p" symbolic-ref --short -q HEAD 2>/dev/null || echo "detached @ $(git -C "$p" rev-parse --short HEAD 2>/dev/null)")
    echo "  $p: $b"
  done
fi

cfg=$(git config -f .gitmodules --get-regexp '^submodule\..*\.branch$' 2>/dev/null)
if [ -n "$cfg" ]; then
  echo "Branches configured in .gitmodules:"
  printf '%s\n' "$cfg" | sed 's/^submodule\.//; s/\.branch / -> /; s/^/  /'
fi

cat <<'EOF'
Rules: init only the submodules this task needs, by explicit path
(git submodule update --init <path>); never run it without a path and never
init everything. After init, check the submodule is on the branch the task
needs: follow the project's CLAUDE.md / .claude/rules if they define submodule
branch rules; if none exist, leave the recorded SHA and tell the user.
EOF

exit 0
