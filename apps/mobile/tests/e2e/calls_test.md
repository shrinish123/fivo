---
mode: testing
max_steps: 40
timeout: 360
---

# Calls: history, call detail and daily-call settings

## Sign in
@import ./helpers/login.md

## Open Calls from Profile
Tap the avatar in the top-right corner to open Profile.
Scroll to "Manage" and tap "Calls".
Verify the Calls screen lists calls, each with a date and a status such as "Completed" or "Failed".

## Open a completed call
Tap the first call whose status is "Completed".
Verify the Call screen shows "Saved on this call" and a "Transcript" with chat bubbles.
Go back twice to return to Profile.

## Daily call settings
In Profile, tap "Settings".
Verify a "Daily check-in call" panel shows a Phone number field, Language, Call time and a "Call me every day" switch.
Note the time "Call time" shows now.
Tap "Call time" and verify a list of times opens with the current time ticked.
Tap "9:30 pm" in the list (scroll a little if it isn't visible). Tap nothing else in the list.
Verify "Call time" now shows "9:30 pm". Do not tap "Save" or "Call me now".
