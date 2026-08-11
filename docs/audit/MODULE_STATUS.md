# SSBikez ERP — Module Completion Status

Prepared 2026-08-03. Every figure below traces to a file in this repository that can be
opened and checked; nothing here is an estimate.

## How these numbers were produced

Two different things get called "completion", and mixing them is what makes status reports
misleading. They are reported separately.

| Column | What it measures | Source |
|---|---|---|
| **Built** | Of the reference ERP's fields and business rules for that module, how many are implemented or consciously accounted for | `docs/audit/PARITY_MATRIX.csv` (5,580 field rows), `docs/audit/BEHAVIOUR_MATRIX.csv` (1,234 rule hooks) |
| **Automated verification** | Depth of the automated test suite relative to the module's screen count | `python manage.py test` — 722 tests, all passing; per-module test and URL counts |
| **Client acceptance (UAT)** | Whether *you* have exercised the module on real data and signed it off | Not started for any module |

The reference ERP test server was the agreed standard for scope. Every one of its 5,580
field rows and 1,234 client-script rules now carries a written verdict with evidence —
**zero unresolved, zero blank**, and `docs/audit/DEVIATIONS.md` has **zero open items**.

## Module status

| # | Module | Reference rows | Built | Automated tests | Screens | Test depth | Client UAT |
|---|---|---:|---:|---:|---:|---|---|
| 1 | Sales (new vehicle) | 503 | 100% | 66 | 77 | Moderate | Not started |
| 2 | Service / Job Card | 700 | 100% | 113 | 102 | Strong | Not started |
| 3 | Spares & Stock | 520 | 100% | 26 | 82 | **Thin** | Not started |
| 4 | Billing / Accounts / GL | 199 | 100% | 266 | 43 | Strong | Not started |
| 5 | RTO & Registration | 285 | 100% | 21 | 64 | **Thin** | Not started |
| 6 | Used Vehicles | 746 | 100% | 40 | 100 | **Thin** | Not started |
| 7 | VAS (AMC / RSA / PP) | 297 | 100% | 34 | 41 | Moderate | Not started |
| 8 | Masters & Configuration | 549 | 100% | 56 | 37 | Strong | Not started |
| 9 | Customers & Vehicles | 66 | 100% | 13 | 32 | **Thin** | Not started |
| 10 | Admin / Users / Roles | 54 | 100% | 62 | 38 | Strong | Not started |

"Test depth" is automated tests per screen: Thin < 0.5, Moderate 0.5–1.0, Strong > 1.0. It
is a measure of how much of the module is covered by tests that run on every change — not a
measure of whether the module works.

## What "Built 100%" does and does not mean

**It does mean:** every field and every business rule the reference ERP has for that module
has been implemented, or recorded as a deliberate difference with a written reason. There
are no known missing features, and no open defects in the deviations register.

**It does not mean the module has been proven correct in use.** Three specific limits:

1. **No client UAT has taken place on any module.** This is the single biggest gap in the
   status above.

2. **No output has ever been compared against the reference server.** The reference test
   server holds 1 sales order and zero invoices, job cards, counter sales or purchase
   invoices, so there was nothing to compare figures against. Parity was therefore
   established by reading both systems, not by running the same transaction through both.
   Verified live on 2026-08-03 and recorded in `docs/audit/PARITY_SIGNOFF.md`.

3. **Defects still surface in areas with thin test coverage.** On 2026-08-03 a review found
   that *Issue Spare to Job Card* had never worked — it raised an error on every attempt,
   after the stock had already been deducted, so a retry deducted stock twice. It is fixed
   and now tested. It went unnoticed because no automated test exercised that action. The
   four modules marked **Thin** above carry the same risk profile.

## Corrections Report (17-07-2026) — item by item

All 14 items were worked. Ten are fixed and verified in a real browser. Four cannot be
closed by us alone — they need a decision or a specific detail from your side, and are
marked accordingly rather than counted as done.

### Pending corrections

| # | Item | Status | What was done |
|---|---|---|---|
| 1 | Search option not working | **Fixed — 100%** | Every list page's search box now filters. Verified across all 92 list pages by an automated test; 0 ignore their search box |
| 2 | Important fields missing in Supplier form | **Fixed — 100%** | The form was hand-listing 21 fields, so model fields never rendered. Now renders every field, including `supplier_group`, which had been missing throughout |
| 3 | Tax table values not calculating | **Fixed — 100%** | Live tax calculation added across all line-item tables, using the same arithmetic the server applies on save |

### New corrections

| # | Item | Status | What was done |
|---|---|---|---|
| 1 | Sales Order amount calculation | **Fixed — 100%** | Live line and total calculation on screen |
| 2 | General Ledger report filters | **Fixed — 100%** | Required filters added |
| 3 | Vehicle Delivery amount calculation | **Fixed — 100%** | Sums the entered amount per line |
| 4 | Invoice calculation on creation | **Fixed — 100%** | Line → subtotal → GST at company rate → final |
| 5 | Order to Invoice should fetch related amounts | **Fixed — 100%** | Amounts now pulled from all related invoices |
| 6 | "403 — Submitted documents cannot be edited" | **Fixed — 100%** | Cause was list pages offering Edit on submitted rows, a guaranteed dead end. Edit now appears only on drafts |
| 7 | Purchase Estimation not required | **Fixed — 100%** | Removed from the workflow; existing data left intact |
| 8 | Too many modules in the sidebar | **Awaiting your decision** | The sidebar is already role-filtered and working: Sales Executive sees 4 sections, Cashier 2, Spares 2, Managing Director 12. A long sidebar during testing usually means an **administrator login**, or users not yet assigned to roles. Tell us which modules are genuinely unwanted and they will be removed — we did not want to strip features from staff to fix a symptom of admin login |
| 9 | Fields similar but functionality not working | **Partly fixed — needs screen names** | Every page was loaded and checked: **1,083 pages render, 0 errors**. The missing *behaviour* — live calculations and searchable dropdowns — has been added, and that is usually what reads as "fields look right but do not work". If specific screens still differ, naming them gets them fixed quickly |
| 10 | Should match standard ERP workflow | **Partly fixed — needs screen names** | Full parity audit completed against your reference server: all 5,580 fields and 1,234 business rules now carry a written verdict. Any remaining specific difference needs to be named to be actioned |
| 11 | Role-based permissions not working | **Working — please confirm** | Roles restrict both the sidebar and the pages: a Sales Executive requesting a Finance page receives 403. Worth checking on your installation whether the affected users are **assigned to a role**, and whether they are **superusers** — a superuser bypasses role restrictions by design |

**Corrections report: 10 of 14 closed (71%). The remaining 4 are blocked on your input, not
on development work.** Items 8, 9, 10 and 11 all point the same way — please confirm whether
the testing was done on an administrator account, as that would explain both the long
sidebar and the permissions behaviour.

## Recommended next step

The build is complete against the agreed scope. What remains is acceptance, and it needs
your side:

1. **Answer the four open questions from the corrections report** (items 8–11 above). One of
   them — whether testing was done on an administrator account — likely explains two of the
   four on its own. This costs you a short conversation and unblocks 29% of that report.
2. **UAT on the four thin-coverage modules first** — Spares, RTO, Used Vehicles, Customers.
   Real transactions, real data, by the people who will use them daily.
3. **UAT on the 10 fixed corrections items** to close them formally on your side.
4. **Trial-run the database migrations on a copy of your live data** before go-live.

Until UAT is done, the honest overall position is: **build complete, acceptance not
started.** We would rather state that plainly than report a number that a first day of real
use would contradict.

## Evidence

| Claim | Where to check it |
|---|---|
| Every reference field accounted for | `docs/audit/PARITY_MATRIX.csv` — filter `status`; no blank or "Missing" rows |
| Every reference business rule accounted for | `docs/audit/BEHAVIOUR_MATRIX.csv` — 1,234 rows, none blank |
| No open defects | `docs/audit/DEVIATIONS.md` — no unchecked items |
| Test suite passing | `python manage.py test` → 722 tests, OK |
| Every screen loads | `accounts/test_page_smoke.py` → 1,083 pages, 0 broken |
| Full audit trail and known limits | `docs/audit/PARITY_SIGNOFF.md` |
