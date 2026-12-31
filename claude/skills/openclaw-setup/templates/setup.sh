#!/usr/bin/env bash
# Create .env (with a random gateway token) once, then start the stack.
# The token is never printed: it goes to .env (mode 600) and, on macOS, the clipboard.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  cp .env.example .env
  printf '\nOPENCLAW_GATEWAY_TOKEN=%s\n' "$(openssl rand -hex 32)" >> .env
  chmod 600 .env
  echo "created .env"
fi

docker compose up -d
echo
echo "Control UI: http://127.0.0.1:${OPENCLAW_GATEWAY_PORT:-18789}/"
if command -v pbcopy >/dev/null 2>&1; then
  grep '^OPENCLAW_GATEWAY_TOKEN=' .env | cut -d= -f2 | tr -d '\n' | pbcopy
  echo "Gateway token copied to the clipboard."
else
  echo "Gateway token: see OPENCLAW_GATEWAY_TOKEN in .env"
fi
echo "Logs:       docker compose logs -f"
