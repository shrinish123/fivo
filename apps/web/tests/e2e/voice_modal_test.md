---
mode: testing
max_steps: 30
timeout: 240
---

# Voice modal open/close (authenticated)

After logging in, opens the voice modal from each entrypoint and confirms ESC dismisses it. Uses positive-phrasing assertions throughout so the analyzer doesn't get confused by double negatives (a previous version of this test failed at step 3 due to an inverted assertion — see earlier triage).

## Sign in
@import ./helpers/login.md

## Open modal from sidebar "Ask Fivo"
Click the "Ask Fivo" button at the very bottom of the left sidebar.
Verify the heading "Listening..." is visible centered on the page.
Verify the text "Fivo Active" is visible near the listening heading.

## Close modal with Escape
Press the Escape key.
Verify the voice hero bar placeholder "Tap to speak or type your command..." is visible in the main content area.
Verify the "Cmd + K" badge is visible near the voice input bar (this only renders on the dashboard, not over the modal).

## Open modal from hero-bar mic icon
Click the microphone icon inside the voice hero bar in the main content area.
Verify the heading "Listening..." is visible centered on the page again.

## Close modal with Escape again
Press the Escape key.
Verify the voice hero bar placeholder "Tap to speak or type your command..." is visible in the main content area.

## Open modal by focusing the hero-bar input
Click into the text input that says "Tap to speak or type your command...".
Verify the heading "Listening..." is visible centered on the page.
