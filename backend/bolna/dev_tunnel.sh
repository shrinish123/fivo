#!/usr/bin/env bash
# Expose the local backend to Bolna and point the *dev* agent at it.
#
#   cd backend && bolna/dev_tunnel.sh        # Ctrl+C stops the tunnel
#
# Needs the backend running on $PORT (default 8000): Bolna checks the model
# endpoint through the tunnel when the agent is synced. backend/.env holds
# the dev agent's BOLNA_AGENT_ID (empty on a first run, which creates it). sync_agent refuses to point prod's agent
# at a tunnel, so this can't move prod calls onto your laptop. Quick-tunnel
# URLs change every run, which is why the sync happens here each time.
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${PORT:-8000}"
LOG="$(mktemp -t fivo-tunnel)"

if ! grep -qE '^BOLNA_AGENT_ID=.+' .env; then
  echo "backend/.env has no BOLNA_AGENT_ID: this run creates the dev agent and prints its id." >&2
  echo "Put the id in backend/.env, then run this again." >&2
fi

cloudflared tunnel --no-autoupdate --protocol http2 --url "http://localhost:$PORT" >"$LOG" 2>&1 &
TUNNEL_PID=$!
trap 'kill "$TUNNEL_PID" 2>/dev/null || true; rm -f "$LOG"' EXIT

URL=""
for _ in $(seq 1 60); do
  URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" | head -1 || true)"
  [ -n "$URL" ] && break
  kill -0 "$TUNNEL_PID" 2>/dev/null || { cat "$LOG" >&2; exit 1; }
  sleep 1
done
[ -n "$URL" ] || { echo "Tunnel didn't come up:" >&2; cat "$LOG" >&2; exit 1; }
echo "Tunnel: $URL"

# Extra arguments go to sync_agent, e.g. to try turn timing on the dev agent:
#   bolna/dev_tunnel.sh --endpointing 500 --interrupt-words 3
.venv/bin/python -m bolna.sync_agent --public-url "$URL" --name "Fivo daily check-in (dev)" "$@"
echo "Dev agent now calls $URL. Ctrl+C to stop."
wait "$TUNNEL_PID"
