---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify recurring rule form UI elements are correct

## Step 1
Verify recurring rule form UI elements are correct

Validates that the new recurring rule form at /app/recurring displays the 'Start date' input defaulted to today and confirms the 'Log first occurrence' checkbox is no longer present.

Steps:
1. Navigate to http://localhost:3000/login and sign in with test credentials.
2. Navigate to the /app/recurring page.
3. Click the **Add** button.
4. Verify the presence of the 'Start date' input field.
5. Check the default value of the **Start date** input.
6. Scan the entire form for the old checkbox.
