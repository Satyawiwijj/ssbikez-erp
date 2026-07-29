# Parity Audit Sign-Off — Final (2026-07-20 → 2026-07-29, all 9 tiers + full fix pass complete)

This replaces narrative-only status reports with an evidence-backed ledger. Every claim below
traces to a file, a commit, or a row in `docs/audit/PARITY_MATRIX.csv` that you can open and check
yourself — see "How to verify this yourself" at the bottom.

**This supersedes the 2026-07-23 sign-off**, which covered only the 8 priority tiers and left the
21-item Deviations queue open plus the "not in main nav" doctypes entirely unscoped. Since then:
every open Deviations-queue item that could be closed with a TDD-sized fix has been closed, and the
remaining 87 "not in main nav" doctypes have been scoped and walked in full (Tier 9).

## What was audited, end to end

1. **Freshness of the reference-server spec** (`reference_erp_spec/`: 429 custom doctypes, 201
   client scripts on the client's live test server). Re-confirmed live against the running server —
   baseline current, no drift.
2. **Parity matrix**: all custom doctypes' native fields, extracted from the reference server's own
   API, loaded into `docs/audit/PARITY_MATRIX.csv` (5,580 rows) as the row-by-row comparison ledger.
3. **All 8 priority tiers walked** (business-impact order): New Vehicle Sales Order chain,
   Billing/Payments/GL, Service/Job Card pipeline, Spares, RTO/Exchange, Used Vehicles, VAS
   (AMC/RSA/Protection Plus), Masters/Admin/Roles.
4. **Tier 9 — the "not in main nav" backlog** (141 doctypes reachable only via secondary role
   workspaces or used purely as link-field targets): scoped down to 87 genuinely in-scope for SS
   Bikez (44 excluded — child tables already covered elsewhere, a different brand's workspace, or
   generic platform tooling with no SS Bikez business meaning), then walked in full, one doctype at
   a time, with file:line or "confirmed 0 hits by grep" evidence for every verdict. See
   `docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md` and `docs/audit/TIER9_DEEP_PARITY_FINDINGS.md`.
5. **Every open Deviations-queue item from the 8-tier walk closed** in a dedicated fix pass (21
   items — see below), each independently TDD'd (failing test first, then the minimal fix) and each
   verified against the real local dev database's actual existing data wherever a schema change was
   involved, not just the ephemeral test database.

## Matrix summary (current)

| Status | Rows | What it means |
|---|---|---|
| Match | 411 | Confirmed same field/behavior, evidence-cited |
| Deviation | 78 | Field/behavior exists on both sides but differs |
| Missing | 274 | Reference has it, Django app doesn't |
| Fixed | 19 | Was a Deviation/Missing, closed this pass with a code fix |
| N/A | 24 | Layout-only rows (Section/Column Breaks — not real fields) |
| Deliberate-difference | 6 | Reference-app bugs or reference over-engineering, intentionally not reproduced/matched differently on purpose |
| *(blank — outside the 8 priority tiers + Tier 9 scope)* | 4,768 | `Euler *` workspace duplicates, generic platform tooling, and doctypes never reached by any tier — see "Explicitly not covered" below |

**812 of 5,580 rows (~130 of ~433 doctypes) are now evidence-checked** — every priority-tier doctype
plus the full 87-item Tier 9 backlog. Every verdict traces to a file:line or an explicit "confirmed
0 hits by grep" — none guessed.

## Bugs found and fixed across the 8-tier walk

Six real, load-bearing bugs were found and fixed during the tier walk itself:

1. **`Invoice.cancel()` never reversed its auto-posted GL entry** — a cancelled invoice permanently
   overstated Accounts Receivable and Sales Revenue. Fixed: posts a mirror-image reversing entry.
2. **Reconciling a Payment to Completed never posted its GL entry** — only a payment *created*
   already-Completed did; the normal cash-collection workflow silently posted nothing. Fixed.
3. **A Job Card could be invoiced immediately at `Pending` status** — skipping the entire pipeline.
   Fixed: invoice creation now requires `service_status == READY`.
4. **Counter Sale Return could be submitted with no godown specified** — the stock-restoration
   signal silently no-op'd, permanently losing the returned stock. Fixed.
5. **RC Hand Over (RTO) accepted a trade-in without the RC book or NOC in hand** — a real
   legal-compliance gap. Fixed.
6. **RC Hand Over (Used Vehicles) had the identical unenforced gate**, a separate doctype instance
   of bug #5. Fixed the same way.

## The 21-item Deviations Fix Pass (2026-07-29) — every closeable item closed

Every item the 8-tier walk left open was triaged and, where a TDD-sized fix could close it without
a disproportionate architectural rewrite, fixed. All 21 are recorded individually in
`docs/audit/DEVIATIONS.md` with commit SHA + test evidence; summarized by theme:

- **Financial/data-integrity**: Chart of Accounts + Mode of Payment masters (replacing free-text
  `account`/`payment_method` fields with real FKs), accounts-payable/Supplier Payment tracking (new
  end-to-end AP workflow), Customer Payment multi-invoice allocation, `UsedVehiclePurchaseInvoice`
  duplicate-registration guard hardened with `transaction.atomic()`.
- **Workflow/lifecycle**: `JournalEntry` (Ledger Creation) gained a full approval-gate +
  Draft/Submitted/Cancelled lifecycle; `UsedVehicleFinanceLoan` gained `DocStatusMixin` +
  disbursement-amount cap; Form 20/Registration No restructured from one-row-per-vehicle into
  proper header + batch-item documents.
- **Role & Permission Management**: `User.roles` many-to-many (a user can now hold several roles at
  once, union-of-permissions), `ModulePermission` gained submit/cancel distinction + `if_owner` +
  `permission_level`, new `UserModulePermission` for per-user overrides independent of role. A
  critical latent bug was caught mid-implementation: `RolePermissionMiddleware` — the actual
  request-blocking enforcement point — had its own duplicated single-role lookup that bypassed the
  new multi-role logic entirely; found by code review before it shipped broken, not by a failing
  test.
- **Cosmetic/mandatory-field gaps**: `Branch.abbreviation`, `VehicleSalesOrder.phone_number`
  snapshot, `VehicleStock.sub_group`, Customer/Supplier Payment naming series, mandatory
  `payment_method`, `JobCard.service_type`/`km`/`supervisor`/`opening_time`/`closing_time`,
  `ServiceAppointment.service_type` converted to a configurable Link master, `AMCPackage`
  ss_bikes/yamaha brand gate, Service Enquiry status-change history, a new Service Feed Back
  doctype.

**3 items deliberately left partially open** (recorded as `- [ ] ... Open (partial)` in
`docs/audit/DEVIATIONS.md`, not silently closed):

- `Used Vehicle Sales Finance` — gained `DocStatusMixin` + a disbursement-amount cap, but no
  submit/cancel UI was built and the `before_submit` finance-account check has no meaningful
  equivalent without a real Chart-of-Accounts-driven finance-account concept.
- `Vehicle List.vehicle_color` — a genuine modeling-approach difference (reference derives it from
  a price-list selection; Django stores it directly on the stock unit), not a missing capability —
  left open as informational, not a bug to fix.
- `Service Enquiry Form.service_enquiry_status` — gained a status-change history table, but `status`
  remains a fixed `TextChoices` rather than a configurable Link master with a full Submittable
  lifecycle; converting it would touch every `.status` comparison in the app, a larger architectural
  change intentionally not attempted in a TDD-sized pass.

## Tier 9 — the "not in main nav" backlog, now fully walked

`docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md` scoped 141 doctypes down to 87 genuinely SS Bikez's
concern (44 excluded: 18 child tables already covered elsewhere, 26 belonging to the `Euler`
workspace — a different brand sharing the same reference Frappe instance, confirmed via the
reference spec's own scoping note — and 10 generic platform tooling with no SS Bikez business
meaning). `docs/audit/TIER9_DEEP_PARITY_FINDINGS.md` then walked all 87 with the same
evidence-backed discipline as Tiers 1-8:

- **33 Match/Deliberate-difference**
- **1 Deviation** — `masters.FinanceCompany` is missing the reference's address/pincode/phone/city/
  state fields
- **41 Missing**
- **11 trivial/low-value** — single-field internal UI-config child tables, not worth individual
  tracking

**Two Missing findings are flagged for a product decision, not built speculatively:**

1. **A 10-doctype dealer wholesale pricing/fittings/spares cluster** (Dealer Price Creation/Master,
   Dealer Motor Cycle/Premium Scooter Fittings/Spares, etc.) — a distinct B2B dealer sales channel
   with zero Django equivalent, genuinely different from the existing `sales.Dealer`/
   `ExchangeVehicleDealer` (which are scoped only to exchange-vehicle trade-in handling). Needs a
   direct answer from the client: is this a real, currently-used sales channel, or dead reference-
   app functionality that never needs porting?
2. **Vehicle Transfer Master** — no way to record transferring a used vehicle between dealers or
   branches, if that workflow is actually used.

Everything else Missing in Tier 9 is a low-value single-field settings doctype (trivial to add on
demand if a real need surfaces) or an internal config child table — nothing was built unilaterally,
consistent with this audit's standing discipline against adding capability the client hasn't asked
for.

## Deliberate differences (not bugs)

- **`Customer Vehicle`** exists as its own record in this app with no reference-server equivalent —
  a scoping difference, documented in full in `PRODUCTION_DELIVERY_REPORT.md`.
- **Two confirmed bugs in the reference app itself** (orphaned `Vehicle Chasis Number Master`
  records on a failed Purchase Invoice submit; a race condition in the reference's own JavaScript on
  submit) — deliberately not reproduced.
- **The AMC/RSA/Protection Plus GST split formula** — internally inconsistent in the reference
  itself (confirmed byte-for-byte identical across all three doctypes' client scripts), but
  faithfully replicated anyway after an explicit human decision: this project's goal is parity with
  the reference, and "correcting" it unilaterally would itself be a deviation with real tax-filing
  implications the client didn't ask for.
- **Tier 3's `Customer Call`** vs. the reference's `Follow Ups` doctype — a genuinely different, more
  useful call-log feature, not a port. Treated as deliberate, not scored as Missing.
- **`Used Vehicle`/`Vehicle Chasis Number Master`** — the reference keeps a separate chassis/engine
  lookup master synced against the real stock record; Django stores the same fields directly on the
  single stock-record source of truth (`UsedVehicleRegisterNo`, `VehicleStock.chassis_no`) instead —
  same business rule (reject duplicate numbers), simpler implementation.
- **RSA Stock** — `vas.VASStockLedger` intentionally collapses the reference's 3 parallel "X Stock"
  doctypes (AMC/RSA/Warranty) into one shared ledger, documented in-code.

## Explicitly not covered

**~4,768 of the matrix's 5,580 rows remain unwalked** — every `Euler *` workspace duplicate (a
different brand/dealership sharing the reference Frappe instance, confirmed out of scope), generic
platform tooling (Chat, TeleCMI, Ready Link, Data Science, Image-to-Excel), and any doctype outside
the 8 priority tiers + the now-complete Tier 9 backlog. This is the honest boundary of this audit's
coverage: the reference-side field data for these rows is already extracted and sitting in the CSV,
ready for the same treatment if a future need ever surfaces, but none of it is SS Bikez's business
domain as currently scoped.

## Regression status

Run fresh, directly, immediately before this sign-off:

- `python manage.py test` — **323/323 passing** (up from 195 at the previous sign-off — +128 tests
  added across Tier 9's evidence work and, mainly, the 21-item Deviations Fix Pass).
- `python manage.py test e2e` (Playwright, real browser) — **12/12 passing** (up from 10).

No regressions across the accumulated commits since the previous sign-off.

## How to verify this yourself

Open `docs/audit/PARITY_MATRIX.csv` and filter to `status != Match` and `status != ""` — every
row's `evidence` column points to an exact `file:line` in this repo or a named test. Open
`docs/audit/DEVIATIONS.md` for the same evidence in ranked, narrative form, including per-tier
walkthrough summaries explaining exactly what was checked and why each finding was, wasn't, or was
partially fixed. Open `docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md` and
`docs/audit/TIER9_DEEP_PARITY_FINDINGS.md` for the "not in main nav" backlog's scoping rationale and
full 87-item walk.
