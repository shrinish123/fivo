---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Redirect unauthenticated user attempting to access the agent page

## Step 1
Redirect unauthenticated user attempting to access the agent page

Verifies that a user who is not logged in is securely redirected to the login page when trying to access a protected route like /app/agent.

Steps:
1. Ensure any active session is cleared by clearing cookies for the application domain.
2. Attempt to navigate directly to the agent page at ${APP_URL}/app/agent.
3. Verify the browser is automatically redirected to the application's login page.
4. Verify the final URL in the browser's address bar is the login page URL (e.g., ${APP_URL}/login).
