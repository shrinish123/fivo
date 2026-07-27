---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Cancel the creation of a distribution plan

## Step 1
Navigate to ${APP_URL}/login and log in as user@example.com.
In the agent chat input, type 'Spread my Apple Store purchase over 6 months' and submit.
Click the **Cancel** button on the card.
Verify the banner displays the text 'Distribution cancelled'.

## Step 2
Navigate to the transactions page at ${APP_URL}/app/transactions.
Locate the 'Apple Store' transaction.
