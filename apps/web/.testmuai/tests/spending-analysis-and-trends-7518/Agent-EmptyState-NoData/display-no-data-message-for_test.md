---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Display no data message for spending breakdown with no transaction history

## Step 1
Display no data message for spending breakdown with no transaction history

Verifies that when a user with no transaction data for the last month asks for a spending breakdown, the agent displays a helpful empty state message instead of a chart.

Steps:
1. Navigate to the application's login page.
2. Enter 'no-data-user@example.com' in the **Email** field and 'TestPass123' in the **Password** field.
3. Click the **Sign In** button.
4. Navigate to /app/agent.
5. Enter 'Where did my money go last month' into the agent input field.
6. Click the **Send** or submit button.
7. Verify that no chart or data visualization is rendered.
8. Verify a user-friendly message is displayed.
