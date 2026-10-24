---
test: ../calls_test.md
status: passed
started: 2026-10-24T14:28:40.072Z
duration_s: 538
session_id: bd1edd56-cbe7-4808-985d-bdf3283237a5
---

# Calls: history, call detail and daily-call settings — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 110.8s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Open Calls from Profile ✓ passed (78.8s)
md5: 9081119e0d8beabe58ab778cd4869f84
Tap the avatar in the top-right corner to open Profile.
Scroll to "Manage" and tap "Calls".
Verify the Calls screen lists calls, each with a date and a status such as "Completed" or "Failed".

## Open a completed call ✓ passed (59.1s)
md5: 271da053a645d243bfb1d81ed7e402a1
Tap the first call whose status is "Completed".
Verify the Call screen shows "Saved on this call" and a "Transcript" with chat bubbles.
Go back twice to return to Profile.

## Call settings ✓ passed (252.2s)
md5: 13af0c39076f8d2371eeab8faaefc316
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
