---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify slider maximum boundary updates the distribution plan

## Step 1
Verify slider maximum boundary updates the distribution plan

A user adjusts the distribution plan to its maximum duration (24 months) using the slider and verifies that both the confirmation card and the workspace mirror reflect the change.

Steps:
1. Navigate to the application's login page and log in.
2. In the agent input field, type 'Spread my Apple Store purchase over 6 months' and submit.
3. Drag the months slider all the way to the right (maximum position).
4. Verify the 'Months' tile on the card updates to the maximum value.
5. Verify the Workspace mirror updates to the maximum value.
6. Verify the 'Per month' amount is recalculated correctly on both the card and workspace.
