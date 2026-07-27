---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Create a recurring rule starting today and verify a single transaction is generated

## Step 1
Create a recurring rule starting today and verify a single transaction is generated

Verifies that creating a monthly recurring rule with a start date of today immediately generates exactly one corresponding transaction.

Steps:
1. Navigate to http://localhost:3000/signup and create a new user account.
2. Navigate to the /app/recurring page.
3. Click the **Add** or new rule button.
4. Enter 'Netflix' into the **Merchant** field.
5. Enter '19.99' into the **Amount** field.
6. Select 'Monthly' from the **Frequency** dropdown.
7. Verify the **Start date** input defaults to today's date.
8. Click the **Save** button.
9. Navigate to the /app/transactions page.
10. Verify that exactly one transaction for 'Netflix' is present.
11. Verify the 'Netflix' transaction has a recurring indicator.
