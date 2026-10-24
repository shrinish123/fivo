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

## Call settings
In Profile, tap "Settings".
Verify a "Fivo calls" panel shows a Phone number field, Language and a "Daily check-in" switch.
Scroll down a little within Settings until the "Weekly review" switch is fully visible. Verify it is shown, and that there is no "Recent calls" list anywhere in the panel.
Scroll back up until the "Daily check-in" switch is fully visible.
If the "Daily check-in" switch is off, turn it on. Do not tap "Save" or "Call me now".
Verify a "Call time" row and day buttons (Mo Tu We Th Fr Sa Su) appear under Daily check-in.
Tap "Call time" and verify a list of times opens with the current time ticked.
Tap "9:30 pm" in the list (scroll a little if it isn't visible). Tap nothing else in the list.
Verify "Call time" now shows "9:30 pm".
Scroll down within Settings. Verify a "Missed calls" switch and a "Streak" switch are shown, and that "Streak" is on (it is on by default). Do not change them.
