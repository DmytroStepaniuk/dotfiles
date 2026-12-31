#!/usr/bin/env bash
# Check that the OpenClaw stack exists and is usable for delegated tasks.
# Output: key=value facts, then "OK" lines and "MISSING <what>" lines.
# Exit 0 = ready, 2 = something expected is missing (hand over to openclaw-setup).
# Never prints secrets.
set -uo pipefail
. "$(dirname "$0")/_lib.sh"

missing=0
ok()   { echo "OK      $*"; }
miss() { echo "MISSING $*"; missing=1; }

if ! docker info >/dev/null 2>&1; then
  miss "docker daemon is not running"
  exit 2
fi

OC_DIR=$(oc_stack_dir) || { miss "no compose project with an openclaw-gateway service"; exit 2; }
echo "stack_dir=$OC_DIR"

cid=$(dc ps -q openclaw-gateway 2>/dev/null)
if [ -z "$cid" ]; then
  miss "openclaw-gateway container is not running (docker compose up -d)"
  exit 2
fi
status=$(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$cid" 2>/dev/null)
if [ "$status" = "running healthy" ]; then ok "gateway container: $status"; else miss "gateway container: $status"; fi

port=$(grep -E '^OPENCLAW_GATEWAY_PORT=' "$OC_DIR/.env" 2>/dev/null | cut -d= -f2)
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://127.0.0.1:${port:-18789}/" 2>/dev/null)
if [ "$code" = "200" ]; then ok "control UI http 200"; else miss "control UI answered '$code'"; fi

if oc config validate >/dev/null 2>&1; then ok "config valid"; else miss "config validate failed"; fi

ids=$(oc agents list --json 2>/dev/null | python3 -I -c 'import json,sys
try:
    print(" ".join(a["id"] for a in json.load(sys.stdin)))
except Exception:
    pass')
for want in coordinator researcher writer reviewer; do
  case " $ids " in *" $want "*) ok "agent $want" ;; *) miss "agent $want" ;; esac
done

# Provider login: only check presence, never print the profile line (it holds a key fragment).
# Capture first: `grep -q` on a pipe + pipefail would report a false failure (SIGPIPE).
models_out=$(oc models status 2>/dev/null)
if printf '%s\n' "$models_out" | grep -q '^- xai effective=profiles'; then
  ok "xai auth profile present"
else
  miss "xai auth profile (models auth login --provider xai)"
fi

df_free=$(df -g "$HOME" 2>/dev/null | awk 'NR==2{print $4}')
echo "host_free_gb=${df_free:-?}"

if [ "$missing" -eq 0 ]; then echo "READY"; exit 0; fi
echo "NOT_READY"
exit 2
