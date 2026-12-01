# Split with friends: system design

Adding Splitwise-style group splitting to Fivo, an existing personal-finance
product, without breaking what's there. Mockups:
claude.ai/artifact/N7LTwKZEE3zSsKahLcU72P (15 screens + flow).

## 1. Requirements

**Functional**
- Groups (trip, home, couple, other) and one-to-one "friend" splits.
- Members can be Fivo users or just a name (plus optional phone/email) who
  claims their place on sign-up.
- Add an expense: one or more payers; split equally, by exact amounts, %,
  shares, or by item from a receipt (Pro).
- Balances per group, per friend and overall; simplify debts (per group).
- Settle up (UPI, cash, other) and send a reminder link.
- Comments and change history per expense; recurring group bills; CSV export.
- Invite link → sign up first → land in the group.
- Every expense, split or not, has **Count in budget**. A shared bill counts
  only your share by default.
- Splits by voice, in the agent, and from any already-logged transaction.
- Pro (behind a flag until billing exists): receipt scan + items, currency
  conversion, group charts, splits on calls.

**Non-functional**
- Money is exact: shares always sum to the total, to the paisa.
- A shared expense is written atomically: split rows, every member's personal
  transaction and the activity row commit together or not at all.
- Safe retries: a mobile retry or a double "yes" never creates two expenses.
- Concurrent edits by two members don't silently overwrite each other.
- Additive migrations only: the old app version keeps working while Render
  swaps instances.
- Nothing about existing users changes unless they use Split.

## 2. The core idea: two ledgers and one budget lens

| | What it answers | Where it lives |
|---|---|---|
| **Personal ledger** | What moved in and out of *my* accounts | `transactions` (existing) |
| **Split ledger** | Who paid what for the group, who owes whom | new `split_*` tables, shared by members |
| **Budget lens** | What counts as *my* spending | one SQL expression over `transactions` |

Each registered member of a shared expense gets a **linked personal
transaction**:

| Case (expense ₹1,800, 3 ways, my share ₹600) | `amount` | `budget_amount` | `affects_balance` |
|---|---|---|---|
| I paid all of it | 1,800 (cash out) | 600 | true |
| Someone else paid | 600 (my share) | null | **false** (no cash moved) |
| I paid ₹500 of it (two payers) | 500 | 600 | true |
| I settle up, paying Rahul ₹600 | 600 | — (`counts_in_budget` false) | true |
| Rahul pays me back ₹1,200 | 1,200, type income | — (`counts_in_budget` false) | true |

Why linked transactions rather than a separate view: everything that already
reads `transactions` (the Transactions list, search, RAG, the agent's reads,
"today's spends" on calls, exports, streaks) keeps working with no new code.
Only two things change: **spending sums** use the budget expression, and the
**account balance** ignores `affects_balance = false` rows.

```
budget_value(t) = CASE WHEN NOT t.counts_in_budget THEN 0
                       ELSE COALESCE(t.budget_amount, t.amount) END
```

It lives in one place (`Transaction.budget_value` hybrid expression), and
every spending sum switches to it. Today those sums are scattered across
eight services (§6.2); this change also makes that consistent.

## 3. Data model

### 3.1 Changes to existing tables

**`transactions`**
| Column | Type | Notes |
|---|---|---|
| `counts_in_budget` | bool, not null, default true | The Count in budget switch; for income it means "count in my totals" |
| `budget_amount` | numeric(15,2), null | The part that counts (your share). Null = the full amount. Check `>= 0` |
| `affects_balance` | bool, not null, default true | False for your share of a bill someone else paid |
| `split_expense_id` | uuid FK → split_expenses, null, on delete set null | Indexed |
| `split_settlement_id` | uuid FK → split_settlements, null, on delete set null | |

**`users`**
| Column | Type | Notes |
|---|---|---|
| `uses_tracking` | bool, not null, server default **true** | Existing users are trackers |
| `uses_split` | bool, not null, default false | Sign-up question (multi-select) |
| `upi_vpa` | varchar(100), null | For reminder/settle links (`upi://pay?pa=…`) |

`users.tier` already exists (`free`); Pro reuses it.

### 3.2 New tables

**`split_groups`**
| Column | Type | Notes |
|---|---|---|
| id | uuid pk | |
| name | varchar(80) | |
| kind | varchar(10) | `trip` · `home` · `couple` · `other` · `direct` (a hidden 2-person group for friend-to-friend expenses) |
| currency | char(3) | Default: creator's `preferred_currency` |
| default_split | jsonb, null | `{"method":"shares","weights":{member_id: n}}` |
| simplify_debts | bool, default true | |
| invite_token | varchar(43), unique | 32 random bytes, url-safe; rotatable |
| created_by | uuid FK users | |
| archived_at | timestamptz, null | Soft archive |
| created_at / updated_at | | `TimestampMixin` |

**`split_members`**
| Column | Type | Notes |
|---|---|---|
| id | uuid pk | |
| group_id | uuid FK, on delete cascade | |
| user_id | uuid FK users, **null** | Null = a placeholder added by name |
| display_name | varchar(100) | |
| contact_email / contact_phone | null | For matching a claim and for reminders |
| claim_token | varchar(43), unique, null | Member-specific invite: "you're Kabir in Goa trip" |
| role | varchar(10) | `owner` · `member` |
| joined_at / left_at | timestamptz | `left_at` only allowed at zero balance |
| | | unique (group_id, user_id) where user_id is not null |

**`split_expenses`**
| Column | Type | Notes |
|---|---|---|
| id | uuid pk | |
| group_id | uuid FK | |
| description | varchar(200) | |
| amount | numeric(15,2) > 0 | In `currency` |
| currency | char(3) | |
| fx_rate | numeric(18,8), null | To group currency, fixed at entry (Pro) |
| group_amount | numeric(15,2) | Amount in group currency; all balance math uses this |
| split_method | varchar(10) | `equal` · `exact` · `percent` · `shares` · `itemized` |
| category_name | varchar(50), null | Hint; each member's own transaction keeps its own category |
| occurred_on | date | |
| source | varchar(10) | `app` · `voice` · `agent` · `call` · `receipt` · `recurring` · `from_txn` |
| receipt_url | text, null | |
| recurring_id | uuid FK split_recurring, null | |
| version | int, default 1 | Optimistic lock |
| created_by_member / updated_by_member | uuid FK split_members | |
| created_by_user | uuid FK users | For idempotency |
| idempotency_key | varchar(64), null | unique (created_by_user, idempotency_key) |
| deleted_at | timestamptz, null | Soft delete, so history and "undo" work |

**`split_expense_payers`**: (expense_id, member_id) pk, `amount`. Sum = expense amount.

**`split_expense_shares`**: (expense_id, member_id) pk, `amount` (owed), `weight` numeric null (the %, shares or exact input kept for editing). Sum = expense amount.

**`split_expense_items`** (Pro): id, expense_id, name, amount, position;
**`split_item_shares`**: (item_id, member_id) pk. Tax/service rows are items
shared in proportion; the computed result is written to `split_expense_shares`.

**`split_settlements`**
| Column | Type | Notes |
|---|---|---|
| id, group_id | | |
| from_member / to_member | uuid FK split_members | |
| amount, currency, group_amount | | |
| method | varchar(10) | `upi` · `cash` · `other` |
| note, occurred_on | | |
| created_by_user, idempotency_key, deleted_at | | Same rules as expenses |

**`split_recurring`**: id, group_id, template jsonb (description, amount,
payers, split), frequency, interval, next_run_date, last_run_date, is_active.
Materialised by the existing recurring run, the same way personal
`recurring_transactions` are.

**`split_activity`**: id, group_id, actor_member_id, kind
(`expense_added` · `expense_edited` · `expense_deleted` · `comment` ·
`settled` · `member_added` · `member_joined` · `member_left`), expense_id null,
settlement_id null, payload jsonb (diff or comment text), created_at. One feed
powers comments, change history, the group activity list and, later,
notifications.

### 3.3 Indexes
- `split_members (user_id) where left_at is null`: "my groups"
- `split_members (group_id)`
- `split_expenses (group_id, occurred_on desc) where deleted_at is null`
- `split_expense_payers (member_id)`, `split_expense_shares (member_id)`
- `split_settlements (group_id) where deleted_at is null`
- `split_activity (group_id, created_at desc)`
- `transactions (split_expense_id)`

### 3.4 ER sketch
```
users 1─* split_members *─1 split_groups 1─* split_expenses 1─* split_expense_payers
  │              │                │                 │       1─* split_expense_shares
  │              │                │                 │       1─* split_expense_items 1─* split_item_shares
  │              │                ├─* split_settlements
  │              │                ├─* split_recurring
  │              │                └─* split_activity
  └─* transactions ── split_expense_id / split_settlement_id (one per registered member)
```

## 4. Core algorithms

**Rounding (all methods).** Work in paise (integers). Compute each share's
exact value, floor it, then hand out the leftover paise one at a time by
largest remainder, ties broken by member order. Shares always sum to the total.
Percent must sum to 100; exact amounts must sum to the total, or 422.

**Itemised.** Each item is split among its people; tax and service are spread
in proportion to each person's item subtotal; then the rounding above.

**Balances.** Computed on read per group: `net(m) = paid(m) − owed(m) +
settled_out(m) − settled_in(m)`, in paise. Invariant: Σ net = 0.
- Simplify on: a greedy match of the largest creditor against the largest
  debtor gives at most n−1 transfers.
- Simplify off: pairwise debts from each expense (each sharer owes each payer
  in proportion), then netted per pair.
- A cached `split_member_balances` table is only worth adding if a group goes
  past a few thousand rows; the indexes above keep reads cheap until then.

**Overview** ("you get back / you owe"): the sum over my groups of my net,
in my currency. Groups in other currencies show separately until conversion
(Pro) exists.

## 5. Write paths (one DB transaction each)

**Add expense**
1. Check membership and validate payers and shares (sums, members belong to
   the group, at least one share).
2. Insert the expense, payers and shares (+ items).
3. For each **registered** member with a non-zero part, insert or update their
   linked transaction (table in §2), category = their own category matching
   `category_name`, or none.
4. Insert `split_activity`.
5. Return the expense plus my balance, so the UI needs no second call.

**Edit**: the client sends the `version` it saw. A mismatch returns 409 with
the current expense. On success: recompute shares, update the linked
transactions, keeping each member's own category and `counts_in_budget`
choice, log the diff, then version + 1.

**Delete**: soft delete and log it. Linked transactions: a member who paid
keeps their cash transaction (the money did leave), which loses its split
link and `budget_amount`. Share-only transactions are removed.

**Settle up**: insert the settlement and log it. If the payer or payee uses
tracking, add a cash transaction with `counts_in_budget = false` (settling
isn't new spending).

**Split an existing transaction**: create an expense with me as payer for the
transaction's amount. Link that transaction (`split_expense_id`, `budget_amount`
= my share) instead of creating a new one.

**Idempotency**: POSTs that create money rows take an `Idempotency-Key` header
(mobile, voice commit and agent commit all send one). A repeat returns the
first result.

**Claiming a placeholder**: on sign-up with a claim token (or a matching
email or phone the inviter entered), set `user_id` on the member row and
backfill linked transactions for their existing shares (`affects_balance` false).

**Account deletion**: the person's member rows become placeholders, keeping
their display name. Group history stays intact for everyone else.

## 6. API

### 6.1 New endpoints (`/api/v1/split`, all need auth plus membership unless noted)

| Method & path | What |
|---|---|
| GET `/split/overview` | Get back / owe totals, groups with my balance, friends with balances |
| GET `/split/groups` · POST `/split/groups` | List · create (name, kind, currency, members) |
| GET · PATCH · DELETE `/split/groups/{id}` | Detail · rename, default split, simplify, currency · archive |
| GET `/split/groups/{id}/balances` | Each member's net and who-pays-whom (simplified or pairwise) |
| GET `/split/groups/{id}/activity?cursor=` | Feed: expenses, settlements, comments, member changes |
| GET `/split/groups/{id}/stats` | By category, my share (**Pro**) |
| GET `/split/groups/{id}/export.csv` | CSV |
| POST `/split/groups/{id}/members` · DELETE `…/members/{mid}` | Add by name/phone/email · remove (zero balance only) |
| POST `/split/groups/{id}/leave` | Zero balance only |
| POST `/split/groups/{id}/invite-link` | Rotate the group link |
| POST `/split/groups/{id}/expenses` | Create (Idempotency-Key) |
| POST `/split/preview` | Server-side share calculation, so web and mobile round the same way |
| GET · PATCH · DELETE `/split/expenses/{id}` | Detail with comments and history · edit (with `version`) · delete |
| POST `/split/expenses/{id}/comments` | Add a comment |
| POST `/split/groups/{id}/settlements` · DELETE `/split/settlements/{id}` | Settle up · undo |
| POST `/split/reminders` | Message text and UPI link for a friend; nothing is sent by Fivo |
| GET `/split/friends` · GET `/split/friends/{member_key}` · POST `/split/friends` | Friends with balances · one friend across groups · start a direct split |
| GET · POST `/split/groups/{id}/recurring` · PATCH · DELETE `/split/recurring/{id}` | Recurring group bills |
| POST `/split/receipts/parse` | Image → items via the existing vision model (**Pro**) |
| GET `/split/search?q=` | Search my split expenses |
| GET `/split/invites/{token}` | **Public**, rate-limited preview: group name, first names, totals; with a claim token, that person's balance |
| POST `/split/invites/{token}/accept` | Join, or claim a placeholder (signed-in users) |
| POST `/transactions/{id}/split` | "Split this" on any logged transaction |

### 6.2 Changes to existing APIs and services

| Area | Change |
|---|---|
| `GET/POST/PATCH /transactions` | Response adds `counts_in_budget`, `budget_amount`, `affects_balance`, `split {expense_id, group_id, group_name, role}`. Create/update accept `counts_in_budget`. Amount edits on a split-linked transaction → 409 "edit it in the group". Deleting a share-only transaction → 409. |
| Account balances (`transaction_service`, `/accounts/summary`) | Skip `affects_balance = false` |
| Spending sums → `budget_value` | `analytics_service` (summary, categories, trend, budgets, contributions), `budget_service` (overview/progress), `review_service` (weekly recap), `voice_call_service` (spending summary, stats, budget alerts), `insight_service`, `lender_service` (parked, kept consistent), `distribution_service` (spreads the budget value, not the cash amount) |
| `/users/me` | Adds `uses_tracking`, `uses_split`, `upi_vpa`; PATCH accepts them |
| `/onboarding/complete` | Accepts `goals: ["track", "split"]`. Split-only skips opening balance and budget. |
| `/auth/signup`, `/auth/google` | Optional `invite_token` / `claim_token`; response adds `redirect_to` (the group) |
| `/voice/command/parse` · `/voice/commit` | New intent `add_split`: group or friends matched by name, payer, amount, method. Commit takes the split draft. |
| Agent | Reads: `list_split_groups`, `group_balances`, `friend_balance`, `search_split_expenses`. Proposals: `propose_split_expense`, `propose_settle_up`, `propose_create_group`, committed via the existing proposal flow (`agent_proposals.kind` fits in 20 chars). |
| Calls (Pro, later) | `get_today_context` adds a balances line (opt-in `call_split_mentions`); "split it with Rahul" while staging expenses |
| `/exports/transactions.csv` | Adds counts-in-budget, budget amount, split group |
| RAG text | Adds "split with Rahul, Priya in Goa trip" |
| Demo seed | A Goa trip group with placeholders, a settled Priya and a pending Rahul |
| Streaks | A split expense you added counts as a logged day |

### 6.3 Shared client (`packages/api`)
New `split.ts`: zod schemas for the responses above, plus client functions.
The `transaction` schema gains the new fields as optional, so older mobile
builds keep parsing responses.

## 7. Auth and privacy
- Every group endpoint resolves `split_members` for (group, current user,
  `left_at` null), otherwise 404 (not 403), so group ids don't leak.
- Placeholders never authenticate. Claiming needs a claim token or a verified
  match (Google email, or the phone number already on the account).
- The invite preview shows first names, counts and totals only, is
  rate-limited per IP, and invite tokens can be rotated.
- Other members see a group's expenses, never anyone's personal ledger,
  budgets or the "Count in budget" choice.
- DPDPA deletion: personal data goes, and group rows keep only a display name.

## 8. Pro, behind a flag
`settings.split_pro_enforced = False`, plus a `require_pro("receipt_scan" |
"fx" | "group_stats" | "split_calls")` dependency. It does nothing until
enforced; once billing exists, it checks `users.tier`. Free stays unlimited.

## 9. Frontend
- **Web** (static export, so ids go in query params): `/app/split`,
  `/app/split/group?id=`, `/app/split/friend?id=`, `/join?token=`. Side nav
  gets "Split" after Home.
- **Mobile**: `(tabs)/split.tsx` takes Analytics' slot; Analytics gets
  `href: null` and is opened from Home; the "Activity" label becomes
  "Transactions". Stack screens `split/group/[id]`, `split/expense`,
  `split/settle`, `split/friend/[id]`, `split/receipt`. Deep link
  `fivo://join/<token>` plus the web `/join`.
- Start screen comes from `uses_tracking` / `uses_split`. Split-only Home =
  balances, group activity, and a dismissible "Track your own spending too".

## 10. Migrations (Alembic, all additive, each reversible)
1. `t_split_budget_columns`: `transactions.counts_in_budget` (server default
   true), `budget_amount`, `affects_balance` (server default true), check
   `budget_amount >= 0`. Constant defaults are metadata-only in Postgres 11+,
   so this is instant on a large table.
2. `u_split_user_prefs`: `users.uses_tracking` (server default true),
   `uses_split`, `upi_vpa`.
3. `v_split_core`: groups, members, expenses, payers, shares, settlements,
   activity, plus `transactions.split_expense_id` / `split_settlement_id`
   FKs and the §3.3 indexes.
4. `w_split_extras`: `split_recurring`, `split_expense_items`,
   `split_item_shares`.

No backfill needed: defaults reproduce today's behaviour exactly
(`budget_value` = amount, balances unchanged). Downgrades drop in reverse.

## 11. Testing
- **Math**: unit tests for each method and the rounding. A property test:
  shares sum to the total; Σ net = 0; simplified transfers settle everyone.
- **Budget lens**: the existing suite must still pass unchanged (defaults =
  old behaviour). New cases: a split I paid counts only my share, a split
  someone else paid moves no balance, a settlement isn't spending, and a
  distributed split spreads my share.
- **API**: non-members get 404; invite join and claim; idempotent retries;
  409 on a stale version; delete keeps my cash transaction.
- **End to end**: browser flows on web and the mobile web preview (create
  group → add by voice → settle up), then kane on devices.

## 12. Phases
1. **Core**: migrations 1–3, budget lens across services, groups, members,
   expenses (equal/exact/%/shares), balances, settle up, activity and
   comments, invites and claiming, sign-up question, Split screens on web and
   mobile, demo seed.
2. **Voice and agent**: `add_split` voice intent, agent tools, "Split this" on
   transactions, recurring group bills, search, CSV.
3. **Pro (flagged)**: receipt scan and items, currency conversion, group
   stats, splits on calls.
4. **Later**: notifications, offline add, UI languages, billing.

## 13. Open questions
- FX rate source for currency conversion (phase 3).
- Whether settlements create a cash transaction automatically for
  tracking users (the default here) or ask first.
