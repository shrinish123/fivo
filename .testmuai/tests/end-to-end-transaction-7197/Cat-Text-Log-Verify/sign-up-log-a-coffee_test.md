---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Sign up, log a coffee transaction via text, and verify correct category assignment

## Step 1
Sign up, log a coffee transaction via text, and verify correct category assignment

A new user signs up, logs a transaction for '200 on coffee at Starbucks' using the text input, and verifies the transaction is correctly categorized as 'Food & Dining' on the transactions page.

Steps:
1. Navigate to https://fivoai.netlify.app/
2. Click the **Get on the closed beta** button.
3. Enter a unique email address and a secure password into the respective fields and submit the form.
4. Locate the text input field for logging new transactions on the dashboard.
5. Enter the text '200 on coffee at Starbucks' into the input field.
6. Click the submit button to log the transaction.
7. Navigate to the transactions page, typically located at '/app/transactions'.
8. Locate the new transaction row for 'Starbucks' with an amount of '200'.
9. Verify the category badge or label for this transaction.
