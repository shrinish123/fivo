---
mode: testing
max_steps: 25
timeout: 240
---

# Assistant chat — happy path

End-to-end: signup, navigate to assistant, send a message, verify a streamed Groq response arrives.

## Open signup page
Open http://localhost:3000/signup and wait for the "Create your account" heading to be visible.

## Fill and submit signup
Type "Kane" into the First name field. Type "Tester" into the Last name field. Type "kane-1779369961@example.com" into the Email field. Type "Sup3rSecret!" into the Password field. Click the "Create account" submit button. Then wait 3 seconds for the redirect to complete.

## Navigate to assistant
Open http://localhost:3000/assistant. Wait for the chat input with the placeholder "Ask anything about your finances..." to be visible. Verify the "AI Assistant" breadcrumb label is visible in the page header.

## Send a chat message
Type "Reply with just the word READY" into the chat input. Click the Send button. Wait up to 5 seconds for a user message bubble containing "Reply with just the word READY" to appear in the chat thread.

## Verify assistant reply arrived
Wait up to 45 seconds for an assistant message bubble to appear in the chat thread (assistant bubbles have a small "auto_awesome" sparkle icon on their left). Store the visible text of the most recent assistant message bubble as 'assistant_reply'. Assert that the value of 'assistant_reply' contains the word "READY". Assert that the value of 'assistant_reply' does NOT contain the substring "dev-stub".
