---
test: ../voice_modal_test.md
status: passed
started: 2026-05-20T15:55:15.324Z
duration_s: 1034
session_id: 0d00dd55-ad10-45cc-8500-565e89c71c27
---

# Voice modal open/close (authenticated) — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 3 inlined steps, 237.5s)

## Open modal from sidebar "Ask Fivo" ✓ passed (139.3s)
md5: 8a3fda5bc3ca0f97e3e54155a9f49a6b
Click the "Ask Fivo" button at the very bottom of the left sidebar.
Verify the heading "Listening..." is visible centered on the page.
Verify the text "Fivo Active" is visible near the listening heading.

## Close modal with Escape ✓ passed (157.4s)
md5: 7b790ed5e43e146819c3d9416e14557e
Press the Escape key.
Verify the voice hero bar placeholder "Tap to speak or type your command..." is visible in the main content area.
Verify the "Cmd + K" badge is visible near the voice input bar (this only renders on the dashboard, not over the modal).

## Open modal from hero-bar mic icon ✓ passed (167.7s)
md5: 966cd69e022cdd465bb7db3b275ff49b
Click the microphone icon inside the voice hero bar in the main content area.
Verify the heading "Listening..." is visible centered on the page again.

## Close modal with Escape again ✓ passed (123.1s)
md5: 2d2690aead6b73305839a0bc3c9984cc
Press the Escape key.
Verify the voice hero bar placeholder "Tap to speak or type your command..." is visible in the main content area.

## Open modal by focusing the hero-bar input ✓ passed (82.2s)
md5: a3dc635ab3b24f234c6cfa6cacb1727e
Click into the text input that says "Tap to speak or type your command...".
Verify the heading "Listening..." is visible centered on the page.
