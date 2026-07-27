---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Redirect unauthenticated user attempting to access the agent page

## Step 1
Redirect unauthenticated user attempting to access the agent page

Verifies that a user who is not logged in is securely redirected to the login page when attempting to access the /app/agent URL directly.

Steps:
1. Open a new browser session with cleared cookies and navigate to /app/agent.
2. Verify the current URL of the browser.
3. Observe the content of the page.
