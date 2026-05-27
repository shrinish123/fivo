# Login helper

Opens the login page and signs in as the seeded kane-e2e test user. Imported by every authenticated flow as the first step.

## Open login page
Open http://localhost:3000/login and wait for the email and password inputs to render.

## Submit credentials
Type "{{email}}" into the input field with the label "Email".
Type "{{password}}" into the input field with the label "Password".
Click the "Sign in" button.
Wait for the browser URL to change to http://localhost:3000/.

## Verify login succeeded
Verify the left sidebar shows the "Fivo" logo and the "Voice Finance" tagline.
Verify the top navigation profile area shows the name "{{full_name}}".
