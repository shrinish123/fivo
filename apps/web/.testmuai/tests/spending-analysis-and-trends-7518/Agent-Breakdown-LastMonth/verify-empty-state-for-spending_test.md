---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify empty state for spending breakdown with no transaction data

## Step 1
Verify empty state for spending breakdown with no transaction data

Ensures the agent displays a user-friendly message when a user with no spending data for the last month asks for a breakdown.

Steps:
1. Navigate to the application's login page.
2. Log in with the account 'nodata@example.com'.
3. Navigate to the `/app/agent` page.
4. Enter 'Where did my money go last month' into the agent text input.
5. Press Enter or click the submit button.
6. Verify that no chart is displayed.
7. Verify that an empty state message is displayed.
