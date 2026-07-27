---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Log a grocery transaction via text and verify correct category assignment

## Step 1
Log a grocery transaction via text and verify correct category assignment

An existing user logs a grocery purchase and verifies the transaction is correctly categorized as 'Groceries', confirming the categorization fix is not limited to a single keyword.

Steps:
1. Navigate to the dashboard at https://fivoai.netlify.app/app.
2. Enter the text '85 on groceries at Safeway' into the transaction input field.
3. Click the submit button to log the transaction.

## Step 2
Log a grocery transaction via text and verify correct category assignment

An existing user logs a grocery purchase and verifies the transaction is correctly categorized as 'Groceries', confirming the categorization fix is not limited to a single keyword.

Steps:
4. Navigate to the transactions page at '/app/transactions'.
5. Locate the new transaction row for 'Safeway' with an amount of '85'.
6. Verify the category badge or label for this transaction.
