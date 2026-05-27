#!/usr/bin/env bash
# Runner for the assistant e2e test.
# Substitutes a fresh email/password into the template, then invokes kane-cli.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE="$HERE/assistant_chat_test.template.md"
GENERATED="$HERE/assistant_chat_test.md"

EMAIL="kane-$(date +%s)@example.com"
PASSWORD="Sup3rSecret!"

sed -e "s|__EMAIL__|$EMAIL|g" -e "s|__PASSWORD__|$PASSWORD|g" "$TEMPLATE" > "$GENERATED"
rm -rf "$HERE/output-assistant_chat" 2>/dev/null || true

echo "==> Using email: $EMAIL"
echo "==> Running kane-cli..."

export PATH="/Users/shrinishv/.nvm/versions/node/v20.20.2/bin:$PATH"
kane-cli testmd run "$GENERATED" --agent --headless --timeout 300 "$@"
