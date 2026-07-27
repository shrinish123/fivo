---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Toggle spending trend view to Net and back to Expense

## Step 1
Toggle spending trend view to Net and back to Expense

A user interacts with the spending trend chart by switching to the 'Net' view and then back to the 'Expense' view, verifying the chart updates correctly at each step.

Steps:
1. Navigate to `/app/agent` and log in as 'user@example.com'.
2. Enter 'Show my spending trend for the last 6 months' into the agent input field and submit.
3. Click the **Net** chip.
4. Verify the chart title updates to reflect the Net view.
5. Verify the chart bars update to show net spending data.
6. Click the **Expense** chip again.
7. Verify the chart title reverts to the default.
