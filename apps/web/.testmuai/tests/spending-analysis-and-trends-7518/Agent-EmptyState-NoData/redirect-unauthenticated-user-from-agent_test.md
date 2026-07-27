---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Redirect unauthenticated user from agent page to login

## Step 1
Redirect unauthenticated user from agent page to login

Verifies that an unauthenticated user attempting to access the /app/agent page is securely redirected to the login page.

Steps:
1. Ensure the user is logged out by clearing session cookies or using a new incognito window.
2. Attempt to navigate directly to the /app/agent URL.
3. Wait for the page to load and verify the final URL.
4. Verify the content of the displayed page.
