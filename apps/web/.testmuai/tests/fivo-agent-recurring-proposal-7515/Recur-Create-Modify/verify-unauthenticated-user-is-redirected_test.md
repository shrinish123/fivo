---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify unauthenticated user is redirected from agent page

## Step 1
Verify unauthenticated user is redirected from agent page

An unauthenticated user attempts to access the agent chat page and should be redirected to the login page.

Steps:
1. Navigate directly to the agent chat page at `${APP_URL}/app/agent`.
2. Verify the current URL is the application's login page.
