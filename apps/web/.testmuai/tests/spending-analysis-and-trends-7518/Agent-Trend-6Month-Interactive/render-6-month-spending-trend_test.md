---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Render 6-month spending trend and verify default expense view

## Step 1
Render 6-month spending trend and verify default expense view

A logged-in user asks the agent to show their spending trend for the last 6 months and verifies that a vertical bar chart correctly renders with the default 'Expense' view selected.

Steps:
1. Navigate to the application's login page.
2. Enter 'user@example.com' into the **Email** field and 'Password123' into the **Password** field.
3. Click the **Sign In** button.
4. Navigate to the `/app/agent` page.
5. Enter 'Show my spending trend for the last 6 months' into the agent input field and submit.
6. Verify the chart title and the default chip selection.
7. Verify the presence of data view chips.
8. Inspect the chart's bars.
