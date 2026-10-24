---
test: ../activity_test.md
status: passed
started: 2026-10-24T01:22:29.508Z
duration_s: 511
session_id: 9b1340db-d7fd-4fad-806a-24101e8f07a4
---

# Activity: search and open a transaction — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 29.759999999999998s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Open Activity ✓ passed (35.9s)
md5: cad4a8a515153901df901b625553a470
Tap the "Activity" tab and verify transactions are grouped under day headings.

## Search ✓ passed (165.7s)
md5: 575d53fe76c1677b6d7c8af6baedd090
Type "Metro" into the "Search transactions" field.
Verify every visible transaction is named "Metro".
Clear the search field and verify other transactions appear again.

## Open a transaction ✓ passed (59.2s)
md5: 2b7f60e233d90f4871bf55b8149a6fc0
Tap the first transaction in the list.
Verify the Transaction screen shows its name, an amount, a Category row and a Payment method row.
Verify Edit, Distribute and Delete buttons are visible. Do not tap Delete.
Go back to the Activity list.
