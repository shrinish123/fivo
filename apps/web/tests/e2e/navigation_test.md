---
mode: testing
max_steps: 35
timeout: 300
---

# Sidenav navigation (authenticated)

After logging in, walks every primary route via the sidenav and confirms each page renders without an error state.

## Sign in
@import ./helpers/login.md

## Navigate to Transactions
Click the "Transactions" link in the left sidebar.
Verify the URL changes to a path ending in "/transactions".
Verify the "Transactions" link in the sidebar is now styled as the active item.
Verify a large "History" heading is visible at the top of the main content area.

## Navigate to Analytics
Click the "Analytics" link in the left sidebar.
Verify the URL changes to a path ending in "/analytics".
Verify the "Analytics" link in the sidebar is now styled as the active item.
Verify a large "Financial Analytics" heading is visible at the top of the main content area.

## Navigate to Assistant
Click the "Assistant" link in the left sidebar.
Verify the URL changes to a path ending in "/assistant".
Verify the "Assistant" link in the sidebar is now styled as the active item.
Verify the breadcrumb text "AI Assistant" is visible at the top of the main content area.

## Navigate back Home
Click the "Home" link in the left sidebar.
Verify the URL is back at the root path "/".
Verify the voice hero bar with placeholder "Tap to speak or type your command..." is visible again.
