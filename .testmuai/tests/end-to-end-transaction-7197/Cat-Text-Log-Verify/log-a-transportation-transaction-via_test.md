---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Log a transportation transaction via text and verify correct category assignment

## Step 1
Log a transportation transaction via text and verify correct category assignment

An existing user logs a gas purchase and verifies the transaction is correctly categorized as 'Transportation' or a similar seed category.

Steps:
1. Navigate to the dashboard at https://fivoai.netlify.app/app.
2. Enter the text '60 on gas at Chevron' into the transaction input field.
3. Click the submit button to log the transaction.

## Step 2
Navigate to the transactions page at '/app/transactions'.
5. Locate the new transaction row for 'Chevron' with an amount of '60'.
6. Verify the category badge or label for this transaction.
