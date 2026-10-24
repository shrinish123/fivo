---
test: ../login.md
status: failed
started: 2026-10-24T13:46:39.273Z
duration_s: 0
session_id: 03d04f07-33eb-4bdf-bbb1-e6d55e156371
---

# Sign in helper — Result

## Open the sign-in screen ✓ passed (—)
md5: 2318ed876a5252588c5a75af4df14d63
Open the app and wait for the "Sign in" screen with Email and Password fields.
If the Home screen is already showing a greeting, skip the rest of this helper.

## Submit credentials ✗ failed (—)
md5: 1e1b976a01a6f48bf01a7a95bb790c6f
Type "{{email}}" into the Email field.
Type "{{password}}" into the Password field.
Tap the "Sign in" button.
Verify the Home screen shows a greeting that contains "{{first_name}}".
