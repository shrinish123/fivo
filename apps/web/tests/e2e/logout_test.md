---
mode: testing
max_steps: 20
timeout: 180
---

# Logout flow

After logging in, clicks the logout icon in the top nav and confirms the app redirects to the login page and forgets the session.

## Sign in
@import ./helpers/login.md

## Click the logout icon
Click the logout icon button in the top-right of the top navigation bar (the icon next to the user profile area).
Wait for the browser URL to change to a path ending in "/login".

## Verify back on login page
Verify the heading "Welcome back" is visible on the page.
Verify input fields labeled "Email" and "Password" are visible.

## Confirm session was cleared
Open http://localhost:3000/ directly in a new navigation.
Verify the browser is redirected to a URL ending in "/login" (the dashboard is not accessible).
