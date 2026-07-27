---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Create a recurring rule with a future start date and verify no transaction is generated today

## Step 1
Create a recurring rule with a future start date and verify no transaction is generated today

Verifies that a recurring rule created with a future start date is saved but does not generate a transaction immediately.

Steps:
1. Navigate to http://localhost:3000/signup and create a new user account.
2. Navigate to the /app/recurring page.
3. Click the **Add** or new rule button.
4. Enter 'Spotify' into the **Merchant** field.
5. Enter '9.99' into the **Amount** field.
6. Select 'Monthly' from the **Frequency** dropdown.
7. Click the **Start date** input and select a date one month from today.
8. Click the **Save** button.
9. Navigate to the /app/transactions page.
10. Verify that no transaction for 'Spotify' is listed.
