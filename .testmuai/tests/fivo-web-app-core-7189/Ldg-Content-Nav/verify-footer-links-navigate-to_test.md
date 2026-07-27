---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Verify footer links navigate to the correct pages

## Step 1
Verify footer links navigate to the correct pages

This test ensures the 'Privacy' and 'Sign-in' links in the footer correctly navigate the user to the /privacy and /login pages respectively.

Steps:
1. Navigate to https://fivoai.netlify.app/
2. Scroll to the footer and click the **Privacy** link.
3. Verify the URL has changed to the privacy page.
4. Verify the privacy policy content is displayed.
5. Navigate back to the landing page.
6. Scroll to the footer and click the **Sign in** link.
7. Verify the URL has changed to the sign-in page.
8. Verify the sign-in form is displayed.
