---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Modify distribution duration with slider and cancel the change

## Step 1
Modify distribution duration with slider and cancel the change

A user modifies a 6-month distribution plan to 12 months using the slider, verifies the UI updates in real-time, and then cancels the operation, ensuring the UI reverts and a confirmation banner is displayed.

Steps:
Navigate to the application's login page.
Log in with the test user credentials.
In the agent input field, type 'Spread my Apple Store purchase over 6 months' and submit.
On the 'DistributeConfirm' card, drag the months slider to the 12-month position.
Click the **Cancel** button on the 'DistributeConfirm' card.
Verify that a confirmation banner appears.
