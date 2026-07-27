---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Redirect unauthenticated user from Agent Hub to login page

## Step 1
Redirect unauthenticated user from Agent Hub to login page

Verifies that a user who is not logged in is securely redirected to the login page when attempting to access the /app/agent URL directly.

Steps:
1. Ensure the user is fully logged out by clearing session cookies and storage.
2. In a new browser session, navigate directly to the Agent Hub URL: ${APP_URL}/app/agent.
3. Verify the page redirects.
