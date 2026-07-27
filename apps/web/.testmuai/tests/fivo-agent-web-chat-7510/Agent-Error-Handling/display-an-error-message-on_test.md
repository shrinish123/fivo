---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Display an error message on network interruption mid-stream

## Step 1
Display an error message on network interruption mid-stream

Validates that the UI provides clear feedback to the user if the network connection is lost while the agent is streaming a response.

Steps:
Navigate to /app/agent and log in.
Open the browser's developer tools and select the 'Network' tab.
Send a message that requires a multi-step response, such as 'Summarise my income for May'.
While the response is streaming, use the developer tools to throttle the network to 'Offline'.
Observe the conversation view.
Set the network throttling back to 'Online'.
Verify the composer is functional.
