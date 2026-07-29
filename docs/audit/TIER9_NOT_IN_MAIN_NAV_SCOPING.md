# Tier 9 — Scoping the 141 "Not in Main Nav" Doctypes (2026-07-29)

Continuation of the parity audit. `PARITY_SIGNOFF.md` left ~4,768 of 5,560 matrix rows (346 of 433 doctypes) unwalked, dominated by `reference_erp_spec/27_not_in_main_nav.md`'s 141 doctypes. Rather than walking all 141 blind, this pass first scoped which of them are actually SS Bikez's concern — `27_not_in_main_nav.md`'s own header says these are reached "via other role workspaces (Euler/SS Motors/etc), only used as a Link-field target, or unused/orphaned," which means a meaningful fraction may be legitimately out of scope, not gaps.

## Method

1. Extracted all 141 `#### ` doctype headers.
2. Removed 18 marked `(child table, already listed above)` in the source file — these aren't standalone doctypes, they're already accounted for wherever their parent doctype was walked.
3. Removed 26 `Euler *`-prefixed doctypes — confirmed via `reference_erp_spec/README.md`'s own scoping note: Euler is a separate role workspace (a different brand/dealership sharing the same Frappe instance), not SS Bikez. Every `Euler *` doctype is a same-shape duplicate of an already-covered SS Bikez doctype (Euler Job Card Creation, Euler Vehicle Allotment, Euler Water Wash Done, etc.) built for that other workspace — confirmed by name-matching against the 8 already-walked tiers, not assumed.
4. That leaves 97 candidates. Of those, 10 are generic platform tooling with no SS Bikez business meaning: `Chat Room`/`Chat Message`/`Chat Members Child` (a generic chat feature, no Django equivalent needed), `Data Science`, `Image to Excel Converter`, `Ready Link Call Log`/`Ready Link Setting` (a specific telephony integration, no evidence SS Bikez uses it), `TeleCMI Logs`/`TeleCMI Setting` (same, different telephony vendor), `Test` (literally named "Test").

## Result: 44 of 141 confidently out of scope, 87 genuinely need review

| Category | Count | Disposition |
|---|---|---|
| Child tables already covered under their parent | 18 | Not separate rows — no action |
| `Euler *` (different workspace/brand) | 26 | Out of scope for SS Bikez's Django app |
| Generic platform tooling (Chat/TeleCMI/Ready Link/etc.) | 10 | Out of scope — a business tool comparison, not a reference-parity gap |
| **Genuinely SS Bikez business doctypes, not yet walked** | **87** | **Needs the same evidence-backed walk as Tiers 1-8** |

This alone is a real finding: **the effective remaining scope is 87 doctypes, not 346** — the 346 count included every doctype outside the 8 priority tiers without this filtering.

## Spot-check: 3 doctypes walked this pass (sample, not the full 87)

- **Used Vehicle Chasis No Master** / **Used Vehicle Engine Number** — reference master lookup tables (chassis/engine number + status/color fields) used, per the reference's own client scripts, to pre-check for duplicate chassis/engine numbers before a Purchase Invoice save. Django achieves the identical business rule differently: `UsedVehicleRegisterNo` (already the single stock-record source of truth, `used_vehicles/models.py`) stores `chassis_no`/`engine_no` directly and is checked at Purchase Invoice submit time (`on_used_vehicle_purchased`, hardened today by the `transaction.atomic()` fix above) — no separate lookup master needed. Recorded as **Deliberate-difference**, not Missing: same business rule (reject a duplicate chassis/engine/registration number), different and arguably simpler implementation (one source of truth instead of a master table kept in sync with it).
- **Used Vehicle Complaint Detail** (child table) — reference fields `complaints`/`details`/`status`/`complaint_check_box`. Django's `UsedVehicleComplaintDetail` (`used_vehicles/models.py:1227`) has `details`/`status`/`complaint_check_box` matching exactly, plus `customer_complaint` as a proper `ForeignKey` to `masters.JobcardComplaintMaster` where the reference uses a free-text `Data` field — recorded as **Match** (functionally stronger: a Link enforces a controlled vocabulary the reference's free-text field doesn't).

## What's NOT done — honest boundary

The remaining 84 of the 87 in-scope doctypes (Manufacturing Company, Model Type, Register Number Master, Vehicle Type, the Dealer Price/Fittings/Spares cluster, the Job Card/Service feedback-question masters, GST/tax percentage masters, and the rest of `/tmp` candidate list below) have **not** been walked yet this pass. Several — the `Dealer Price *`/`Dealer * Fittings/Spares` cluster in particular — are ambiguous enough (is this SS Bikez's own wholesale-dealer pricing, or does it belong to the Euler/SS Motors workspace despite not having an `Euler` name prefix?) that they need the same "verified individually, not guessed" discipline the rest of this audit has held to, not a quick guess to inflate a coverage number.

**Recommendation:** treat the 87-doctype list as the real backlog (not 346), and continue it in dedicated batches the same way Tiers 1-8 were done — by business cluster (e.g. "Used Vehicle masters," "Dealer pricing," "Job Card/Service feedback masters," "GST/Tax percentage masters"), each producing its own Match/Deviation/Missing verdicts with file:line evidence before being marked walked.

## Full 87-item in-scope list (not yet walked, next session's backlog)

Add RSA Stock, All Chasis No List, Bank Draft Type Master, Charges Indirect Income, Chasis No Digit Master, Customer Address History, Customer Call Logs, Customer Mobile Numbers, Date Master, Dealer Master Child Table, Dealer Motor Cycle Fittings, Dealer Motor Cycle Spares, Dealer Others Child Table, Dealer Premium Scooter Fittings, Dealer Premium Scooter Spares, Dealer Price Child Datas, Dealer Price Creation, Dealer Price Creation Fields Status, Dealer Price Master, Dealer Scooter Spares, Delevery Note Feedback Question Master, Discount Item Price, Discount Price Master, Enquiry Status Master, Exchange Master Used Vehicle Names, Exchange Sales, Finance, Fitting Out Work, Form 20 Digit Master, Freight Tax Percentage, Group Creation Master, InsPay Base Amount, Insurance Tax, Job Card Creation Pre Service Topics, Job Card Parent Conditions, Jobcard Complaint Details Master, Jobcard Supervisor Observation Master, Labour Work Vehicle Child, Ledger Name List, Manufacturing Company, Material Transfer Details, Model Series Generate Form, Model Type, Normal Helmet Master, Opening Stock Vehicle Child, Order Form Series, Outwork Entry Issue Master, Post Paid Insurance Supplier Limit, RSA Creation, RSA Stock, RegPay Base Amount, Register Number Master, Relation, Sales Enquiry Feedback Days, Sales Feedback Question Master, Sales Invoice Bill Details, Sales Invoice Complaint Details, Sales Invoice Spares List, Sales Vehicle Charges Setting, Service Customer, Service Enquiry Form Create Before Days, Service Enquiry Status, Service Feedback Question Master, Shelf and Rack Details, Spares Profit Percentage, Spares Purchase order Used or Order Qty Days, Stock Ageing Master, Stock Liquidation Plan, Supplier Names Child, TCS Percentage, Used Vehicle Job Card Creation Pre Service Topics, Used Vehicle Master Child, Used Vehicle Master Settings, Used Vehicle Purchase Child, Used Vehicle Purchase Order, Used Vehicle Purchase Receipt, Vehicle Chasis Number Master, Vehicle Number Child, Vehicle Spares Master, Vehicle Transfer Master, Vehicle Type, Voucher Type Master, Workshop Voucher Creation.

(84 listed above; `Used Vehicle Chasis No Master`, `Used Vehicle Engine Number`, `Used Vehicle Complaint Detail` — the 3 spot-checked this pass — are excluded from this backlog list.)
