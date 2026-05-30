#!/usr/bin/env bash
# Enforce: every field declared in backend/app/config.py:Settings must
# appear in:
#   - backend/.env.production  (local prod-style runs)
#   - backend/.env.example     (template for new dev environments)
#   - render.yaml              (auto-synced to Render at deploy)
#
# This catches the drift bug where someone adds a new Settings field
# (e.g. SENTRY_DSN) but forgets to add it to the env files — the deploy
# would silently fall back to a dev default in production. Or worse,
# the field is in .env.production but never makes it to Render at all
# because render.yaml was never updated.
#
# Usage:
#   ./scripts/check-env-completeness.sh
#
# Exits 0 on success, 1 if any field is missing, 2 on internal error.
# Local-only — wire into a pre-push hook if you want it automatic.
# Not enforced in CI (the gitignored .env.production wouldn't be there
# anyway).

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG="$ROOT/backend/app/config.py"
PROD="$ROOT/backend/.env.production"
EXAMPLE="$ROOT/backend/.env.example"
RENDER="$ROOT/render.yaml"

if [[ ! -f "$CONFIG" ]]; then
  echo "✗ config.py not found at $CONFIG" >&2
  exit 2
fi

# Extract field names from the Settings class. We require 4-space
# indentation so module-level vars (and nested classes) don't slip in.
# Pattern: `    field_name: type = ...`
SETTINGS_FIELDS=$(grep -E "^    [a-z][a-z0-9_]+:" "$CONFIG" \
  | awk -F: '{print toupper($1)}' \
  | tr -d ' ' \
  | sort -u)

if [[ -z "$SETTINGS_FIELDS" ]]; then
  echo "✗ No Settings fields found in $CONFIG — did the file format change?" >&2
  exit 2
fi

EXPECTED_COUNT=$(echo "$SETTINGS_FIELDS" | wc -l | tr -d ' ')

check_file() {
  local file="$1"
  local label="$2"
  local optional="${3:-required}"

  if [[ ! -f "$file" ]]; then
    # `.env.production` is gitignored (contains real secrets), so it
    # won't exist in CI checkouts. Skip with a notice but don't fail.
    # Local devs running this script will still get coverage because
    # they have the file.
    if [[ "$optional" == "optional" ]]; then
      echo "○ $label not present (gitignored, skipped)"
      return 0
    fi
    echo "✗ $label not found at $file" >&2
    return 1
  fi

  # Extract UPPER_SNAKE keys from KEY=value lines, ignoring comments.
  local present
  present=$(grep -E "^[A-Z][A-Z0-9_]+=" "$file" | cut -d= -f1 | sort -u)

  # comm -23 emits lines in stream 1 (Settings) not in stream 2 (env file).
  local missing
  missing=$(comm -23 <(echo "$SETTINGS_FIELDS") <(echo "$present") || true)

  if [[ -n "$missing" ]]; then
    echo "✗ $label is missing $(echo "$missing" | wc -l | tr -d ' ') Settings field(s):"
    echo "$missing" | sed 's/^/    - /'
    return 1
  fi

  echo "✓ $label: all $EXPECTED_COUNT Settings fields present"
  return 0
}

check_render_yaml() {
  # render.yaml uses YAML `key: ENV_NAME` lines under envVars. Extract
  # the right column; format is either `value: ...` or `sync: false`,
  # but the key name comes from `key: ENV_NAME` lines specifically.
  if [[ ! -f "$RENDER" ]]; then
    echo "✗ render.yaml not found at $RENDER" >&2
    return 1
  fi

  local present
  present=$(grep -E "^\s*-?\s*key:\s*[A-Z][A-Z0-9_]+\s*$" "$RENDER" \
    | awk '{print $NF}' \
    | sort -u)

  local missing
  missing=$(comm -23 <(echo "$SETTINGS_FIELDS") <(echo "$present") || true)

  if [[ -n "$missing" ]]; then
    echo "✗ render.yaml is missing $(echo "$missing" | wc -l | tr -d ' ') Settings field(s):"
    echo "$missing" | sed 's/^/    - /'
    return 1
  fi

  echo "✓ render.yaml: all $EXPECTED_COUNT Settings fields present"
  return 0
}

fail=0
check_file "$PROD" "backend/.env.production" optional || fail=1
check_file "$EXAMPLE" "backend/.env.example" || fail=1
check_render_yaml || fail=1

if [[ $fail -ne 0 ]]; then
  echo ""
  echo "Add the missing keys to the indicated file(s) and re-run."
  echo "Source of truth: backend/app/config.py:Settings"
  exit 1
fi

echo ""
echo "✓ env-completeness check passed"
