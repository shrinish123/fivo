---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Redirect unauthenticated user from agent page to login

## Step 1
Redirect unauthenticated user from agent page to login

Verifies that a user who is not logged in is redirected to the login page when attempting to access the protected '/app/agent' URL directly.

Steps:
1. Ensure any existing user sessions are cleared (e.g., clear cookies and local storage).
2. Navigate directly to the `/app/agent` URL.
3. Verify the browser is automatically redirected.
4. Verify the login page is displayed.
5. Verify an informational message is displayed indicating the reason for the redirect.
