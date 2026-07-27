---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Create recurring rule with future start date and verify no transaction is created today

## Step 1
Enter 'newuser_future@example.com' in the email field and 'TestPass123' in the password field, then click the **Sign Up** button

## Step 2
Click the **Add New Rule** button
Enter 'Netflix' into the **Merchant** field
Enter '199' into the **Amount** field
Select 'Monthly' from the **Frequency** dropdown menu
Click the **Start date** input and select a date one month in the future
Click the **Save** button to create the rule
Verify the new rule is listed on the /app/recurring page

## Step 3
Examine the list of transactions for today's date
