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

## Coverage after this pass

| Status | Rows before | Rows after |
|---|---|---|
| Match | 411 | 731 |
| Deviation | 78 | 78 (unchanged — no new Deviation rows written by the automated pass, see below) |
| Missing | 269 | 1,136 |
| N/A | 24 | 501 |
| Fixed | 24 | 24 |
| Deliberate-difference | 6 | 6 |
| Blank (truly unwalked) | 4,768 | 3,104 |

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
- **Used Vehicle Spares Issue** — new `used_vehicles.UsedVehicleSparesIssue` (+ item child) doctype,
  `DocStatusMixin`.

113 `PARITY_MATRIX.csv` rows across these 5 doctypes flipped from `Missing`/`Match` to `Fixed`. See
`docs/audit/DEVIATIONS.md` for the individual entries with full evidence and test references.

## What's still open after this pass

The automated `Missing` rows for the other ~75 doctypes (excluding the 5 fixed above) are a real
triage baseline (grep-verified: "no field by this name exists"), not yet individually human-reviewed
for the "transitively available vs. genuinely absent" nuance the 5 fixed doctypes got. Given the
scale (1,664 rows total, ~1,470 remaining), this is the honest boundary of this pass — continuing
the same manual-verification discipline doctype-by-doctype on the remaining ~75 is the natural next
unit of work if this audit continues.
