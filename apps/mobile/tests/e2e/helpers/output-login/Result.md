---
test: ../login.md
status: passed
started: 2026-10-24T12:07:48.854Z
duration_s: 0
session_id: 94aaf39d-d8f4-4988-816a-245139b2ed75
---

# Sign in helper — Result

## Open the sign-in screen ✓ passed (—)
md5: 2318ed876a5252588c5a75af4df14d63
Open the app and wait for the "Sign in" screen with Email and Password fields.
If the Home screen is already showing a greeting, skip the rest of this helper.

## Submit credentials ✓ passed (—)
md5: 1e1b976a01a6f48bf01a7a95bb790c6f
Type "{{email}}" into the Email field.
Type "{{password}}" into the Password field.
Tap the "Sign in" button.
Verify the Home screen shows a greeting that contains "{{first_name}}".
