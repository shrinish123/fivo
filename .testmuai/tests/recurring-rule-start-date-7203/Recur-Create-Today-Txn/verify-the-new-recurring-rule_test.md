---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify the new recurring rule form UI and default start date

## Step 1
Verify the new recurring rule form UI and default start date

Checks the recurring rule form to ensure the 'Start date' input is present and defaults to today, and that the old 'Log first occurrence' checkbox is removed.

Steps:
1. Navigate to http://localhost:3000/signup and create a new user account.
2. Navigate to the /app/recurring page.
3. Click the **Add** or new rule button.
4. Verify that a **Start date** input field is visible on the form.
5. Verify the value in the **Start date** input field defaults to the current date.
6. Scan the entire form for a 'Log first occurrence' checkbox.
