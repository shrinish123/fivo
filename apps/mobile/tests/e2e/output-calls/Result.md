---
test: ../calls_test.md
status: passed
started: 2026-10-24T12:07:48.854Z
duration_s: 371
session_id: 94aaf39d-d8f4-4988-816a-245139b2ed75
---

# Calls: history, call detail and daily-call settings — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 93.1s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Open Calls from Profile ✓ passed (84s)
md5: 9081119e0d8beabe58ab778cd4869f84
Tap the avatar in the top-right corner to open Profile.
Scroll to "Manage" and tap "Calls".
Verify the Calls screen lists calls, each with a date and a status such as "Completed" or "Failed".

## Open a completed call ✓ passed (64.8s)
md5: 271da053a645d243bfb1d81ed7e402a1
Tap the first call whose status is "Completed".
Verify the Call screen shows "Saved on this call" and a "Transcript" with chat bubbles.
Go back twice to return to Profile.

## Call settings ✓ passed (92s)
md5: e903c5fe65cd283d8020588b24d84f6d
In Profile, tap "Settings".
Verify a "Fivo calls" panel shows a Phone number field, Language, a "Daily check-in" switch and a "Weekly review" switch, and no "Recent calls" list.
If the "Daily check-in" switch is off, turn it on. Do not tap "Save" or "Call me now".
Verify a "Call time" row and day buttons (Mo Tu We Th Fr Sa Su) appear under Daily check-in.
Tap "Call time" and verify a list of times opens with the current time ticked.
Tap "9:30 pm" in the list (scroll a little if it isn't visible). Tap nothing else in the list.
Verify "Call time" now shows "9:30 pm".
