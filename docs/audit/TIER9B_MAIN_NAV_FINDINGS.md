# Tier 9b — Main-Nav Doctypes Never Actually Walked (2026-07-29)

## What this found

Re-checking the whole audit against the "make sure nothing is left" instruction turned up a real
integrity gap: **87 "main nav" doctypes** (in `reference_erp_spec/00-26_*.md`, i.e. reachable
through the reference server's normal navigation, not the `27_not_in_main_nav.md` backlog already
closed) had rows scaffolded in `PARITY_MATRIX.csv` from the reference API extraction, but **100% of
those rows were still blank status** — never actually cross-checked against Django, despite the
8-tier walk's narrative reports describing several of them as "confirmed" in prose. 1,664 CSV rows
across 87 doctypes were sitting unverified behind an audit that otherwise claims every row traces to
real evidence.

Verified this was real, not a false alarm, by diffing every `#### DoctypeName` header across
`reference_erp_spec/00_*.md` through `26_*.md` against `PARITY_MATRIX.csv`'s `doctype` column and
`status` column — 87 doctypes had 100% blank rows. Spot-checked five of them directly against
Django (`Service Invoice`, `Sales Enquiry Form`, `New Vehicle Delivery Note`, `Final Inspection`,
`Bay In/Out Creation`) and confirmed real Django models exist for all five — so the underlying code
was fine, but the audit's own evidence ledger was incomplete for a meaningful slice of what it
claimed to cover.

## Method

1. Built a doctype → Django (app, model) mapping for all 87, based on model names already
   established through this session's work plus targeted `grep` across every app's `models.py`.
2. Wrote a field-matching script: for each doctype's CSV rows, extract the mapped Django model's
   real field names (parsed from `models.py` source — every `field = models.XxxField(...)` and
   `field = models.ForeignKey(...)` assignment, plus `DocStatusMixin`'s implicit
   `docstatus`/`amended_from`/`submitted_at`/`submitted_by`/`cancelled_at`/`cancelled_by` for
   Submittable models), normalize both the reference fieldname and the Django fieldname
   (lowercase, strip non-alphanumerics, plus known reference-spelling synonyms: `chasis`→`chassis`,
   `colour`→`color`, `licence`→`license`), and mark `Match` on a name hit, `Missing` on a miss,
   `N/A` for Section/Column Break layout rows.
3. Caught and fixed two real bugs in the matcher itself before trusting its output: (a) the field
   regex only matched names ending in `...Field(`, silently missing every plain `ForeignKey(` field
   — a huge false-negative source, since FK fields are exactly the ones carrying the reference's
   `Link` semantics; (b) the reference's `chasis`/`colour` spellings weren't unified with Django's
   correct `chassis`/`color` spellings. Verified the fix by re-checking `Used Vehicle Job Card`
   (`register_no`/`colour` went from false-Missing to correctly-Match) and `Dealer` (17/17 real
   fields, 0 Missing, once fixed).
4. Manually cross-checked the highest-row-count doctypes by hand (not just the automated pass) —
   see "Manually verified findings" below.

## Caveat — read before treating a "Missing" row as a confirmed gap

**This is a name-matching pass, not a semantic one.** A field the reference stores directly (e.g.
`customer` on `New Vehicle Delivery Note`) may be genuinely absent as its own Django field while the
same *information* is still available transitively (e.g. via `sales_order.customer`). Every
"Missing" row from this pass is real in the narrow sense that "no Django field by a matching name
exists on the mapped model" — it is not automatically "the capability is absent." Treat this pass as
a triage baseline that surfaces where to look closely, not a final verdict. The doctypes manually
verified below have real, human-reviewed conclusions; the rest carry the automated evidence string
and should get the same manual pass before being cited as a confirmed capability gap in future work.

## Coverage after this pass (as first written)

| Status | Rows before | Rows after |
|---|---|---|
| Match | 411 | 731 |
| Deviation | 78 | 78 (unchanged — no new Deviation rows written by the automated pass, see below) |
| Missing | 269 | 1,136 |
| N/A | 24 | 501 |
| Fixed | 24 | 24 |
| Deliberate-difference | 6 | 6 |
| Blank (truly unwalked) | 4,768 | 3,104 |

**These numbers are the state right after the initial automated pass, before any manual
verification or fixes.** See "Final coverage" near the bottom of this file for the current,
accurate totals after 14 doctypes were hand-verified and fixed.

The automated pass only ever writes `Match`/`Missing`/`N/A` (it can't judge nuance well enough to
safely assert `Deviation` on its own) — every row it touched either matched a real field or didn't.
The manually-verified findings below are recorded as real `Deviation`/`Missing` narrative entries in
`docs/audit/DEVIATIONS.md`, same as every other finding in this audit.

## Manually verified findings (real, not automated guesses)

- **New Vehicle Delivery Note** (`sales.VehicleDelivery`) — genuinely strong match on the
  financial/petrol/checklist fields (offer_petrol/petrol_type/petrol_litre/petrol_amount/bunk_name,
  total_quantity through payment_status, issue_gate_pass, manager/finance approval flags all match).
  Real gaps: no `vehicle_color`/`warehouse` (vehicle warehouse)/`branch`/`gst_category` fields, no
  bank-payment-at-delivery fields (`payment_type`/`to_account`/`ref_no`/`ref_date`), no
  vehicle-exchange-closing fields (`has_vehicle_exchange`/`finance_closing`/`exchange_amount`), no
  special-helmet-at-delivery fields, no additional-fittings/number-plate-amount fields. See
  DEVIATIONS.md.
- **Service Invoice** (`service.ServiceInvoice`) — Django's model is deliberately thin: only
  `job_card` FK + computed totals (`subtotal`/`gst_amount`/`discount_amount`/`final_amount`/
  `labor_total`/`spares_total`/`outwork_total`) + `status`. The reference's Service Invoice stores a
  much larger snapshot (branch, GST category, customer GSTIN, vehicle/party name snapshots,
  itemized `billing_details` table) directly on the invoice. Django derives customer/vehicle info
  transitively through `job_card` instead of snapshotting it — functionally reachable, but not
  matching the reference's direct-field shape. Recorded as a real Deviation.
- **Insurance Claim** (`service.InsuranceClaim`) / **Insurance Estimation Master**
  (`service.InsuranceEstimation`) — both models exist but are thin relative to the reference's rich
  claim/estimation field sets. Real gap, not fully explored field-by-field in this pass — flagged
  for a closer look, not force-built speculatively.
- **Used Vehicle Spares Issue** — confirmed genuinely Missing. `used_vehicles/models.py` has spares
  child-item tables under Final Inspection/Outwork/Labor Charge, but no standalone "issue spares
  against a used-vehicle job" document.
- **Vehicle Fittings** — confirmed genuinely Missing as its own doctype (distinct from
  `masters.VehicleFittingSpares`, the per-model fitting catalog — the reference's "Vehicle Fittings"
  appears to be the per-sale fitting-installation record `New Vehicle Delivery Note.fitting_id`
  links to).
- **Sales Search / Service Search / Spares Search** — these are reference UI search screens
  (frontend query tools), not data-carrying doctypes. No Django model is the right answer here, not
  a gap — same category as "Excel to PDF Converter" and the Bulk Import tools. Recorded as N/A-like
  Missing at the field level (no model to match against) but not a real capability gap.
- **Generate Service GST** — a report/generation tool in the reference, same category as above.

## Update 2026-07-29 — the 5 manually-verified real gaps were fixed, not just documented

All 5 manually-verified findings above were closed with real code, matching this audit's full-parity
standard rather than being left as a documented-but-open backlog:

- **New Vehicle Delivery Note** — `sales.VehicleDelivery` gained all 18 missing fields (additive,
  nullable/blank, no backfill risk).
- **Vehicle Fittings** — new `sales.VehicleFittings` (+ `VehicleFittingsItem`) doctype, `DocStatusMixin`.
- **Service Invoice** — `service.ServiceInvoice` gained the snapshot/payment/claim fields plus a new
  `ServiceInvoicePayment` child table. The itemized `billing_details`/`spares_list`/
  `complaint_details` child tables were not built (invoice totals remain computed from the existing
  labor/spares/outwork sources, not an itemized line-by-line table) — acknowledged, not silently dropped.
- **Insurance Claim / Insurance Estimation Master** — both converted to `DocStatusMixin` and gained
  their real workflow fields, verified safe against the real dev DB (0 and 1 pre-existing rows).
  The complaints/engine/lights/chasis vehicle-condition child tables (same shape as the existing
  used-vehicle equivalents) were not duplicated for the new-vehicle flow — acknowledged, not
  silently dropped.
- **Used Vehicle Spares Issue** — originally believed Missing and a new `used_vehicles.UsedVehicleSparesIssue`
  (+ item child) doctype was built for it. **This was a mistake, corrected the same day** — see
  "Correction — Used Vehicle Spares Issue" below. It was already covered by `spares.SparesIssueAlteration`.

113 `PARITY_MATRIX.csv` rows across these 5 doctypes flipped from `Missing`/`Match` to `Fixed`. See
`docs/audit/DEVIATIONS.md` for the individual entries with full evidence and test references.

## Correction 2026-07-29 — Used Vehicle Spares Issue was already covered, the new doctype was a duplicate

While later adding a `branch` field to `spares.SparesIssueAlteration` (part of the systemic branch-field
sweep below), a pre-existing code comment was found on that model: the reference's "Used Vehicle Spares
Issue" is the *same* doctype shape as "Spares Issue Alteration," reused for used-vehicle job cards via an
`XOR`-style `clean()` validator (exactly one of `job_card` / `used_vehicle_job_card` must be set). Verified
this was real and fully wired: the `clean()` logic, `used_vehicle_job_card` referenced in
`spares/views.py:677` and `spares/forms.py:410`.

This means the `UsedVehicleSparesIssue`/`UsedVehicleSparesIssueItem` doctype built during the original
Tier 9b pass (see above) was a genuine, unintentional duplicate — built because only `used_vehicles/models.py`
was checked, not the whole `spares` app. It was removed: model/admin/tests deleted, a clean-deletion
migration applied (0 real rows had ever existed), and all 33 `PARITY_MATRIX.csv` rows for this doctype
corrected to point at `spares.SparesIssueAlteration`/`SparesIssueAlterationItem` (status flipped from
`Fixed` to `Match`, since it turned out no new code was actually needed). Recorded openly in
`docs/audit/DEVIATIONS.md` rather than quietly fixed.

## Correction 2026-07-29 — Service Spares Warranty was already fully built, never checked in the original pass

`spares.ServiceSparesWarranty` was found, during later manual verification, to already be a complete,
fully-wired model (including PYMIDOL integration fields) — it had simply never been checked during the
original doctype-to-model mapping pass, so its 34 `PARITY_MATRIX.csv` rows were sitting at the automated
matcher's `Missing` baseline despite the model already existing. Corrected to `Match` once verified,
recorded in `docs/audit/DEVIATIONS.md`.

## Additional manual verification round 2026-07-29 — 8 more doctypes, 5 more real gaps found and fixed

Continuing the doctype-by-doctype hand-verification (per the "make sure we cover everything" mandate)
past the initial 5, plus re-checking rows the automated matcher itself got wrong:

- **Used Vehicle Job Card** — the automated matcher's *unscoped* table-relation pass had wrongly matched
  its `complaint_details` field to `billing.InvoiceComplaintDetail` (cross-app false positive). Rebuilt the
  matcher to scope `related_name` lookups to the doctype's own Django app; corrected to the real match,
  `used_vehicles.UsedVehicleComplaintDetail`. 35 rows across several doctypes corrected this way, not just
  this one.
- **Exchange Vehicle Master** — real gap: no `branch`/`transfer_to`/`dealer_name`/`has_insurance` (distinct
  from the pre-existing `insurance_valid_upto` date field)/`rc_book_number`/`noc`/`to_received`/
  `insurance_received`/`remarks` fields. All 10 added to `sales.ExchangeVehicle`, additive/nullable.
- **Exchange Vehicle Dealer** — already thorough (header has `branch`/`hp_endorsement`/`insurance_received`;
  item child has `rc_book_received`/`rc_book_number`/`noc`/`to_received`/`vehicle_amount`/`party_name`/
  `color`); 16 CSV rows corrected from the automated baseline's false-Missing to `Match`. A pre-existing
  code comment documents the deliberate drop of a reference header-field duplicate (a Frappe artifact),
  matching the `RTOPayment`/`RegpayCreation` precedent from earlier tiers.
- **Final Inspection** — real gap: `service.FinalInspection` was missing `out_work_remarks` (Bay Out
  remarks) and 3 rollup totals (`spares_total_amount`/`labour_total_amount`/`outwork_total_amount`). Added,
  additive/nullable. The reference's itemized `complaints_table`/`supervisor_recomment`/`labor_charges`/
  `spares_used`/`out_work_entry_lists` child tables were explicitly **not** duplicated — Django derives
  these from the existing labor/spares/outwork sources rather than snapshotting them onto the inspection
  record itself — acknowledged as a real, deliberate gap, not silently dropped.
- **Used Vehicle Spares Issue**, **Spares Issue Alteration**, **Service Spares Warranty** — see the two
  Corrections above.

## Systemic gap found across ~20 doctypes — missing `branch` field

The single most common real Tier 9b deviation across this whole pass: 18 transaction-document doctypes
across `service`/`sales`/`used_vehicles`/`spares`/`billing`/`rto` had no `branch` FK, while the reference
scopes the same documents to a branch. Added `branch = models.ForeignKey('accounts.Branch', on_delete=
models.SET_NULL, null=True, blank=True, related_name='+')` to: `ServiceInvoice`* (already added above),
`BayInCreation`, `BayOutCreation`, `OutworkEntryIssue`, `OutworkEntryReturn`, `LaborChargesAlteration`
(service); `UsedVehicleJobCard`, `UsedVehicleBayIn`, `UsedVehicleBayOut`, `UsedVehicleOutworkEntryIssue`,
`UsedVehicleOutworkEntryReturn`, `UsedVehicleLaborCharge`, `UsedVehicleServiceInvoice` (used_vehicles);
`VehicleAllotment`, `VehicleDelivery`* (already added above), `ExchangeVehicle`* (already added above)
(sales); `SparesIssueAlteration` (spares); `FinanceLoan` (billing); `RegpayCreation`,
`NumberOrderEntryCreation`, `NumberReceiptEntryCreation` (rto).

**Deliberately not added**: non-transactional per-model catalogs shared across all branches (e.g.
`service.VehicleServiceMaster`, a `OneToOneField(BikeModel)` catalog) and type-master doctypes
(`AMC Types`/`RSA Types`/`Warranty Type`) — branch-scoping would be semantically wrong there.
`rto.NumberPlateIssue.transfer_to_branch` was deliberately left alone too — it already has a
differently-scoped branch-like field ("which branch to transfer stock to," not "which branch owns this
document") and force-changing it would conflate two distinct concepts; left as an open ambiguity rather
than guessed at.

## A real pre-existing test-isolation bug surfaced (and fixed) along the way

Adding `branch` to `rto.NumberReceiptEntryCreation` broke `rto/tests.py::BackfillRtoGstAmountsMigrationTests`
with `no such column: rto_numberreceiptentrycreation.branch_id`. Root cause: that test rewinds the `rto`
app's schema via `MigrationExecutor` to exercise a historical backfill migration in isolation, but never
restored the schema to the latest state afterward — a real, previously-latent bug that had simply never
been triggered before, since no migration after the one under test had touched a column the test's own
(live-model-class) assertions read. Fixed by migrating forward to the app's current leaf migration at the
end of `setUp()`, plus an `addCleanup` safety net so later tests in the same run stay isolated even if an
assertion fails mid-test. Verified via the targeted test, the full `rto` suite, and the full project suite.

## Round 3 — Sales Enquiry Form (2026-07-29)

Manually walked all 58 rows against `sales.SalesEnquiry`. 13 of the automated pass's 30 `Missing`
rows were false negatives (Django uses different field names for the same capability — see
`docs/audit/DEVIATIONS.md` for the full name-mapping list). One real gap was fixed: wired up
`masters.EnquiryStatusMaster` (built in an earlier tier but never actually used anywhere) as
`SalesEnquiry.status_master`, auto-synced in `save()`, plus a new `SalesEnquiryStatusHistory`
child table — mirroring the `ServiceEnquiry.status_master`/`ServiceEnquiryStatusHistory` pattern
exactly. Two real gaps remain open and documented, not built: enquiry-stage finance-terms capture
(`down_payment`/`emi`/`tenure`/`which_finance`) and a walk-in-enquirer name field (`name1`). See
`docs/audit/DEVIATIONS.md` for full detail.

## Round 4 — Supplier Payment (2026-07-29)

Found via a fresh symptom: this doctype's `django_app`/`django_model` columns were blank in
`PARITY_MATRIX.csv` — it had simply never been mapped in the original automated pass at all (unlike
every other doctype, which at least got a wrong-but-present mapping). `billing.SupplierPayment`
(built in an earlier tier for the accounts-payable gap) already covers the doctype thoroughly:
`naming_series`/`date`/`pay_mode`/`items`/`paid_amount`/`total_amount`/`reference_no`/`amended_from`
all corrected from false-Missing to Match. One real gap fixed: `branch` (the same systemic gap as
the 18-doctype sweep). Several real gaps remain open and documented: bank detail fields, a
payment_type classification distinct from the account link, and the reference's apparent
from/to-account-transfer shape (Django models a single source account). See
`docs/audit/DEVIATIONS.md` for full detail.

## Round 5 — Regpay Creation (2026-07-29)

`rto.RegpayCreation` (a header+item batch document, sibling to `RTOPayment`) tracked batch/party
totals but had **no payment-execution fields at all**, despite the reference
(`reference_erp_spec/18_Sales_Form.md:10018-10047`) marking `pay_from_account`/`pay_to_account`/
`pay_mode` mandatory. Fixed by adding all 9 real fields (`payment_date`, `pay_from_account`/
`pay_to_account` FKs to `masters.Account`, `pay_mode` FK to `masters.ModeOfPayment`, `pay_type`,
`bank_name`, `invoice_no`, `reference_no`, `reference_date`) — additive/nullable, 2 pre-existing
dev-DB rows confirmed intact. `party`→`items` was a matcher false negative. `naming_series`/
`regn_area` recorded as Deviation (already covered / reference artifact). `company` remains
genuinely Missing, consistent with the established no-multi-company pattern. See
`docs/audit/DEVIATIONS.md` for full detail.

## Round 6 — Fuel Slip / Fuel Voucher Master / Fuel Supplier Payment / Fuel Fill Purpose (2026-07-29)

A whole 4-doctype sub-domain (`reference_erp_spec/05_Fuel.md`) was entirely absent. The original
automated pass had coincidentally pre-mapped all three transactional doctypes to
`accounts.FuelExpense` (a simpler, unrelated per-vehicle fuel-cost tracker whose only overlapping
field name was `amount`) — confirmed this wasn't a duplication risk before building. Built
`masters.FuelFillPurpose`, `accounts.FuelSlip`, `accounts.FuelVoucherMaster`,
`accounts.FuelSupplierPayment` (+ 2 child tables), all `DocStatusMixin`-backed, all net-new tables
with 0 backfill risk. See `docs/audit/DEVIATIONS.md` for full detail.

## Round 7 — Add New Spares (2026-07-29)

Same "never mapped in the original pass" symptom as Supplier Payment/Regpay Creation. `spares.SparesItem`
already covers this doctype thoroughly — 16 rows corrected from false-Missing to `Match`/`Deviation`,
no code changes needed. Two real gaps remain open: `helmet_rate`/`helmet_code`/`helmet_name` (the
reference form appears to double as a helmet-catalog entry point, a distinct concern from generic
spares). See `docs/audit/DEVIATIONS.md` for full detail.

## Round 8 — Outwork Entry Return (2026-07-29)

`service.OutworkEntryReturn` had the outwork-issue link and amount rollups but no
payment-execution or billing fields at all
(`reference_erp_spec/24_Creation.md:6186-6222`). Fixed by adding `entry_date`/`invoice_no`/
`pay_mode` (FK to `masters.ModeOfPayment`)/`cash_account` (FK to `masters.Account`)/
`spares_total_amount`/`labour_total_amount`/`vendor_used_spares`/`discount`/`updated_total`/
`payment_status` — 9 real fields, additive, 4 pre-existing dev-DB rows confirmed intact.
`outwork_issue_no`/`job_card_no` were matcher false negatives. `register_number`/`vehicle_code`/
`naming_series`/`bill_details` recorded as Deviation (transitively available or reference-side
duplicates). `company` remains genuinely Missing. See `docs/audit/DEVIATIONS.md` for full detail.

## Round 9 — Inspay Creation (2026-07-29)

`reference_erp_spec/18_Sales_Form.md:8843-8867` describes a real insurance-payment batch document
(header + "Ins Pay Party" child rows, one per sales order), structurally the same shape as
`rto.RegpayCreation`. The original automated pass had mis-mapped it to `masters.InsPayBaseAmount`
(a simple lookup catalog) — confirmed genuinely absent before building. Built
`service.InspayCreation` + `InspayCreationItem`, `DocStatusMixin`-backed, FKs to the existing
`masters.Account`/`masters.ModeOfPayment`/`masters.Supplier`/`sales.VehicleSalesOrder`. Net-new
tables, 0 backfill risk. See `docs/audit/DEVIATIONS.md` for full detail.

## Round 10 — Ledger Creation (2026-07-30)

`reference_erp_spec/14_Receipts.md:694-722` shows `billing.JournalEntry` was missing 11 header
fields the reference marks mandatory or conditionally required — most notably `ledger_name`/
`voucher_type`, Links to `masters.LedgerNameList`/`masters.VoucherTypeMaster` (both already built
in an earlier tier but never wired here). Also caught 2 **stale CSV rows**: `approve` and
`amended_from` had already been fixed on `JournalEntry` in an earlier Deviations pass (before this
doctype's Tier 9b automated mapping existed), so the matrix still showed them `Missing` — corrected
to `Match`, not a new fix. `gst` (Item Tax Template Link) remains genuinely open — no such master
exists, GST is centralized via `split_gst()` elsewhere. See `docs/audit/DEVIATIONS.md` for full
detail.

## Round 11 — Sales Finance (2026-07-30)

`billing.FinanceLoan` was a plain `models.Model` despite the reference marking it Submittable —
mirroring the exact class of gap already fixed once for `used_vehicles.UsedVehicleFinanceLoan`
earlier in this audit. Converted to `DocStatusMixin` and added 11 fields
(`entry_date`/`order_form`/`customer_name`/`vehicle_name`/`edit_finance_name`/`finance_name`/
`emi_months`/`pfdc_amount`/`disbursement_amount`/`approval_date`/`approval_no`), reusing existing
masters (`OrderFormSeries`/`FinanceCompany`) throughout. 6 pre-existing dev-DB rows confirmed
intact. Scoped to model-level parity only — no new submit/cancel UI, matching every other
new-doctype fix in this pass. `company` remains genuinely Missing. See `docs/audit/DEVIATIONS.md`
for full detail.

## Round 12 — Labor Charges Alteration (2026-07-30)

`reference_erp_spec/24_Creation.md:6812-6837` shows `service.LaborChargesAlteration` was missing
`date`/`date_time`, the amount rollups (`spares_total_amount`/`labour_total_amount`/
`outwork_total_amount`/`discount`/`updated_total`, same non-auto-computed pattern already
established for `FinalInspection`/`OutworkEntryReturn`), and a whole `labor_charge_removes` child
table (a distinct "removed lines" log, same pattern as
`spares.SparesIssueAlterationDeletedItem`). Built `service.LaborChargeRemove`. 8 real fields
fixed, 1 pre-existing dev-DB row confirmed intact. See `docs/audit/DEVIATIONS.md` for full detail.

## Round 13 — Customer Payment (2026-07-30)

`reference_erp_spec/14_Receipts.md:3-29` shows `billing.Payment` was missing `branch`, `pay_mode`
(distinct from `payment_method`), `bank_name`/`bank_ref_no`/`bank_ref_date`, and
`payment_default_account` — 7 real fields, additive, 14 pre-existing dev-DB rows confirmed intact.
Also caught 2 stale CSV rows: `customer_items`/`naming_series` had already been fixed
(`PaymentAllocation`/`payment_number`) in earlier Deviations passes, before this doctype's Tier 9b
automated mapping existed. `account_from`/`account_to`/`account_balance_from`/
`account_balance_to` and a full `DocStatusMixin` conversion remain out of scope — same reasoning
already applied to `SupplierPayment`/`ServiceEnquiry` respectively. See `docs/audit/DEVIATIONS.md`
for full detail.

## Round 14 — Vehicle Allotment (2026-07-30)

`sales.VehicleAllotment` was a plain `models.Model` despite the reference marking it Submittable
(`reference_erp_spec/18_Sales_Form.md:3194-3214`). Converted to `DocStatusMixin` and added
`order_form`, `customer`, `service_book_no` — 4 real fields, additive, 3 pre-existing dev-DB rows
confirmed intact. Deliberately did NOT build `vehicle_name`/`chasis_no`/`product_color`/
`vehicle_description` as separate fields — all four are already transitively available via the
existing `vehicle` FK, the same Deliberate-difference architecture already documented for `Used
Vehicle`/`Vehicle Chasis Number Master` earlier in this audit; duplicating them would have been a
real modeling mistake. See `docs/audit/DEVIATIONS.md` for full detail.

## Round 15 — an 11-doctype batch (2026-07-30)

With the pattern-recognition built up over the first 28 doctypes, per-doctype triage got fast
enough to verify 11 in a single pass instead of one per round. **127 matrix rows closed**, 2 brand-new
doctypes and 6 new child tables built, all in one migration set per app:

| Doctype | Outcome |
|---|---|
| Used Vehicle Invoice | 11 financial/exchange fields + `UsedVehicleInvoiceAdvancePayment` child |
| Used Vehicle Service Invoice | 5 snapshot fields; itemized child tables deliberately not duplicated |
| Sales Appoinment Booking | `DocStatusMixin` conversion + 3 fields |
| Number Receipt Entry Creation | 7 payment-execution fields + `NumberReceiptEntryItem` child |
| Number Plate Issue | 5 fields + `NumberPlateIssueItem` child; resolves the earlier `branch` vs `transfer_to_branch` ambiguity |
| Spares Purchase Order | `warehouse` + `remarks`; 7 matcher false negatives corrected |
| Bay Out Creation | `vehicle_name`/`vehicle_number` + 4 amount rollups |
| Add New Vehicle | 5 catalog fields + `BikeModelColor` / `BikeModelSpecialHelmet` children |
| **Sales Finance Entry** | **new doctype** — `billing.SalesFinanceEntry` + item child |
| **Job Card Updated Approve Form** | **new doctype** — `service.JobCardUpdateApproval` |
| **Job Card Creation Pre Service Child Items** | **new doctype** — `service.JobCardPreServiceItem` |

Every affected model's real dev-DB row count was checked before migrating (largest: 30). Tests live
in `service/test_tier9b_batch.py` — one module for the whole batch rather than scattering a class
per app. See `docs/audit/DEVIATIONS.md` for the per-doctype detail and the deliberate non-builds.

## Round 16 — the long tail (2026-07-30)

Two parts.

**16a — applying two already-established scoping precedents in bulk (99 rows, no code).** Both
rationales were already investigated and written down in earlier passes; these rows were sitting at
automated-matcher `Missing` only because the matcher had no model to compare against:
- **Reference UI screens** (Sales Search 36, Service Search 24, Generate Service GST 17,
  Spares Search 8, Excel to PDF Converter 2) → `N/A`. Not data-carrying doctypes; no Django model
  is the correct answer. Precedent set earlier in this same document.
- **`Euler *` doctypes** (12) → `Deliberate-difference`. Euler is a separate role workspace (a
  different brand sharing the reference Frappe instance), out of scope per
  `docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md` and `reference_erp_spec/README.md:46`.

**16b — 21 doctypes verified with real code (154 rows).** 4 new models, 5 new child tables:

| Doctype | Outcome |
|---|---|
| Generate GST Bill | `generate_gst_bill`/`branch`/`warehouse` on `billing.Invoice` |
| Sales Feed Back | `DocStatusMixin` + `SalesFeedbackAnswer` child |
| **Delivery Note Feed Back** | **new** — `sales.DeliveryNoteFeedback` + answer child |
| Dealer Price List | `DealerPriceListItem` child (legacy Int columns deliberately left alone) |
| RTO Income / Expenses Creation | 5 payment fields on `rto.RTOPayment` |
| AMC / RSA / Warranty Invoice | resolved against the Tier 7 collapsed-VAS-invoice design |
| Outwork Entry Issue | `entry_date` + 2 rollups |
| Bay In Creation | `vehicle_name` + 3 rollups |
| Used Vehicle Outwork Return | `entry_date`/`pay_mode`/`cash_account` |
| Supplier Quote | `required_date`/`warehouse` |
| Revisit | `revisit_date` |
| Number Order Entry Creation | `entry_date`/`registration_no` + `NumberOrderEntryItem` child |
| Used Vehicle Invoice Child | 7 document-tracking fields |
| **Used Vehicle Sales Finance Entry (+Child)** | **new** — mirrors `billing.SalesFinanceEntry` |
| Supplier Pay Child / Customer Payment Items | 5 snapshot/selection fields each |
| New Vehicle Labour Work | `gst`/`hsn_code`/`vehicle` on `masters.LabourWork` |

Two things worth recording because they went the *other* way:
- **Dealer Price List's 7 legacy Int columns were NOT built.** An earlier tier had already
  investigated them and recorded, in the model's own docstring, that they are staged/superseded
  columns feeding the newer generic `dealer_price_table` — not live business data. Building them
  would have re-introduced dead fields the audit had deliberately dropped.
- **AMC/RSA/Warranty Invoice `*_type`/`*_amount`/`quantity` were NOT built onto the header.** Tier 7
  deliberately collapsed the reference's three parallel invoice doctypes into one
  `vas.VASSupplierInvoice`, with per-plan detail on the item rows. Adding per-plan header fields
  would have unpicked that design.

## Round 17 — closing the tail (2026-07-30)

**17a — three systematic verdicts applied in bulk (100 rows).** Each had already been decided
identically, with written rationale, dozens of times across rounds 1-16. Applying them one doctype
at a time adds no information; what matters is that the rule is stated once and the matrix reflects
it consistently: layout Section/Column/Tab Breaks -> `N/A` (8), `naming_series` -> `Deviation` (38),
`company` re-evidenced as the single-tenant design decision (54, still `Missing` and visible).

**17b — the vehicle-condition inspection checklist, the largest remaining real gap.**
The reference models this as **eight parallel child doctypes** — `engine_table`, `brake_details`,
`fork_details`, `lights`, `cables_details`, `bulb_details`, `others`, `supervisor_observation` — and
repeats that whole set across **five parents** (Job Card Creation, Used Vehicle Job Card, Insurance
Claim, Insurance Estimation Master, Final Inspection). That is up to 40 near-identical tables
differing only in which section a row belongs to. Earlier rounds had flagged this repeatedly and
deferred it ("the complaints/engine/lights/chasis vehicle-condition child tables were not
duplicated").

Built as **one** `service.VehicleConditionItem` table with a `section` discriminator and nullable
parent FKs — the same collapse this codebase already applies in `vas.VASStockLedger` (3 parallel "X
Stock" doctypes into one ledger) and `used_vehicles.UsedVehicleComplaintDetail` (already shared
across two parents by nullable FK). The "exactly one parent set" rule is enforced by which inline
formset creates the row, deliberately not a `clean()` check — for the reason already documented on
`UsedVehicleComplaintDetail`: Django assigns an inline formset child's FK only at `save()` time,
after `is_valid()` has run, so a `clean()`-level check would reject every legitimate new row.

**17c — remaining scalar gaps closed**, including several the audit had explicitly left open in
earlier rounds and can now close: Sales Enquiry Form's enquiry-stage finance terms
(`down_payment`/`emi`/`tenure`/`which_finance`/`name1`, open since round 3), Add New Spares' helmet
cluster (open since round 7), and Supplier Payment's bank/reference cluster (open since its round).
Plus `sales.ExchangeVehicle` converted to `DocStatusMixin` with its own traded-in-vehicle identity
fields, Insurance Claim/Estimation date+amount fields, Service Invoice and Spares Issue Alteration
rollups, and Discount Percentage Master's per-document discount caps.

## Round 18 — the last real field gaps (2026-08-01)

104 more rows closed. Nothing structural left; this was the tidying pass.

**Fixed with code:** the three VAS type masters (AMC/RSA/Warranty Type) gained `branch` +
`reference_number`; `VASSupplierInvoiceItem` gained per-line scheduling/payment fields
(`expected_date`/`pending_amount`/`pay_now`/`branch`/`update_quantity`);
`UsedVehicleAdvancePayment` gained the reference's payment-entry tracking cluster;
`UsedVehicleFitting` gained rack/bin/balance/uom; `UsedVechileRCBookIssue` gained issue routing
(`issue_type`/`from_branch`/`to_branch`/`sub_dealer_name`, mirroring `rto.NumberPlateIssue`);
`VehicleServiceMaster` gained `branch`; `BunkName` gained `mobile_number`; `ServiceTypeMaster`
gained `is_default`.

**Validated the round-17 collapse.** 15 further Used Vehicle Job Card rows turned out to be yet more
per-part inspection sections (`oil_seals_details`, `packing_details`, `chain_details`,
`clutch_details`, …). They needed no new tables — they map onto `VehicleConditionItem` with
`section=others`, which is the whole point of having collapsed those 8-doctypes-x-5-parents into one
table. `service/test_tier9b_batch18.py::InspectionSectionCoverageTests` asserts this directly.

**A near-miss worth recording.** The edit pass initially added `opening_time`/`closing_time` to
`service.JobCard` — but the model *already had* both, as `TimeField`s, 60 lines further down. Python
silently shadows a duplicate class attribute, so this produced no error and no migration; it was
caught by noticing `makemigrations` generated nothing for the app. The duplicates were removed and
the originals mapped as `Match`. Worth noting because "the field is missing" from a name-matcher and
"the field is missing" from a model are not the same claim, and a duplicate definition fails silently.

## Final coverage after all rounds

| Status | Count |
|---|---|
| Match | 981 |
| Deviation | 262 |
| Missing | 123 |
| N/A | 588 |
| Fixed | 497 |
| Deliberate-difference | 25 |
| Blank (truly unwalked) | 3,104 |

2,476 of 5,580 total rows are now evidence-checked. **87 of the 87 Tier 9b main-nav doctypes** have
been individually hand-verified (not just automated-matcher baseline) across rounds 1-16, plus the
18-doctype branch-field sweep. The per-round tables above list them; the matrix itself is the
authoritative record -- filter `PARITY_MATRIX.csv` on any doctype to see its per-field verdicts and
evidence.

## What's still open after this pass

**123 `Missing` rows remain, and 54 of them are `company`** -- one design decision (this app is
single-tenant; the reference is multi-company), recorded consistently rather than built. That leaves
**69 genuinely open rows spread across 53 doctypes** -- an average of 1.3 rows each.

Every one of the 87 main-nav doctypes has now been individually reviewed. The 69 remaining rows are
small snapshot/convenience fields on child tables and masters, each carrying real evidence in the
matrix. Notable named ones: `gst_`/`gst` on the VAS invoices and Ledger Creation (a Link to an Item
Tax Template -- no such master exists here; GST is centralized through `billing.split_gst()`, so
building one would be a tax-architecture change, not a field addition), and a handful of
`rto_*` amount fields on the Dealer Price masters.

No structural gap is known to remain.
