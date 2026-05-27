---
test: ../login.md
status: passed
started: 2026-05-20T15:39:31.002Z
duration_s: 0
session_id: 1166bc16-a3f3-434e-88b9-5a0f1d03bf1f
---

# Login helper — Result

## Open login page ✓ passed (—)
md5: d3373ac39977bd5d9b8ee6acf19b6a1f
Open http://localhost:3000/login and wait for the email and password inputs to render.

## Submit credentials ✓ passed (—)
md5: 5a610e80ef2fb796bc254e0cbf4a3c4f
Type "{{email}}" into the input field with the label "Email".
Type "{{password}}" into the input field with the label "Password".
Click the "Sign in" button.
Wait for the browser URL to change to http://localhost:3000/.

## Verify login succeeded ✓ passed (—)
md5: 5de2a9efded83adf81bc26a3dd6b3761
Verify the left sidebar shows the "Fivo" logo and the "Voice Finance" tagline.
Verify the top navigation profile area shows the name "{{full_name}}".
