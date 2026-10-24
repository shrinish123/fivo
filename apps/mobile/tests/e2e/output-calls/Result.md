---
test: ../calls_test.md
status: passed
started: 2026-10-24T02:27:52.773Z
duration_s: 595
session_id: 8ba7ea80-3f93-4c18-84b8-40708d6b6f2c
---

# Calls: history, call detail and daily-call settings — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 130.1s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Open Calls from Profile ✓ passed (68.2s)
md5: 9081119e0d8beabe58ab778cd4869f84
Tap the avatar in the top-right corner to open Profile.
Scroll to "Manage" and tap "Calls".
Verify the Calls screen lists calls, each with a date and a status such as "Completed" or "Failed".

## Open a completed call ✓ passed (59.2s)
md5: 271da053a645d243bfb1d81ed7e402a1
Tap the first call whose status is "Completed".
Verify the Call screen shows "Saved on this call" and a "Transcript" with chat bubbles.
Go back twice to return to Profile.

## Daily call settings ✓ passed (100.3s)
md5: f716ba92afe04a412c52a46de2b2076a
In Profile, tap "Settings".
Verify a "Daily check-in call" panel shows a Phone number field, Language, Call time and a "Call me every day" switch.
Note the time "Call time" shows now.
Tap "Call time" and verify a list of times opens with the current time ticked.
Tap "9:30 pm" in the list (scroll a little if it isn't visible). Tap nothing else in the list.
Verify "Call time" now shows "9:30 pm". Do not tap "Save" or "Call me now".
