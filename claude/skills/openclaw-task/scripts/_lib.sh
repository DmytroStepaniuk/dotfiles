#!/usr/bin/env bash
# Shared helpers for the openclaw-* skills. Source it; do not execute it.

# Print the directory of the running (or stopped) OpenClaw compose stack.
# OPENCLAW_STACK_DIR wins; otherwise ask Docker which project owns an
# `openclaw-gateway` service.
oc_stack_dir() {
  if [ -n "${OPENCLAW_STACK_DIR:-}" ]; then
    echo "$OPENCLAW_STACK_DIR"
    return 0
  fi
  local d
  d=$(docker ps -a --filter "label=com.docker.compose.service=openclaw-gateway" \
        --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null | head -n1)
  if [ -n "$d" ] && [ -f "$d/docker-compose.yml" ]; then
    echo "$d"
    return 0
  fi
  return 1
}

# docker compose inside the stack dir (so .env and COMPOSE_FILE apply).
dc() { ( cd "$OC_DIR" && docker compose "$@" ); }

# openclaw CLI inside the running gateway container.
oc() { dc exec -T openclaw-gateway node dist/index.js "$@"; }

# Reject anything that is not a plain name; used before names reach `sh -c`.
oc_safe_name() {
  case "$1" in
    ''|*[!A-Za-z0-9._-]*) echo "unsafe name: '$1'" >&2; return 1 ;;
  esac
}
