#!/usr/bin/env bash
# Voice transcription smoke test against the live API container.
# Kane-cli can't drive a real microphone in headless Chrome, so we exercise
# the /voice/transcribe endpoint directly with a synthetic WAV.

set -euo pipefail

API_BASE="${API_BASE:-http://localhost:8000/api/v1}"
WAV="${TMPDIR:-/tmp}/fivo-voice-smoke.wav"

PY="${FIVO_PY:-/Users/shrinishv/Documents/personal/fivo/backend/.venv/bin/python}"

"$PY" - <<PY > /dev/null
import math, struct, wave
sr = 16000
with wave.open("$WAV", "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    for i in range(int(sr * 0.8)):
        v = int(2000 * math.sin(2 * math.pi * 440 * i / sr))
        w.writeframes(struct.pack("<h", v))
PY

echo "==> Created test WAV: $WAV ($(wc -c < "$WAV") bytes)"

EMAIL="voice-smoke-$(date +%s)@example.com"
PASS="Sup3rSecret!"

TOKEN=$(curl -fsS -X POST "$API_BASE/auth/signup" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASS\",\"first_name\":\"Voice\",\"last_name\":\"Smoke\"}" \
  | "$PY" -c "import json,sys;print(json.loads(sys.stdin.read())['access_token'])")

echo "==> Signed up $EMAIL"

RESPONSE=$(curl -fsS -X POST "$API_BASE/voice/transcribe" \
  -H "Authorization: Bearer $TOKEN" \
  -F "audio=@$WAV;type=audio/wav")

echo "==> Transcribe response:"
echo "$RESPONSE" | "$PY" -m json.tool

STATUS=$(echo "$RESPONSE" | "$PY" -c "import json,sys;print(json.loads(sys.stdin.read())['status'])")
AUDIO_URL=$(echo "$RESPONSE" | "$PY" -c "import json,sys;print(json.loads(sys.stdin.read()).get('audio_url') or '')")

if [ "$STATUS" != "processed" ]; then
  echo "FAIL: expected status=processed, got $STATUS" >&2
  exit 1
fi

# Confirm the audio is actually reachable at the public URL
if [ -n "$AUDIO_URL" ]; then
  echo "==> Verifying audio_url is reachable..."
  curl -fsSI "$AUDIO_URL" > /dev/null || { echo "FAIL: audio_url not reachable" >&2; exit 1; }
  echo "==> audio_url OK"
fi

LIST=$(curl -fsS "$API_BASE/voice/records" -H "Authorization: Bearer $TOKEN")
COUNT=$(echo "$LIST" | "$PY" -c "import json,sys;print(len(json.loads(sys.stdin.read())['records']))")
if [ "$COUNT" -lt 1 ]; then
  echo "FAIL: expected at least 1 record in list, got $COUNT" >&2
  exit 1
fi

echo "==> PASS: transcription persisted ($COUNT records visible to user)"
