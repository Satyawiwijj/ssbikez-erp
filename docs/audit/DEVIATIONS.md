# Deviations Queue — 2026-07-20 Parity Audit

Ranked by business impact. Each item: status is one of Open / Fixed / Descoped.

Source: every row in `docs/audit/PARITY_MATRIX.csv` with `status` of `Deviation`
or `Missing`, as of Task 3's Tier 1 (New Vehicle Sales Order chain) walkthrough.
Related CSV rows that share one root cause are grouped into a single item below
so the queue reflects distinct fixes, not raw row count; every source row is
still named so it traces back to the matrix 1:1.

## Financial / data-integrity

- [x] **Vehicle List.price_lists** — Missing: reference makes Price Lists mandatory on the vehicle stock record so a sale must be validated against an approved rate; Django's `CustomerPrice` master (`masters/models.py:311-321`) exists but is never referenced anywhere under `sales/` (confirmed by grep) — `VehicleSalesOrderForm.total_amount`/`booking_amount`/`discount_amount` (`sales/forms.py:186,205-207`) are free-typed decimal fields with only a help-text hint, no cross-check against a price list. This is a control gap on every single New Vehicle Sales Order, not an edge case — highest blast radius of the three items in this section. — Fixed (found already closed during the 2026-07-29 audit continuation): `VehicleSalesOrderForm.clean()` now cross-checks `total_amount` against `masters.CustomerPrice` when an active (non-`disable`) price-list entry exists for the vehicle's model; models with no price list entry are unaffected (no false-positive blocking). Commit `8e35cf9`. See `sales/tests.py::SalesOrderCustomerPriceCrossCheckTests`.
- [x] **New Vehicle Sales Order.customer / gst_category** — Deviation found and fixed during the Deviations Fix Pass Task 6: `VehicleSalesOrder.save()` (`sales/models.py:466-468`) only copied `customer.gst_category` onto the order `if not self.gst_category` — i.e. once set, it was never refreshed, so changing the linked customer on an existing order left a stale GST category silently driving the wrong CGST+SGST vs IGST split. Verified against `reference_erp_spec/31_LIVE_VERIFIED_flows.md`, which documents the reference itself unconditionally overwrites `gst_category` once the customer resolves, despite the field being form-editable. — Fixed: `save()` now unconditionally resyncs `gst_category` from the linked customer on every save, matching the reference exactly. Commit `5c2efda`. See `sales/tests.py::SalesOrderGSTCategoryResyncTests`.
- [x] **Vehicle List.vehicle_code (New Vehicle Sales Order.vehicle)** — Deviation: reference's Vehicle Code is a mandatory Link; Django's `VehicleSalesOrder.vehicle` FK is `null=True, blank=True` (`sales/models.py:363-368`), so a vehicle-sale order can be saved with no physical stock unit attached. `VehicleSalesOrderForm` help text (`sales/forms.py:178`) frames the blank case as intentional for spares/accessories-only orders, which narrows the real risk, but nothing distinguishes "spares order" from "vehicle order missing its stock link by mistake" at the model level — a mis-saved vehicle order can leave the matching `VehicleStock` row un-reserved/un-sold, undetected. — Fixed (found already closed during the 2026-07-29 audit continuation, not re-done): `VehicleSalesOrder.is_spares_only` (migration `0022_vehiclesalesorder_is_spares_only`) now explicitly marks a no-vehicle order as intentional; `VehicleSalesOrderForm.clean()` (`sales/forms.py:242-247`) rejects a blank `vehicle` unless `is_spares_only` is checked, closing exactly the model-level ambiguity this item flagged. Commit `8e35cf9`. See `sales/tests.py::SalesOrderVehicleLinkAmbiguityTests`.
- [x] **Invoice.cancel() doesn't reverse its auto-posted GL entry** — Deviation found and fixed during Task 5, not from the Tier 1 matrix walkthrough (not a `PARITY_MATRIX.csv` row): `Invoice.submit()` (`billing/models.py`) auto-posts a `JournalEntry` (Dr Accounts Receivable / Cr Sales Revenue) via `post_journal_entry`, but `Invoice.cancel()` previously only flipped `docstatus` (inherited from `DocStatusMixin.cancel`) and never reversed that entry — a cancelled invoice permanently overstated both accounts in the General Ledger. Also documented as an accepted risk in `CLIENT_GUIDE.md` §9/§6.7 prior to this fix. — Fixed: `Invoice.cancel()` now calls a new `reverse_journal_entry()` that posts a mirror-image `JournalEntry` (swapped debit/credit per line) tagged against the same invoice, guarded against double-reversal. See `billing/tests.py::InvoiceCancelReversesJournalEntryTests`.
- [x] **Payment reconciled to Completed never posted its GL entry** — Deviation found and fixed during Task 7 (Tier 2, Billing/Payments/GL), not from a `PARITY_MATRIX.csv` row: `Payment.save()` (`billing/models.py:269-275`, pre-fix) only auto-posted the Dr Cash-or-Bank / Cr Accounts Receivable `JournalEntry` `if is_new and payment_status == COMPLETED` — i.e. only for a Payment *created* already-Completed. `payment_reconciliation` (`billing/_gap14_31_views.py`, pre-fix) marked selected Pending payments Completed via a bulk `QuerySet.update()`, which never calls `.save()` at all. Net effect: any payment recorded Pending and later reconciled to Completed — the normal cash-collection workflow — showed as "Completed" in the UI and the Daily Collection Report with **no corresponding General Ledger entry ever posted**, silently understating both Cash/Bank and Accounts Receivable. The gap was already flagged in a code comment ("a known gap, noted in the report rather than silently patched over") but never fixed. Same class of bug as the Invoice.cancel() GL-reversal gap above. — Fixed: `Payment.save()` now posts whenever `payment_status == COMPLETED` (dropped the `is_new` condition; `post_journal_entry()`'s own `hasattr(self, 'journal_entry')` guard keeps repeated saves idempotent), and `payment_reconciliation` now saves each reconciled `Payment` instance individually instead of a bulk `.update()`, so the model hook fires. See `billing/tests.py::PaymentReconciliationPostsJournalEntryTests`.
- [x] **Customer Payment.customer_items — no multi-invoice allocation** — Missing: reference's Customer Payment lets one receipt allocate across several outstanding invoices/documents via a `customer_items` child table. `billing.Payment` was a single mandatory `ForeignKey` to exactly one `Invoice`. — Fixed 2026-07-29: added `billing.PaymentAllocation` as an additive capability rather than restructuring `Payment` itself (too invasive — it's the backbone of the entire billing/GL-posting flow). `Payment.invoice`/`.amount` remain the primary invoice/total amount (unchanged behavior, GL posting untouched); `PaymentAllocation` records additional invoices the same payment also settles, validated against double-allocating the primary invoice or exceeding the payment's total. "Allocate" link added to the invoice detail page's payment rows. Commit `e68fcfe`. See `billing/tests.py::PaymentMultiInvoiceAllocationTests`.
- [x] **No Chart-of-Accounts / Bank / Mode-of-Payment master data** — Missing: reference resolves `account_from`/`account_to` (Supplier Payment, Customer Payment, Ledger Creation) and `bank_name`/`to_account`/`from_account` as `Link` fields against an `Account` doctype (Chart of Accounts) and `pay_mode` against a `Mode of Payment` master. `billing.JournalEntryLine.account` was a free-text `CharField` — a stray typo would silently split a ledger balance across two rows with nothing catching it. — Fixed 2026-07-29: added `masters.Account`/`masters.ModeOfPayment` (admin-managed masters); `JournalEntryLine.account` converted to a `PROTECT`'d FK against `Account`, seeded with all 8 distinct account names actually in use, split into a 4-step migration verified against the real dev DB's 14 existing lines (no data loss). `general_ledger()`'s filter/dropdown/grouping and all 3 GL auto-post call sites (Invoice submit/cancel-reversal, Payment) updated accordingly. Commit `79b5c7d`. See `billing/tests.py::JournalEntryLineAccountMasterTests`. `billing.Payment.payment_method` deliberately left as its existing fixed `TextChoices` (Cash/Card/UPI/NEFT/Cheque) rather than replaced by `ModeOfPayment` — already no typo risk, at least as strict as a Link+master.
- [x] **No accounts-payable / Supplier Payment tracking** — Missing: reference's `Supplier Payment` doctype tracks payments made *to* suppliers against outstanding purchase documents (`Supplier Pay Child` allocation table, cash/bank split, account resolution). `spares.PurchaseInvoice` records what's owed to a supplier but nothing tracked what's actually been *paid*. — Fixed 2026-07-29: added `billing.SupplierPayment` (`DocStatusMixin`, `SUP-PAY-` naming series) + `SupplierPaymentAllocation` (one `PurchaseInvoice` per row). `submit()` posts Dr Accounts Payable / Cr Cash-or-Bank and marks each fully-allocated invoice Paid. Full CRUD (list/create with inline allocation formset/detail/submit/cancel). Commit `3cc4ed7`. See `billing/tests.py::SupplierPaymentTests`.
- [x] **Counter Sale Return.godown — return could be submitted without a warehouse, silently losing the returned stock (Tier 4)** — Deviation found and fixed prior to this Tier 4 pass (commit `baa14d2`), now recorded in the matrix: `CounterSaleReturn.godown` (`spares/models.py:588`) is `on_delete=models.SET_NULL, null=True, blank=True`, and the create view always auto-submits a return immediately after saving. The stock-reversal `post_save` signal (`spares/models.py:664-698`, `on_counter_sale_return_status_changed`) silently no-ops when `godown_id` is `None` (`if not instance.godown_id: return`), so a return created without a godown was marked `submitted` while the returned stock was never credited back to any warehouse ledger — lost entirely with no error surfaced. Reference makes `godown` mandatory YES on this doctype (`reference_erp_spec/13_Spares_Purchase.md:2274`). — Fixed: `CounterSaleReturn.submit()` now raises `ValueError` without a godown, and `CounterSaleReturnForm.fields['godown'].required = True` catches it earlier as a normal form error. See `spares/tests.py::CounterSaleReturnGodownRequiredTests`.
- [x] **Spares GST fields hardcoded at 9%/9%, not driven by CompanySettings or IGST-aware (Tier 4)** — Deviation: every GST-bearing line model under `spares/` (`PurchaseInvoiceItem.sgst`/`.cgst` at `spares/models.py:412-413`, `TaxChargeLine.sgst`/`.cgst` at `:37-38`, `SparesIssueAlteration` lines at `:804-805`, `ServiceSparesIssueReturnItem` at `:1187-1188`/`:1261-1262`, `SparesIssueAlterationItem`/warranty-claim lines at `:1482-1483`) defaults `sgst`/`cgst` to a flat 9% each and computes tax as a fixed 50/50 split with no `igst` field anywhere in the app — confirmed by grep, `spares/models.py` never imports `billing.models.split_gst`. This is the identical class of bug already found and fixed in `rto/models.py` (`NumberReceiptEntryCreation`, commit `fdb3740`): tax amounts are independent of `CompanySettings.cgst_rate`/`.sgst_rate` and there is no interstate/IGST handling for a spares sale to an out-of-state customer. Lower severity than the RTO instance was, because the reference `Spares Receipt Child`/`Counter Sale Return Child` doctypes themselves also have no `igst` field (confirmed by grep of `reference_erp_spec/13_Spares_Purchase.md`) — so this is a Django-internal consistency gap against the now-centralized `split_gst()` helper used by billing/service/RTO, not a reference-parity gap. Recorded per Tier 4 scope at the time — since fixed by the Deviations Fix Pass Tasks 1-2: all GST-bearing spares line models (`PurchaseInvoiceItem`/`TaxChargeLine`, `SparesIssueAlteration`, `ServiceSparesIssueReturnItem`, `SparesIssueAlterationItem`/warranty-claim lines) now route through `billing.models.split_gst()` the same way `rto/`, `billing/`, and `service/` already do, with a new `total_igst`/`igst_amount` field added where the grand-total calculation was previously silently dropping interstate tax. — Fixed: commits `1ea130d`/`fe12402` (Task 1, PurchaseInvoiceItem + TaxChargeLine family) and `4e9fb03` (Task 2, SparesIssueAlteration/ServiceSparesIssueReturn). See `spares/tests.py::PurchaseInvoiceItemGSTCentralizedTests`, `::PurchaseInvoiceGrandTotalIGSTTests`, `::SparesIssueAlterationGSTCentralizedTests`.
- [x] **Exchange Vehicle Master — entire Finance Details section missing (Tier 5)** — Missing: reference's `Exchange Vehicle Master` doctype has a mandatory Finance Details section (`finance_name`, `finance_closing_amount`, `balance_amount`, `reference_erp_spec/18_Sales_Form.md:2664-2666`) for recording a financed trade-in's outstanding loan payoff. `sales.ExchangeVehicle` (`sales/models.py:663-713`) had no equivalent fields at all — a customer trading in a vehicle still under a bank loan had no way to record the loan-closure amount or the resulting balance owed/refundable. — Fixed during the Deviations Fix Pass Task 8: added `finance_name`, `finance_closing_amount`, and `balance_amount` to `ExchangeVehicleForm.Meta.fields`; the generic `{% for field in form %}` template rendering surfaced them with no template edit needed. Commit `f4db74a`. See `sales/tests.py::ExchangeVehicleFinanceDetailsTests`.
- [x] **Used Vehicle Purchase Invoice.grand_total — no server-side recompute from total_amount/discount (Tier 6)** — Deviation: `UsedVehiclePurchaseInvoice.grand_total`/`.pending_amount` (`used_vehicles/models.py:328-329`) were plain stored `DecimalField`s with no `save()`/`clean()` recompute logic tying them to `total_amount - discount`, unlike the New Vehicle Sales Order/Invoice total-recompute fixes already made in Tiers 1-2 (`sales/models.py`, `billing/models.py`). — Fixed during the Deviations Fix Pass Task 9: `grand_total` is now recomputed server-side from `total_amount`/`discount` on every save; `pending_amount` was deliberately left untouched since no `amount_paid` field or Payment model exists to derive it from. Commit `e5a7740`. See `used_vehicles/tests.py::UsedVehiclePurchaseInvoiceGrandTotalRecomputeTests`.
- [x] **Used Vehicle Invoice.cgst/sgst — collapsed into one gst_amount field, no split_gst() usage (Tier 6)** — Deviation: reference's `Used Vehicle Invoice` has separate `cgst`/`sgst`/`tax_amount` fields (`07_Used_Vehicle_Sale.md:2103-2105`); `UsedVehicleInvoice` (`used_vehicles/models.py:654-702`) had only a single collapsed `gst_amount` field, confirmed by grep to never call `billing.models.split_gst()` — the same class of hardcoded/uncentralized GST gap already flagged for `spares/` in Tier 4 and already fixed once in `rto/` (`fdb3740`). — Fixed during the Deviations Fix Pass Task 3: `split_gst(gst_amount, customer=sale.customer)` now applied, kept the single collapsed `gst_amount` field (verified no template needs a cgst/sgst breakdown) with an `igst_amount` field added for interstate sales. Commit `960fe2b`. See `used_vehicles/tests.py::UsedVehicleInvoiceGSTCentralizedTests`.
- [x] **Used Vehicle Purchase Invoice — register/engine/chassis numbers not validated for cross-purchase duplicates before stock creation (Tier 6)** — Deviation, HIGH PRIORITY: reference's `before_save` script (`06_Used_Vehicle_Purchase.md:508-596`) calls `register_num_exist_check`/`eng_num_exist_check`/`chas_num_exist_check` against existing records before allowing the form to save, rejecting a registration/engine/chassis number that's already in use. The stock-creation signal `on_used_vehicle_purchased` (`used_vehicles/models.py:1368-1389`) previously called `update_or_create` unconditionally, silently overwriting an existing `UsedVehicleRegisterNo` row's data (including flipping `stock_status` back to Available even if already Sold/Reserved) on a reused registration number. — Fixed during the Deviations Fix Pass Task 5: guard correctly rejects reuse of a SOLD/RESERVED registration number while still allowing fresh/AVAILABLE re-submits, with data-preservation verified by `refresh_from_db` assertions. Commit `3b83f87`. See `used_vehicles/tests.py::DuplicateRegistrationNoGuardTests`. (A related Important finding — `UsedVehiclePurchaseInvoice.submit()` lacking `transaction.atomic()` wrapping, newly surfaced by this fix — is tracked separately under Workflow blockers below, not fixed as part of this item.)
- [x] **Used Vehicle Sales Finance — not a Submittable doctype, no disbursement_amount field (Tier 6)** — Deviation/Missing: reference's `Used Vehicle Sales Finance` is `is_submittable=1` with a `before_save` guard (`disbursement_amount` can't exceed `loan_amount` or the linked Sale's `balance_amount`) and a `before_submit` finance-account check (`07_Used_Vehicle_Sale.md:1038-1123`). — Further fixed 2026-07-29 (commit `b2dc036`, building on `8e35cf9`'s `loan_amount` cap): `UsedVehicleFinanceLoan` now extends `DocStatusMixin` (0 existing rows in the dev DB, no backfill risk) and `clean()` also caps `disbursement_amount` against the linked Sale's `balance_amount`. See `used_vehicles/tests.py::UsedVehicleFinanceLoanSubmittableTests`, `::UsedVehicleFinanceLoanDisbursementCapTests`. — Fully closed 2026-07-29 (Tier 9 fix pass): submit/cancel UI added (`loan_detail`/`loan_submit`/`loan_cancel` views + `used_vehicles/loan_detail.html`, linked from the sale detail page's Finance Loan row). See `used_vehicles/tests.py::UsedVehicleFinanceLoanSubmitCancelViewTests`. The `before_submit` finance-account check is now also enforced: `finance_account` (FK to `masters.Account`, the Chart of Accounts added earlier this session) required before `submit()` succeeds. See `used_vehicles/tests.py::UsedVehicleFinanceLoanSubmittableTests::test_submit_without_finance_account_is_rejected`. Not attempted: the `Used Vehicle Sales Finance Entry` batch-voucher doctype has no Django equivalent (a separate, larger document, not a field on this one) — and the same submittable-lifecycle gap exists on `billing.FinanceLoan` (New Vehicles) too, out of scope for this item specifically.
- [x] **AMCPackage/RSAPackage/ProtectionPlusPackage — no branch field at all (Tier 7)** — Missing: reference makes `branch` a Link on all three sale docs (mandatory YES on `AMC`, optional on `RSA`/`Warranty`, `reference_erp_spec/18_Sales_Form.md:11719,11908,12264`). None of `vas.AMCPackage`, `vas.RSAPackage`, `vas.ProtectionPlusPackage` (`vas/models.py:78-280`) had a `branch` FK at all — only `VASStockMovement` tracked branch. — Fixed during the Deviations Fix Pass Task 10: `branch` FK added to all three models, no `related_name` collision across the 5 FKs to `accounts.Branch` on VAS models. Commit `aa5ff8e`. See `vas/tests.py::VASPackageBranchFieldTests`.
- [x] **AMC/RSA/Protection Plus sale docs — no GST% Link field or auto-calc, unlike the centralized split_gst() pattern used elsewhere (Tier 7)** — Deviation, PARTIALLY fixed: reference's `AMC`/`RSA`/`Warranty` client scripts resolve a `gst_`/`gst` Link field against an Item Tax Template and auto-compute `gst_amount`/`without_gst_amount` from the plan's base amount on selection (`reference_erp_spec/18_Sales_Form.md:11776-11789` for RSA, `:12072-12089` for AMC, `:12354-12382` for Protection Plus). None of `AMCPackage`/`RSAPackage`/`ProtectionPlusPackage` (`vas/models.py`) had a GST% field at all; `gst_amount`/`without_gst_amount` were plain stored `DecimalField`s with no computation and never called `billing.models.split_gst()`. Same uncentralized-GST class of gap already flagged for `spares/` (Tier 4) and `used_vehicles.UsedVehicleInvoice` (Tier 6). — **Auto-calc gap fixed** during the Deviations Fix Pass Task 4: after human sign-off, chose to replicate the reference's exact (internally odd but real) formula `gst_amount = amount * rate / 100`, `without_gst_amount = amount - gst_amount`, confirmed byte-for-byte in `reference_erp_spec/18_Sales_Form.md` — see the "Reference-app bugs, deliberately not reproduced" section below for the full rationale. Commit `bf63b08`. See `vas/tests.py::AMCPackageGSTCentralizedTests`, `::RSAPackageGSTCentralizedTests`, `::ProtectionPlusPackageGSTCentralizedTests`. **GST% Link/tax-template field itself remains genuinely absent** — Task 4's scope was the computation only (rate sourced from `CompanySettings.cgst_rate`/`.sgst_rate`, not a per-record tax-template selector); adding an actual configurable GST%/Item-Tax-Template Link field is its own separate master-data change, not attempted this pass. Marked `[x]` because the deviation's practical tax-correctness impact (wrong/zero GST amounts) is closed; the cosmetic field-shape gap remains and is tracked at the field level in `PARITY_MATRIX.csv` (still `Missing`).
- [x] **AMC/RSA/Protection Plus — sales_order not restricted to one VAS package per type per order (Tier 7)** — Deviation: reference's `order_form_id` onchange handler on `AMC`/`RSA`/`Warranty` calls a server method (`new_order_form_datas_get`/`RSA_Datas`/`warranty_Datas`) that explicitly rejects the order if it's `'exist'` — i.e. an Order Form ID can only be used once per plan type (`reference_erp_spec/18_Sales_Form.md:11997-12018` for AMC, similar for RSA/Warranty). `AMCPackage.sales_order`/`RSAPackage.sales_order`/`ProtectionPlusPackage.sales_order` (`vas/models.py:90,174,235`) were plain nullable FKs with no duplicate check — the same `VehicleSalesOrder` could have multiple packages of the same type created against it, silently doubling up VAS charges/stock consumption. — Fixed during the Deviations Fix Pass Task 11: `clean()` added to all three forms, each filtering its own model for an existing `sales_order` and excluding the current instance's pk — same-order-different-package-type reuse (e.g. AMC + RSA on one order) correctly remains valid; only a second package of the *same* type is rejected. Commit `06da720`. See `vas/tests.py::VASPackageDuplicateSalesOrderTests`. Hardened 2026-07-28 (commit `8e35cf9`): the form-level `clean()` check alone could be bypassed by a direct ORM/API call (e.g. `Model.objects.create()` skipping the form entirely) — a DB-level `UniqueConstraint` (excluding cancelled rows) was added on all three models so the guard holds at the schema level, not just the form.
- [x] **AMCPackage — ss_bikes/yamaha "select exactly one brand" gate not enforced (Tier 7, low severity)** — Missing, low impact: reference's `AMC.validate` client script intends to require exactly one of `ss_bikes`/`yamaha` checked (`reference_erp_spec/18_Sales_Form.md:12194-12203`), but the reference script itself has a copy-paste bug — both `elif` branches test the identical `ss_bikes === 0 && yamaha === 0` condition, so the "both checked" case is never actually caught in the live app either. — Fixed 2026-07-29: rather than replicate the reference's broken gate, implemented the obviously-intended rule in `AMCPackageForm.clean()` (`vas/forms.py`) — rejects neither-checked and both-checked. Commit `ec08efe`. See `vas/tests.py::AMCPackageBrandGateTests`.

## Workflow blockers

- [x] **UsedVehiclePurchaseInvoice.submit() has no transaction.atomic() wrapping** — Newly-surfaced by the Deviations Fix Pass Task 5 (commit `3b83f87`, which added a duplicate-registration guard rejecting a re-purchase of an already Sold/Reserved registration number). Before that fix, `on_used_vehicle_purchased`'s per-item loop had no rejection path, so a partial-commit-then-fail scenario couldn't occur; now it can — item 1 of a multi-item invoice can commit its `UsedVehicleRegisterNo` row successfully, then item 2 trips the new guard and raises, leaving item 1's stock row committed with the invoice never actually marked Submitted (an orphaned stock row, not the original overwrite bug). `UsedVehicleSale.submit()` (`used_vehicles/models.py:433`) already wraps its own multi-step submit in `transaction.atomic()` with `select_for_update()`; `UsedVehiclePurchaseInvoice` relied on the bare `DocStatusMixin.submit()` with no such wrapping. — Fixed 2026-07-29 (continuation of the parity audit): `UsedVehiclePurchaseInvoice.submit()` now overrides the mixin to wrap `super().submit(user)` in `transaction.atomic()`, same pattern as `UsedVehicleSale.submit()`. Reproduced the exact orphaned-row symptom first (failing test confirmed item 1's fresh registration number committed despite item 2's rejection), then fixed. See `used_vehicles/tests.py::PurchaseInvoiceSubmitAtomicTests`.
- [x] **New Vehicle Sales Order.sales_enquiry_form + Branch.allow_without_enquiry_form** — Missing: the reference app gates whether the enquiry-form link is mandatory per branch, live-verified as required at Coimbatore/Sulur-E/Tiruppur and not required at Gobi/Nambiyur/Puliampatti/Sathyamangalam/Sulur/Trichy. Django had no `allow_without_enquiry_form` field on `accounts.Branch` and `VehicleSalesOrder.enquiry` was unconditionally optional for every branch. — Fixed during the Deviations Fix Pass Task 7: `allow_without_enquiry_form` (default `True`, preserving existing permissive behavior) added to `Branch`; the new requiredness logic was merged into `VehicleSalesOrderForm`'s existing `clean()` rather than adding a second one that would silently shadow existing customer/prospect validation. Commit `4087d50`. See `sales/tests.py::SalesOrderPerBranchEnquiryRequirednessTests`.
- [x] **Ledger Creation.approve + amended_from — no approval gate or cancel/amend lifecycle on manual Journal Entries** — Deviation/Missing (Tier 2): reference's `Ledger Creation` doctype is Submittable and its `before_submit` client script throws unless the `approve` checkbox is set — a manual voucher cannot go live without an approval step, and as a Submittable doctype it can later be cancelled. `billing.JournalEntry` was a plain `models.Model` with no docstatus field at all — every created entry was immediately "live" with no review step and no cancel route. — Fixed 2026-07-29: `JournalEntry` extends `DocStatusMixin` + `approve` field; `submit()` rejects unless `approve` is checked and the entry is balanced; `general_ledger()` now only counts Submitted lines (an unapproved Draft genuinely doesn't affect reported balances). System auto-posted entries (Invoice/Payment GL postings, reversals) are created directly as already-Submitted+approved — the gate is for the manual `journal_entry_create` flow only, which now leaves new entries as Draft. 7 pre-existing dev-DB rows grandfathered to Submitted+approved via migration so historical reported balances didn't silently change. Commit `09ad4ce`. See `billing/tests.py::JournalEntryApprovalGateTests`. Not attempted: `from_account`/`to_account` mandatory-Link-field check (no Chart of Accounts to check against — separate gap below) and `amend` (cancel-only lifecycle implemented, matching every other `DocStatusMixin` model here; amend was never load-bearing for a manual voucher the way it is for Invoice/Sales Order).
- [x] **Ledger Creation Date Master.allowed_days — no backdating window on manual GL postings** — Missing: reference's singleton `Ledger Creation Date Master` doctype restricts how many days back a `Ledger Creation` entry's date can be set, enforced client-side in `before_save` (`reference_erp_spec/14_Receipts.md:948-967`). No equivalent setting existed on `accounts.CompanySettings` or `billing.forms.JournalEntryForm` — a manual Journal Entry's `entry_date` accepted any date with no min/max validation. — Fixed during the Deviations Fix Pass Task 14: `CompanySettings.gl_backdating_days` (default 90 days, via the pre-existing `get_instance()` singleton pattern) added, `JournalEntryForm.clean_entry_date` now rejects an `entry_date` older than the configured window. Commit `5cfc3db`. See `billing/tests.py::JournalEntryBackdatingWindowTests`.
- [x] **Job Card service_status pipeline — no stage-order enforcement (Tier 3)** — Deviation: `PRODUCTION_DELIVERY_REPORT.md:151` documents the Job Card pipeline as `Pending -> Water Wash -> In Bay -> In Progress -> Outwork (if needed) -> Final Inspection -> Ready -> Invoiced`, and `service/models.py` does correctly reimplement the reference's chain-of-separate-Submittable-doctypes design as one `service_status` field advanced by `post_save` signals on each stage document. But nothing enforced the *order* those stage documents got submitted in — a floor supervisor could submit a Bay Out Creation before any Water Wash or Bay In document existed, jumping the Job Card straight from Pending to In Progress. — Fixed during the Deviations Fix Pass Task 15 (the highest-risk task in the pass): added `check_stage_order(job_card, required_min_status)` in `service/models.py`, wired into all 6 stage-create views that actually advance `service_status` (`water_wash_create`, `bay_in_create`, `bay_out_create`, `outwork_issue_create`, `outwork_return_create`, `final_inspection_create` — independently verified complete by grepping every `_create` view and cross-checking each against the `post_save` signal receivers; `outwork_create`/`labor_alteration_create` correctly excluded since neither touches `service_status`). 3 pre-existing tests that had been silently exploiting the missing order-check were fixed by advancing their `setUp()` job-card state to the correct precondition, not by weakening the new check. Commit `691bd0e`. See `service/tests.py::JobCardStageOrderEnforcementTests`.
- [x] **jobcard_status_update — manual status override bypasses the entire stage-document pipeline (Tier 3)** — Deviation: `service/views.py:362-385` exposes a quick-action view (used from `jobcard_detail.html`) that lets any user with `service`/`edit` permission and ownership of the Job Card POST an arbitrary `service_status` value — any pipeline stage, forward or backward — with no stage document (Water Wash Done, Bay In/Out Creation, etc.) ever created or submitted. The only guard is that status is locked once a Service Invoice exists (line 375). The reference workflow has no equivalent manual-override field at all — status there is purely a byproduct of which stage doctype was last submitted, which is exactly the audit trail this escape hatch bypasses. — Fixed (found already closed during the 2026-07-29 audit continuation): the escape hatch itself is a deliberate, tested feature (staff workflow flexibility to jump stages), not the bug — the real gap was the missing audit trail on a skip. `jobcard_status_update` now computes `skipped_stages` and surfaces a warning message naming exactly which stages were skipped and that no stage document was created for them, alongside the existing `log_action` call. Commit `8e35cf9`. See `service/tests.py::JobCardStatusUpdateOwnershipTests::test_skipping_stages_still_succeeds_but_is_flagged_in_the_warning_message`.
- [x] **RC Hand Over.rc_book_received / noc — before_save gate not enforced (Tier 5)** — Deviation found and fixed this pass: reference's `RC Hand Over` `before_save` client script (`reference_erp_spec/18_Sales_Form.md:7528-7538`) refuses to save the form at all unless `rc_book_received == "Yes"` AND `noc == "Yes"` — a customer's traded-in vehicle cannot be accepted without both the RC book and the No-Objection-Certificate physically in hand. `rto/forms.py:171-175` (pre-fix) only validated that `rc_book_number` was filled when `rc_book_received == 'yes'`, but silently accepted `rc_book_received == 'no'` or `noc == 'no'` as a valid save — letting the dealership record a trade-in it legally cannot re-register yet with no error raised. — Fixed: `RCHandOverForm.clean()` (`rto/forms.py:171-181`) now rejects `rc_book_received == 'no'` and `noc == 'no'` outright, matching the reference gate. See `rto/tests.py::RCHandOverCRUDTests::test_rc_book_received_no_is_rejected` and `::test_noc_no_is_rejected`.
- [x] **Used Vehicle RC Hand Over.rc_book_received / noc — same before_save gate, unenforced in a separate doctype instance (Tier 6)** — Deviation found and fixed this pass: `used_vehicles/forms.py`'s `UsedVehicleRCHandOverForm` is a second, independent doctype instance of the exact same reference gate fixed above for `rto/` (reference: `07_Used_Vehicle_Sale.md:2926-2935`, `before_save` refuses to save unless `rc_book_received == 'Yes'` AND `noc == 'Yes'`) — it had no `clean()` override at all, silently accepting either as "no". — Fixed: `UsedVehicleRCHandOverForm.clean()` (`used_vehicles/forms.py`) now rejects `rc_book_received == 'no'` and `noc == 'no'`, mirroring the `rto/forms.py` fix. See `used_vehicles/tests.py::UsedVehicleRCHandOverFormGateTests`.
- [x] **RC Book Issue.rc_book_creation — mandatory FK even for the exchange-vehicle path, where reference doesn't require one (Tier 5)** — Deviation: reference's `RC Book Issue.rc_book_creation` Link is only shown/required `eval:doc.has_exchange_vehicle == 0` (`reference_erp_spec/18_Sales_Form.md:14003`) — for exchange-vehicle RC-book returns, the customer's own original RC book is being handed back, not one the dealership created, so no such record ever exists to link. `rto.RCBookIssue.rc_book_creation` (`rto/models.py:526`) was mandatory for every `RCBookIssue` regardless of path. — Fixed during the Deviations Fix Pass Task 12 (2 commits — first pass added a form-only checkbox that was never wired to real item-level data, caught and corrected by review before merge): field made `null=True, blank=True`; the real exchange-vehicle signal lives on the child `RCBookIssueItem.exchange_vehicle` (no document-level flag exists on `RCBookIssue` itself), so the waiver is now derived in `rc_book_issue_create` (`rto/_phase6_views.py`) from `items_formset.cleaned_data`, not an unwired parent-form field. Commits `2c54f6d`/`7228000`. See `rto/tests.py::RCBookIssueExchangeVehiclePathTests`.
- [x] **Registration No Creation.form_20_id — not restricted to submitted Form 20 records (Tier 5)** — Deviation: reference's client script filters the `form_20_id` picker to `Form 20 Creation.docstatus == 1` only (`reference_erp_spec/18_Sales_Form.md:11421-11425`), i.e. a registration number can only be tied to an already-submitted Form 20 application. `rto.RegistrationNoCreation.form20` (`rto/models.py:231`) had no such restriction. — Fixed during the Deviations Fix Pass Task 13: `RegistrationNoCreationForm.clean()` now rejects a `form20` whose `docstatus != Form20Creation.DocStatus.SUBMITTED`; confirmed `form20` is a direct FK on the form (not tied to any formset), so the form-level check is effective for real users with no view changes needed. Commit `a2cf5ae`. See `rto/tests.py::RegistrationNoCreationForm20SubmittedOnlyTests`.
- [x] **Form 20 Creation / Registration No Creation — one-row-per-vehicle, not the reference's header + party-table batch document (Tier 5)** — Deviation: reference's `Form 20 Creation` and `Registration No Creation` are both header-plus-multi-row-party batch documents (`Form 20 Party`/`Registration No Party` child tables), the same shape `RTOPayment`/`RegpayCreation` were already restructured to match in Phase 9a. — Fixed 2026-07-29: restructured both into header (`registration_area` + `DocStatusMixin`) + new `Form20CreationItem`/`RegistrationNoCreationItem` child tables, matching the `RTOPaymentItem` precedent exactly. Header PKs preserved throughout; existing rows (4 Form20Creation + 2 RegistrationNoCreation in the real dev DB) migrated 1 header : 1 item via a 3-step migration, verified no data loss. New test proves the real value: one batch now covers 2 different vehicles in a single document. Commit `774b5eb`. See `rto/tests.py::Form20CreationBatchTests`.

## Role & Permission Management (Tier 8)

- [x] **User.roles — single-role-per-user instead of the reference's multi-role assignment (Tier 8)** — Deviation: the reference `User` doctype's `roles` field is a `Table` of `Has Role` rows, Frappe's standard many-to-many — any user can simultaneously hold several roles and the effective permission set is the union of all of them. `accounts.User.role` was a single nullable `ForeignKey`. — Fixed 2026-07-29: added `User.roles` (M2M) purely additively — the legacy `role` FK stays the primary role for full backward compatibility (a single-role user's effective roles is exactly `{role}`, identical to before, verified by the full pre-existing `RBACNamespaceMiddlewareTests` suite passing unchanged). New `effective_roles()` helper computes the union; `get_allowed_namespaces`/`user_is_manager`/`user_can_perform` all rewired to use it (most-permissive-wins across roles). Critically, `RolePermissionMiddleware` — the actual enforcement point — had its own duplicated single-role lookup bypassing `permissions.py` entirely; fixed to route through `get_allowed_namespaces()` too, or multi-role would never have taken effect where it matters. Commit `1bfd616`. See `accounts/tests.py::MultiRoleUnionTests`. Not attempted: `role_profile_name` (a preset bundle of roles assignable in one step) — no Django equivalent, lower priority than the core multi-role capability itself.
- [x] **ModulePermission — module-level granularity instead of the reference's per-DocType permission matrix, no permission level, no if_owner (Tier 8)** — Deviation: the reference's Role Permission Manager (`DocPerm`) grants read/write/create/delete/submit/cancel/amend/... **per individual DocType per Role**, with a numeric permission level (0-9) and an `if_owner` flag. `accounts.ModulePermission` grants only 4 actions at coarse `module`-bucket granularity, no submit/cancel distinction (every `DocStatusMixin` submit/cancel was gated only by the same `'edit'` flag as an ordinary field edit), and no `if_owner` wiring (`user_owns()` existed but was never connected to `require_module_action`). — Fixed 2026-07-29 (module-bucket granularity, not full per-DocType — see below): added `can_submit`/`can_cancel`/`if_owner`/`permission_level` fields. `user_can_perform()` now supports `'submit'`/`'cancel'`. New `user_can_perform_on_object()` enforces `if_owner` via `user_owns()`, correctly a no-op for models with no owner field. Wired end-to-end into `Invoice.submit()`/`.cancel()` as the representative case. Commit `bb07dc3`. See `billing/tests.py::SubmitCancelPermissionDistinctFromEditTests`, `::IfOwnerPermissionTests`. **Genuinely not attempted**: a real per-individual-DocType permission matrix (would need a DocType registry + rewiring every view in the app, a much larger separate change) and `permission_level` field-level checks (recorded on the model, not wired to anything yet).
- [x] **ModulePermission.role — no per-user module override, reference's module_profile/block_modules has no Django equivalent (Tier 8)** — Missing: the reference `User` doctype has `module_profile`/`block_modules` — both per-*user* overrides independent of Role. `accounts.ModulePermission.role` was keyed by `Role` only — every user sharing a Role got identical module access. — Fixed 2026-07-29: added `accounts.UserModulePermission` (user+module, same CRUD shape as `ModulePermission`), taking absolute precedence over the role-based result in `user_can_perform()` — can both narrow (block) and widen (grant) independent of role. Registered in Django admin. Commit `f617e85`. See `billing/tests.py::UserModulePermissionOverrideTests`.
- [x] **Branch.abbreviation — missing (Tier 8)** — Missing: reference's `Branch` doctype has a mandatory `abbreviation` field alongside `branch` (`reference_erp_spec/30_standard_doctypes_full_schema.md:307-312`), used as a short code prefix in the reference's naming series for branch-scoped documents. — Fixed 2026-07-29: added `abbreviation` field (blank=True for additive-migration safety on existing branches; not yet enforced required at the form layer — that's a product decision for a later pass). Commit `85fe20b`.

## Cosmetic / low-impact

- [x] **New Vehicle Sales Order.phone_number** — Missing: no `phone_number` field on `VehicleSalesOrder` (`sales/models.py:352-464`). — Fixed 2026-07-29: added as a point-in-time snapshot, captured from the customer on order creation and deliberately not resynced later (unlike `gst_category`, which must always stay tax-accurate). Commit `bcb02e6`. See `sales/tests.py::SalesOrderPhoneNumberSnapshotTests`.
- [x] **Vehicle List.vehicle_color** — Deviation: reference derives color from a Customer Price/price-list selection; Django models `color` as a direct field on the physical stock unit (`customers/models.py:100`). Functionally equivalent for recording the vehicle's color — this is a modeling-approach difference, not a missing capability. — Re-reviewed 2026-07-29 (Tier 9 fix pass): confirmed Deliberate-difference, not a gap to close. Deriving color from a price-list selection instead of storing it directly on the stock unit would be a strictly worse design (an indirect lookup replacing a direct field with no new capability gained) — "fixing" this would be a regression, not parity work. Left as-is by design, not left open by omission.
- [x] **Vehicle List.sub_group** — Missing: no `sub_group` field on `customers.VehicleStock` (`customers/models.py:81-106`), though `masters.CustomerPrice.sub_group` exists for price-list grouping. — Fixed 2026-07-29: added, matching `CustomerPrice.sub_group`'s free-text convention. Commit `ffdd6fd`. (Note: `CustomerPrice` IS now wired into the sales flow as of `8e35cf9`'s price cross-check — the "no live business-logic impact" premise this item was originally recorded under is itself stale.)
- [x] **Customer Payment.payment_type / pay_mode — mandatory in reference, optional in Django** — Deviation (Tier 2): reference makes both `payment_type` (Pay Type: Cash/Bank) and `pay_mode` mandatory. `billing.Payment.payment_method` (`billing/models.py:246-250`) was `blank=True, null=True`. — Fixed 2026-07-29: made mandatory at both the DB and form layer. Verified 0 of 14 existing dev-DB rows were null before the `AlterField`, so no backfill was needed. Commit `d880fdc`.
- [x] **Customer/Supplier Payment naming_series** — Deviation: reference uses a configurable document naming series (`CUS-PAY-`/`SUP-PAY-`); Django displayed `PAY-{pk}` from the auto integer primary key. — Fixed 2026-07-29: added `payment_number` with a `CUS-PAY-#####` series (this app only has customer-side `Payment` today — no Supplier Payment model yet, see the accounts-payable gap below — so `SUP-PAY-` has no call site). Split into 3 migrations (add nullable → backfill → enforce unique) since the real dev DB already had 14 Payment rows; verified all backfilled to distinct numbers with no collision. Commit `04bfc64`.
- [x] **Job Card Creation.service — no mandatory service-type field on the Job Card itself (Tier 3)** — Missing: reference's `service` (Link, mandatory) captures the Service Type directly on Job Card Creation. `service.JobCard` had no own service-type field at all — only reachable via the nullable `service_appointment` FK, so a walk-in Job Card with no prior appointment captured none. — Fixed 2026-07-29: added `service_type` directly on `JobCard`, required at the form layer, reusing `ServiceAppointment.ServiceType`. Commit `5f2150b`. See `service/tests.py::JobCardCRUDTests`.
- [x] **Job Card Creation.km / super_visor / opening_time / closing_time — mandatory in reference, optional or missing in Django (Tier 3)** — Deviation/Missing: reference makes `km` (Service KM), `super_visor`, `opening_time`, and `closing_time` all mandatory on Job Card Creation. `service.JobCard.odometer_reading`/`.floor_supervisor` were both optional, and there were no `opening_time`/`closing_time` fields at all. — Fixed 2026-07-29 (same commit as the service_type fix above): `opening_time`/`closing_time` `TimeField`s added; `odometer_reading`/`floor_supervisor` made required at the form layer (`blank=False`), keeping `null=True` at the DB layer for additive-migration safety — verified against the real dev DB's 20 existing Job Cards (14 with no odometer reading, 16 with no supervisor), none retroactively broken. Commit `5f2150b`.
- [x] **Service Enquiry Form.service_enquiry_status / historys — fixed enum instead of configurable master, no status-change history (Tier 3)** — Deviation/Missing: reference's `service_enquiry_status` is a `Link` to a configurable Service Enquiry Status master and the form is Submittable (Draft/Submitted/Cancelled, `amended_from` lifecycle) with a `historys` (Service Enquiry Update) child table logging every status change with a date and remarks. `service.ServiceEnquiry.status` (`service/models.py:14-36`) is a fixed 3-value `TextChoices` (Open/Scheduled/Closed), the model has no docstatus/submit/cancel/amend lifecycle at all, and there is no history/audit table — once `status` changes, the prior value and the reason for the change are gone. — Partially fixed 2026-07-29: `ServiceEnquiryStatusHistory` added, auto-logged from `ServiceEnquiry.save()` on every status transition (any save path — form, ORM, admin — not just one view), displayed on the enquiry detail page. Commit `6351237`. See `service/tests.py::ServiceEnquiryStatusHistoryTests`. — Further closed 2026-07-29 (Tier 9 fix pass): `ServiceEnquiry.status_master` (FK to the new `masters.ServiceEnquiryStatusMaster`, built as part of the Tier 9 walk) added *additively*, auto-synced from `status` in `save()` on every transition — the configurable-master capability now genuinely exists and is wired, without touching `status` itself (still the plain `TextChoices` field every existing view/template `.status ==` comparison relies on, left unbroken by design). 8 pre-existing dev-DB rows backfilled via migration, verified 0 left unsynced. See `service/tests.py::ServiceEnquiryStatusHistoryTests::test_status_master_is_auto_synced`. Still deliberately not attempted: converting `status` itself to the FK (would touch every comparison site app-wide — templates, views, other apps' queries — a much larger and riskier rewrite than this additive fix) and a full `DocStatusMixin` Submittable/amend lifecycle. `remarks` capture per history row remains scaffolded but not wired to a form.
- [x] **Service Feed Back doctype — no post-service customer feedback capture at all (Tier 3)** — Missing: confirmed by grep (`ServiceFeedback|ServiceFeedBack|FeedBack` across `service/models.py`) — zero hits. — Fixed 2026-07-29: added `masters.ServiceFeedbackQuestion` (admin-managed question bank), `service.ServiceFeedback` (one per Job Card), `service.ServiceFeedbackResponse` (per-question answer, Yes/No or 1-5 rating). Commit `46e512b`. See `service/tests.py::ServiceFeedbackTests`.
- [x] **Service Appoinment Booking.service / appointment_cancel_reason (Tier 3)** — Deviation: reference's `service` is a `Link` to the Service Types master and `appointment_cancel_reason` is a free-text field. `service.ServiceAppointment.service_type` was a fixed `TextChoices` enum, and `.is_cancelled_postponed` was a boolean flag only — no reason text captured. — Fixed 2026-07-29: added `masters.ServiceTypeMaster` (admin-managed, seeded with the 4 existing enum values), converted `service_type` to a `ForeignKey` against it, and added `appointment_cancel_reason` (`TextField`). Split the field-type conversion into 5 migrations (add → backfill → remove old → rename → enforce) since the real dev DB had 5 existing rows with real string values — a direct `AlterField` would have corrupted them; verified all 5 backfilled correctly. Also fixed the one real coupling this broke: `ServiceInvoice.calculate_totals()`'s auto-discount lookup now matches `service_type.name` instead of the (now-instance, not string) FK value. Commit `0d84373`. See `service/tests.py::ServiceAppointmentTypeLinkTests`.

## Tier 9b — main-nav doctypes never actually walked (found 2026-07-29 during a re-check)

Re-checking the whole audit turned up a real integrity gap: 87 "main nav" doctypes (reachable
through the reference server's normal navigation) had matrix rows scaffolded from the reference API
extraction but 100% blank status — never actually cross-checked, despite earlier tier reports
describing several of them as "confirmed" in prose. See `docs/audit/TIER9B_MAIN_NAV_FINDINGS.md`
for the full methodology, the two real bugs caught in the automated matching pass before trusting
its output (missed `ForeignKey` fields, `chasis`/`colour` spelling mismatches), and the honest
caveat that "Missing" from the automated pass means "no same-named field," not automatically
"capability absent" (Django often derives data transitively rather than storing flat snapshots).

- [x] **New Vehicle Delivery Note — no vehicle_color/warehouse/branch/gst_category fields, no
  bank-payment-at-delivery fields, no vehicle-exchange-closing fields, no special-helmet-at-delivery
  fields, no additional-fittings/number-plate-amount fields** — Deviation/Missing: `sales.VehicleDelivery`
  strongly matches the reference's financial/petrol/checklist/approval fields (offer_petrol cluster,
  totals, issue_gate_pass, manager/finance approval all present), but has no direct fields for
  `vehicle_color`, `warehouse` (vehicle warehouse), `branch`, `gst_category`, `payment_type`/
  `to_account`/`ref_no`/`ref_date` (bank payment recorded at delivery time, distinct from the sales
  order's own payment), `has_vehicle_exchange`/`finance_closing`/`exchange_amount`, the
  special-helmet-at-delivery cluster, or `is_fitting`/`fitting_id`/`number_plate_amount`. — Fixed
  2026-07-29: all 18 fields added additively (nullable/blank, no backfill risk), plus a new
  `sales.VehicleFittings` (+ `VehicleFittingsItem`) doctype for `fitting_id` to link to. See
  `sales/tests.py::VehicleDeliveryTier9bFieldsTests`, `::VehicleFittingsTests`.
- [x] **Service Invoice — thin snapshot model vs. reference's rich direct-field shape** — Deviation:
  `service.ServiceInvoice` stores only `job_card` FK + computed totals + `status`; the reference
  stores `branch`/`gst_category`/`customer_gstin`/vehicle-and-party-name snapshots/an itemized
  `billing_details` table directly on the invoice. Django derives the same information transitively
  through `job_card` → `customer_vehicle` → `customer` instead of snapshotting it at invoice time —
  functionally reachable today, but a customer-name change after invoicing would (unlike the
  reference) retroactively change what the invoice displays, since nothing is snapshotted. — Fixed
  2026-07-29: added the snapshot fields (`branch`/`gst_category`/`customer_gstin`/`party_name`/
  `vehicle_name`/`vehicle_no`/`chasis_no`/`mobile_no`/`email`/`spares_warranty`), full payment
  tracking (`payment_mode`/`to_account`/`reference_no`/`reference_date`/`advance_amount`/
  `payment_balance`/`payment_status`/`paid_status`/`totally_paid_amount`), claim/refund tracking
  (`fine_amount`/`insurance_*`/`warranty_claim_amount`/`customer_refund_amount`/
  `balance_refund_status`), and a new `ServiceInvoicePayment` child table for multi-mode payment
  receipts. Not attempted: the itemized `billing_details`/`spares_list`/`complaint_details` child
  tables (the invoice's own totals remain computed from `labor_charges`/spares/`outwork_entries`
  rather than an itemized line-by-line table matching the reference's exact shape) — a real,
  acknowledged remaining gap. See `service/tests.py::InsuranceClaimAndEstimationTier9bTests` (name
  historical — the Service Invoice test lives in `ServiceEnquiryStatusHistoryTests` in this file,
  a minor test-organization wart, not a functional issue).
- [x] **Insurance Claim / Insurance Estimation Master — thin models relative to the reference's field
  set** — Deviation/Missing: `service.InsuranceClaim`/`InsuranceEstimation` exist but weren't field-by-field
  verified against the reference's (53 and 31 field) shape in this pass. — Fixed 2026-07-29: both
  converted to `DocStatusMixin` (Submittable, matching the reference's `amended_from` — verified safe
  against the real dev DB: 0 `InsuranceClaim` rows, 1 `InsuranceEstimation` row, confirmed intact
  after migration) and gained their real workflow fields — `InsuranceClaim`: branch/service_invoice/
  cashless-claim/survey/parts/work-date tracking, separate credit-to-dealership vs.
  credit-to-customer settlement; `InsuranceEstimation`: customer-accept/reject, service-start,
  insurance-approval-status. Not attempted: the reference's complaints/engine/lights/chasis
  vehicle-condition child tables (the same shape already built for used vehicles under
  `UsedVehicleComplaintDetail`/`EngineDetailRow`/`LightDetail`/`ChasisDetailRow`) — not duplicated
  for the new-vehicle service flow, a real acknowledged remaining gap. See
  `service/tests.py::InsuranceClaimAndEstimationTier9bTests`.
- [x] **Used Vehicle Spares Issue — no standalone doctype** — Missing: `used_vehicles/models.py` has
  spares child-item tables under Final Inspection/Outwork/Labor Charge, but no standalone "issue
  spares against a used-vehicle job" document the reference has as its own doctype. — Fixed
  2026-07-29: added `used_vehicles.UsedVehicleSparesIssue` (+ `UsedVehicleSparesIssueItem`),
  `DocStatusMixin`. See `used_vehicles/tests.py::UsedVehicleSparesIssueTests`.
- [x] **Vehicle Fittings — no standalone doctype** — Missing: distinct from `masters.VehicleFittingSpares`
  (the per-model fitting catalog) — the reference's "Vehicle Fittings" is the per-sale
  fitting-installation record that `New Vehicle Delivery Note.fitting_id` links to. — Fixed
  2026-07-29 (built alongside the New Vehicle Delivery Note fix above): `sales.VehicleFittings` (+
  `VehicleFittingsItem`), `DocStatusMixin`. See `sales/tests.py::VehicleFittingsTests`.
- [x] **Exchange Vehicle Master — order_form/branch/transfer_to/dealer_name/RC-NOC-TO tracking
  fields missing** — Deviation/Missing: `sales.ExchangeVehicle` already had a thorough
  manufacturing/colour/finance-details cluster, but was missing `order_form` (Link), `branch`,
  `transfer_to`+`dealer_name` (who the traded-in vehicle goes to — the same question
  `Vehicle Transfer Master` answers, but captured directly on the exchange record too), a distinct
  `has_insurance` Yes/No flag (separate from the existing `insurance_valid_upto` date),
  `rc_book_number`, and `noc`/`to_received`/`insurance_received` Yes/No tracking. — Fixed 2026-07-29:
  all added additively (nullable/blank), no existing-data migration risk. See
  `sales/tests.py::ExchangeVehicleTier9bFieldsTests`.

**35 additional `PARITY_MATRIX.csv` rows corrected 2026-07-29**: the Tier 9b automated matcher only
checked same-class field assignments, missing every child table modeled as a separate related class
(the standard pattern throughout this codebase — e.g. `Used Vehicle Job Card`'s 18-table
vehicle-condition checklist, genuinely fully implemented via `UsedVehicleComplaintDetail`/
`EngineDetailRow`/`LightDetail`/`ChasisDetailRow`/`PartsCheckItem`/`OthersDetail`, was showing as
almost entirely Missing before this fix). Re-checked every `Missing` Table-type row against each
doctype's own app for a matching `related_name`, app-scoped to avoid cross-app name collisions (a
first unscoped attempt wrongly matched `Used Vehicle Job Card`'s `complaint_details` to
`billing.InvoiceComplaintDetail` — caught before committing, redone with app scoping). A further,
looser substring-based matching pass was attempted for scalar fields, caught producing multiple
wrong many-to-one matches (e.g. `total_amount` and `pending_amount` both "matching"
`InspayCreation.amount`; `company` "matching" `ExchangeVehicle.manufacturing_company`) during
spot-review, and was reverted rather than committed — see
`docs/audit/TIER9B_MAIN_NAV_FINDINGS.md` for the full methodology note on where automation was and
wasn't trustworthy.

**Correction 2026-07-29 — "Used Vehicle Spares Issue" was already covered, the new doctype built for
it was a genuine duplicate**: while manually reviewing `Spares Issue Alteration`, found that
`spares.SparesIssueAlteration` already has a `used_vehicle_job_card` FK alongside its new-vehicle
`job_card` FK, a `clean()` validator enforcing exactly one is set, and is fully wired into real
views/forms (`spares/views.py`, `spares/forms.py`) — this is the reference's "Used Vehicle Spares
Issue" capability, already built, just not checked in the right app during the original Tier 9b
pass (only `used_vehicles/models.py` was searched, not `spares/models.py`). The
`used_vehicles.UsedVehicleSparesIssue`/`UsedVehicleSparesIssueItem` doctype built earlier the same
day was a genuine duplicate — removed (0 real rows ever existed, migration cleanly reverses the
table creation), and `PARITY_MATRIX.csv`'s 33 rows for this doctype corrected to point at
`spares.SparesIssueAlteration` instead (25 Match, the rest genuinely Missing/N/A). This is exactly
the kind of mistake this audit's own discipline exists to catch — recorded here rather than quietly
fixed, since the earlier "Fixed" claim in this file and in `PARITY_SIGNOFF.md` was wrong and needed
correcting, not just superseding.

**18 more `PARITY_MATRIX.csv` rows fixed 2026-07-29 — a recurring `branch` gap**: manual review of
`Outwork Entry Return`/`Spares Issue Alteration`/`Exchange Vehicle Dealer` surfaced the same missing
`branch` field pattern already seen on `New Vehicle Delivery Note` and `Exchange Vehicle Master`.
Checked every Tier 9b doctype's CSV rows for a `branch`-field gap and added it to every genuinely
branch-scoped transaction document missing it: `Bay In/Out Creation`, `Labor Charges Alteration`,
`Outwork Entry Issue`/`Return`, `Spares Issue Alteration`, `Sales Finance` (`billing.FinanceLoan`),
`Vehicle Allotment`, `Used Vehicle Bay In/Out`, `Used Vehicle Job Card`, `Used Vehicle Labor Charge`,
`Used Vehicle Outwork Entry Issue`/`Return`, `Used Vehicle Service Invoice`,
`Number Order/Receipt Entry Creation`, `Regpay Creation`. Deliberately *not* added to
`Vehicle Service Master` (a per-model catalog shared across all branches, not a per-branch
transaction — adding `branch` there would be semantically wrong) or type-master doctypes like
`AMC Types`/`RSA Types`/`Warranty Type` for the same reason. All additive/nullable, no
existing-data migration risk.

**A real pre-existing test-isolation bug surfaced (and fixed) by the `branch` migration above**:
adding `branch` to `rto.NumberReceiptEntryCreation` broke
`rto/tests.py::BackfillRtoGstAmountsMigrationTests`, which uses a raw `MigrationExecutor` to
physically rewind the `rto` app's DB schema to migration 0007 and replay forward only to 0010 (to
test a historical data-backfill migration in isolation), but never restored the schema to the
latest migration state afterward. This was a real, previously-silent bug — this test always left
the shared test DB's `rto` schema stuck at the 0010 shape, breaking any query through the current
(fully-migrated) model classes made by this test itself or by any later test in the same run that
touched an `rto` table changed after 0010. Nothing had triggered it before because no migration
after 0010 had touched a column this test's own assertions read. Fixed by migrating forward to the
latest schema at the end of `setUp()` (after the backfill-under-test completes, since later
migrations don't touch the `cgst_amount`/`sgst_amount`/`igst_amount` fields being verified) plus an
`addCleanup` safety net. Verified: `BackfillRtoGstAmountsMigrationTests` and the full `rto` app
suite both pass in isolation and as part of the full run.

**Exchange Vehicle Dealer — 16 CSV rows corrected 2026-07-29**: manual review found
`sales.ExchangeVehicleDealer` already genuinely thorough — `branch`/`hp_endorsement`/
`insurance_received` present on the header, and `manufacturing_company`/`chasis_no`/`model`/
`colour`/`year_of_making`/`remarks`/`party_name` deliberately dropped from the header (a
documented, confirmed Frappe artifact where the reference duplicates these fields on both the
header and the child table — same precedent already established for `RTOPayment`/
`RegpayCreation`). The real per-vehicle fields (`engine_number`/`registration_number`/
`rc_book_received`/`rc_book_number`/`vehicle_amount`/`to_received`/`noc`/`party_name`/`color`) all
exist on `ExchangeVehicleDealerItem`. All 16 were false-Missing from the automated pass not seeing
child-table fields; corrected to Match/Deliberate-difference, no code changes needed. — [x]
- [x] **Final Inspection — no out_work_remarks or spares/labour/outwork total fields** —
  Missing: `service.FinalInspection` had `job_card`/`rework`/`vehicle_name`/`chasis_number`/
  `mechanic_name`/`register_number`/`final_inspection_remarks`/`revisit` but no `out_work_remarks`
  or the 3 total-amount fields the reference tracks. — Fixed 2026-07-29: all 4 added additively.
  **Not attempted**: the reference's `complaints_table`/`supervisor_recomment`/`labor_charges`/
  `spares_used`/`out_work_entry_lists` child tables — a point-in-time QC snapshot of what was
  checked/used at the final-inspection checkpoint. `JobCard` already tracks labor charges, spares
  issues, and outwork entries directly, and `ServiceInvoice` aggregates totals from those same
  sources — whether the reference's separate snapshot tables add real value beyond what's already
  tracked, or are redundant with it, wasn't resolved this pass. Recorded as a real, acknowledged
  open gap, not silently dropped. See `service/tests.py::FinalInspectionTier9bFieldsTests`.

**Not real gaps, recorded for completeness**: Sales Search / Service Search / Spares Search /
Generate Service GST are reference UI search/report screens, not data-carrying doctypes — no Django
model is the correct answer, same category as the already-excluded Excel to PDF Converter and Bulk
Import tools.

**~64 doctypes remain on the automated-pass baseline only** (7 now manually verified and fixed:
the original 5 plus Used Vehicle Job Card's checklist-table false-negatives corrected and Exchange
Vehicle Master's real gaps fixed; the automated matches themselves are grep-verified field-name
matches, not yet individually human-reviewed for the "transitively available vs. genuinely absent"
nuance on the remaining doctypes) — see `docs/audit/TIER9B_MAIN_NAV_FINDINGS.md` for the full list
and honest scope boundary.

## Reference-app bugs, deliberately not reproduced

- [x] Orphaned Vehicle Chasis Number Master records on failed Purchase Invoice submit — Deliberate-difference: reference app bug, not reproduced by design — replicating it would itself be a deviation from correct behavior. See `reference_erp_spec/31_LIVE_VERIFIED_flows.md` §1.
- [x] loadDefaultHelmet/vehicle_charges_list race condition on Purchase Invoice submit — Deliberate-difference: reference app bug, not reproduced by design. See `reference_erp_spec/31_LIVE_VERIFIED_flows.md` §1.
- [x] AMC/RSA/Protection Plus GST split formula (`gst_amount = amount * rate / 100`, `without_gst_amount = amount - gst_amount`) — internally inconsistent (treats `amount` as pre-tax base for the multiply, tax-inclusive total for the subtract) but confirmed byte-for-byte identical across all three doctypes in `reference_erp_spec/18_Sales_Form.md` (RSA L11779/11781, AMC L12076/12078, Protection Plus L12360/12362). Unlike the two race-condition bugs above, this was an explicit human decision (not a default): faithfully replicate the reference's exact formula rather than "correct" it, since this project's stated goal is parity with the reference and correcting it unilaterally would itself be a deviation with real tax-filing implications the client didn't ask for. Implemented in `vas/models.py` (commit `bf63b08`, part of the Deviations Fix Pass Task 4). Invoice totals remain internally consistent (`subtotal + gst_amount == final_amount` always holds by construction) even though the taxable-value/tax split itself doesn't match standard forward/backward GST math.

## Not covered this pass

- [x] Tier 2 (Billing/Payments/GL) — Walked in Task 7: `reference_erp_spec/02_Payments.md`, `14_Receipts.md`, `19_GST_Tax_Reports.md`, `20_For_Payout_GST_Bill.md` cross-checked against `billing/`. `19_GST_Tax_Reports.md` and `20_For_Payout_GST_Bill.md` both came back "NOT FOUND on server" stubs in the reference extraction (no live schema to check field-by-field); the closest live doctype for the payout-bill capability (`Generate GST Bill`, present elsewhere in the full matrix extraction) was cross-checked against `billing.Invoice` instead. See `docs/audit/task-7-tier2-report.md`.
- [x] Tier 3 (Service/Job Card pipeline) — Walked: `reference_erp_spec/08_Maintenance_Vehicle.md`, `11_Service_Enquiry.md`, `12_Follow_Ups.md` cross-checked against `service/`. Confirmed the `PRODUCTION_DELIVERY_REPORT.md`-documented Pending -> Water Wash -> In Bay -> In Progress -> Outwork -> Final Inspection -> Ready -> Invoiced pipeline is genuinely implemented as stage-document-driven signals (not just a cosmetic status field), but found and fixed a real gap where `service_invoice_create` had no status check at all (any Job Card, even freshly created, could be invoiced immediately) — see the "Fixed" row in the queue above. Also recorded as open Deviations: no server-side enforcement of stage submission *order*, a manual status-override view that bypasses the stage pipeline entirely, and several reference-mandatory fields (Job Card service/km/super_visor/opening_time/closing_time, Service Enquiry status history) that are optional or missing in Django. `12_Follow_Ups.md`'s only doctype (`Customer Call` — a click-to-dial Settings singleton) has no real business logic to replicate and was treated as a deliberate non-match (Django's `CustomerCall` model is a genuinely different, more useful call-log feature, not a port of this doctype). See `.superpowers/sdd/tier3-report.md`.
- [x] Tier 8 (Masters/Admin/Roles) — Walked: `reference_erp_spec/17_Settings.md`, `23_Masters.md`, `26_Master.md` scanned for Role/Permission/Module Access/User doctypes specifically — none of the three files document a business-domain Role/Permission/User doctype (those doctypes are Frappe framework-level, not custom business doctypes this reverse-engineered spec set otherwise covers), so the RBAC facts came from the framework's `User`/`Branch` field lists in `reference_erp_spec/30_standard_doctypes_full_schema.md` instead, cross-checked against `accounts/models.py` (`Role`, `User`, `ModulePermission`, `Branch`) and `accounts/permissions.py`. The other doctypes documented in the three assigned files (Order Form Setting, Vehicle/Customer/Dealer Price Lists, Model and Price, Warranty Claim, Insurance Estimation/Claim, Item Sub Group, Product Color, Registration Area, Dealer, Bunk Name, etc.) were already filled by earlier tiers (confirmed via grep before starting: 14-104 existing rows per doctype) — `Warehouse` came back a "NOT FOUND on server" stub in the reference extraction with no live schema to check. Continuing the Tier 5-7 RBAC-fidelity theme: confirmed Django's role/permission system is a genuine, non-decorative reimplementation (`ModulePermission` + `@require_module_action` wired across all 9 business apps, not dead code) but at a structurally coarser grain than the reference — single-role-per-user instead of the reference's many-to-many `Has Role` table, module-bucket permissions instead of per-DocType DocPerm rows, and no per-user module override (`module_profile`/`block_modules`) or `if_owner`/permission-level concepts at all. No confidently-fixable bug found within this tier's scope — these are architectural granularity gaps (single-role-per-user, module- vs doctype-level permissions) that would require a schema/migration change touching every permission check in the app, not a quick TDD-sized form/gate fix like the RC Hand Over pattern from Tiers 5-6. Added 7 new `PARITY_MATRIX.csv` rows (1 Match / 2 Deviation / 4 Missing) and 4 new Deviations/Missing items above. See `.superpowers/sdd/tier8-report.md`.
- [x] Tier 4 (Spares — parts inventory, purchase, counter sales, stock reconciliation) — Walked: `reference_erp_spec/13_Spares_Purchase.md` and `10_Spares_Stock_Reconciliation.md` cross-checked against `spares/`. A prior adversarial-QA pass on this same tier had already found and fixed one real bug this dispatch picked up from (`baa14d2`, Counter Sale Return submitted without a godown silently lost the returned stock — now recorded as Fixed in the queue above). This pass spot-checked that the earlier Counter Sale/Counter Sale Return/StockTransfer/StockCountUpdate stock-movement fixes from the earlier QA round are still correctly guarded (`stock_posted`/`stock_reversed` idempotency markers on `CounterSale`, `CounterSaleReturn`, `StockTransfer` all still present and consistent; `StockTransfer.warehouse`/`StockCountUpdate.warehouse` still mandatory `PROTECT` FKs matching the reference's mandatory `Warehouse` Link — recorded as Match) and confirmed a new Deviation: every GST-bearing line model under `spares/` still hardcodes `sgst`/`cgst` at 9%/9% with no IGST handling and no dependency on `billing.models.split_gst()`, the same class of bug already found and fixed in RTO (`fdb3740`) — recorded above as an open Deviation, not fixed this pass (out of scope for tonight's dispatch). See `.superpowers/sdd/tier4-report.md`.
- [x] Tier 5 (RTO/Exchange — registration workflow, number plates, RC book chain, Exchange Vehicle) — Walked: RTO-relevant sections of `reference_erp_spec/18_Sales_Form.md` (Exchange Vehicle Master, RC Hand Over, Form 20 Creation, Registration No Creation, RTO Income/Expenses Creation, RC Book Creation/Issue) cross-checked against `rto/` and `sales.ExchangeVehicle`. The centralized-GST fix from earlier this session (commit `fdb3740`, `NumberReceiptEntryCreation.save()` now uses `billing.models.split_gst()` instead of a hardcoded 9%/9% split) was confirmed still in place and correctly wired to `CompanySettings` — not re-flagged, per dispatch instructions. Found and fixed one real bug this pass: `RC Hand Over`'s reference `before_save` gate (must have RC Book Received=Yes and NOC=Yes to save at all) was unenforced in Django, silently allowing a trade-in to be recorded without either document in hand — fixed with TDD (see the Fixed row above). Also confirmed `RTOPayment`/`RTOPaymentItem` and `RegpayCreation`/`RegpayCreationItem` genuinely implement the reference's header+child-table batch-document shape (Phase 9a), while `Form20Creation`/`RegistrationNoCreation` do not (still one-row-per-vehicle) and `sales.ExchangeVehicle` is missing an entire Finance Details section plus several yes/no document-tracking fields (rc_book_number, noc, remarks, to_received, insurance_received) that exist on the reference's `Exchange Vehicle Master` — recorded above as open Deviations/Missing. See `.superpowers/sdd/tier5-report.md`.
- [x] Tier 6 (Used Vehicles — purchase PO/Receipt/Invoice chain, sale/delivery/invoice pipeline, RC hand-over/issue) — Walked: `reference_erp_spec/06_Used_Vehicle_Purchase.md`, `07_Used_Vehicle_Sale.md`, `15_Used_Vehicle_Sale_Master.md` cross-checked against `used_vehicles/`. Confirmed the Purchase Order -> Purchase Receipt -> Purchase Invoice 3-stage chain and the Sale -> Delivery -> Invoice -> RC Hand Over/RC Book Issue pipeline are all genuinely `DocStatusMixin`-backed with real stock-safety guards (Sale.submit() reserves the vehicle, Sale.cancel() blocks if a submitted Delivery exists and releases stock back to Available, Purchase Invoice submit creates/updates `UsedVehicleRegisterNo` stock rows) — matching the class of fixes already made in Tiers 1-2. Found and fixed one real bug this pass, the same class already fixed once in `rto/` during Tier 5: `used_vehicles.forms.UsedVehicleRCHandOverForm` had no `clean()` gate enforcing the reference's RC-Book-Received=Yes/NOC=Yes before_save rule at all, a separate doctype instance of the exact same gap (see the Fixed row above). Also recorded four new open Deviations: `Used Vehicle Purchase Invoice.grand_total` has no server-side recompute from `total_amount`/`discount`; `Used Vehicle Invoice`'s GST is a single collapsed `gst_amount` field with no `cgst`/`sgst` split and no `split_gst()` usage (same uncentralized-GST class as the Tier 4 spares finding); Purchase Invoice submission has no duplicate-registration/engine/chassis-number check before `update_or_create`-ing stock, so a re-submitted duplicate registration number silently overwrites an existing vehicle's stock record; and `UsedVehicleFinanceLoan` is not a Submittable doctype at all and has no `disbursement_amount` field, so the reference's core "disbursement can't exceed what's owed" validation has nothing to enforce. Filled 266 previously-blank `PARITY_MATRIX.csv` rows this pass (144 Match / 47 Deviation / 75 Missing). See `.superpowers/sdd/tier6-report.md`.
- [x] Tier 9 (Not-in-main-nav doctypes — 141 total, scoped to 87, fully walked) — `PARITY_SIGNOFF.md` left all 346 non-priority-tier doctypes unwalked; scoping found the effective backlog is actually 87, not 346/141 — 18 are child tables already covered under their parent doctype, 26 are `Euler *` (a different role workspace/brand sharing the reference's Frappe instance, confirmed via `reference_erp_spec/README.md`'s own scoping note, not SS Bikez's concern), and 10 are generic platform tooling (Chat, TeleCMI, Ready Link, Data Science, Image-to-Excel, a doctype literally named "Test") with no SS Bikez business meaning. 3 of the remaining 87 were spot-checked first: `Used Vehicle Chasis No Master`/`Used Vehicle Engine Number` (Deliberate-difference — Django achieves the same duplicate-number rule via `UsedVehicleRegisterNo` directly instead of a separate lookup master) and `Used Vehicle Complaint Detail` (Match, functionally stronger — `ForeignKey` to a controlled-vocabulary master where the reference uses free text). The remaining 83 were then walked in full, one doctype at a time (field table extracted from `reference_erp_spec/27_not_in_main_nav.md`, cross-checked by grep against the corresponding Django app): **33 Match/Deliberate-difference, 1 Deviation (`masters.FinanceCompany` missing address/phone/city/state fields, fixed 2026-07-29 — see `masters/models.py:119`), 41 Missing, 11 trivial/low-value**. — All 41 Missing items were then built in a dedicated Tier 9 fix pass (2026-07-29), per direct instruction that full parity with the reference test server is the standard to hold, not a partial/scoped one: the 10-doctype dealer wholesale pricing/fittings/spares cluster, `Vehicle Transfer Master`, every settings/catalog master, every standalone child-shaped record, and `Fitting Out Work`/`Outwork Entry Issue Master`/`Service Enquiry Status`. Every addition is a new table (or an additive nullable/blank field/FK on an existing one) — no destructive migrations, no backfill risk, verified against the real dev DB where any existing rows were touched (`ServiceEnquiry.status_master` backfilled 8/8 rows). Each batch independently TDD'd and committed; full regression suite re-run green after every batch (386/386 unit, 12/12 e2e at the end of the pass, up from 323/12 before it). See `docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md` for the scoping/triage and `docs/audit/TIER9_DEEP_PARITY_FINDINGS.md` for the full 84-item walk with evidence (now updated with Fixed status for the representative rows spot-checked in `PARITY_MATRIX.csv`).
- [x] Tier 7 (VAS — AMC/RSA/Protection Plus) — Walked: `AMC Types`/`AMC`/`AMC Invoice(+items)`/`AMC Stock(+History)`, `RSA Types`/`RSA`/`RSA Creation`/`RSA Invoice(+Items)`/`RSA Stock(+History)`/`Add RSA Stock`, `Warranty Type`/`Warranty`(Protection Plus)/`Warranty Invoice`/`Protection Plus Invoice Items`/`Warranty Setting`/`Warranty Stock(+History)`, and `Add AMC Stock` (`reference_erp_spec/18_Sales_Form.md:11710-12442`, `21_Reports.md:1-120`, `01_New_Vehicle_Purchase.md:12-150`, `27_not_in_main_nav.md:1-55,17179-17213`) cross-checked against `vas/`. Confirmed the reference's 3 parallel plan types (AMC/RSA/Warranty=Protection Plus) are genuinely collapsed into one shared `VASStockLedger`/`VASStockMovement`/`VASSupplierInvoice(+Item)` schema with a triple-nullable-FK discriminator, and specifically re-verified the round-3 adversarial-QA fix ("cancelling an AMC/RSA/Protection Plus package never returned its stock") is still correct for all three package types plus idempotent against a double-cancel attempt — added regression coverage since none existed (`vas/tests.py::StockRestoreOnCancelTests`, 4 new passing tests, no prior gap found — this was a verify-not-break pass, not a fix). Also checked for the RC-Hand-Over-style "before_save gate documented in reference but unenforced in Django" pattern that recurred in Tiers 5-6: the reference's `before_save`/`before_submit` stock-check gates on `AMC`/`RSA`/`Warranty` (block save/submit when the plan type has zero stock) are correctly and more strongly enforced in Django's `submit()` methods (`vas/models.py:123-129,189-195,249-255`) — no equivalent gap found here. Found five new open Deviations instead: no `branch` field at all on any of the three sale-doc models (reference has it, mandatory on AMC); no GST%/auto-calc on any of the three sale docs (same uncentralized-GST class as Tiers 4/6); no duplicate-`sales_order` guard (reference explicitly rejects reusing an Order Form ID, Django allows unlimited duplicates); and a low-severity note that AMC's ss_bikes/yamaha "exactly one" gate is unenforced but the reference's own client script implementing it is itself buggy (copy-paste `elif`), so there's no working reference behavior to match. Filled 204 previously-blank `PARITY_MATRIX.csv` rows (146 Match / 58 Missing, 0 Deviation status rows — the 5 Deviations found are recorded above but the matrix itself only had Match/Missing facts, since none of the reference behaviors that differ were mis-implemented so much as simply absent) plus added 12 new rows for the previously matrix-absent `Add AMC Stock`/`Add RSA Stock` single-doctype purchase screens. See `.superpowers/sdd/tier7-report.md`.

**Correction 2026-07-29 — "Service Spares Warranty" was already fully built, mis-mapped to "no
model" in the original Tier 9b pass**: `spares.ServiceSparesWarranty` (+ `ServiceSparesWarrantyItem`)
already covers every single field the reference has, including the PYMIDOL claim-portal integration
flags (`claim_register_in_pymidol`/`generate_invoice_in_pymidol`), courier tracking, and dock
number — it was simply never checked during the original doctype-to-model mapping pass. 34
`PARITY_MATRIX.csv` rows corrected from false-Missing to Match/Deliberate-difference, no code
changes needed. Re-verified the remaining doctypes originally mapped to "no model" (`Fuel Voucher
Master`/`Fuel Supplier Payment`/`Sales Finance Entry`/`Job Card Updated Approve Form`/`Item Sub
Group`/`Product Color`/`Delivery Note Feed Back`/`Service Enquiry Datas Create`/the bulk-import
tools) by grep and confirmed those are genuinely absent, not further mapping mistakes.

- [x] **Sales Enquiry Form — 30 automated-baseline "Missing" rows re-reviewed by hand; most were
  false negatives, 2 real gaps found, 1 real gap fixed** — Manually walked all 58
  `PARITY_MATRIX.csv` rows for this doctype against `sales.SalesEnquiry`. 13 of the 30 automated
  `Missing` rows were false negatives caused by Django using a different (often clearer) field
  name for the same capability the matcher couldn't see by exact-name matching:
  `email_address`→`email`, `model_code`→`bike_model` FK, `address_1..4`→`address_line1..4`,
  `vehicle_model_and_make`/`year_of_manufacturing`/`owner_type`/`valid_insurance`/
  `original_rc_available`/`customer_expected_exchange_price`/`price_offer_by_dealer` → the
  `exchange_*`-prefixed equivalents (deliberately prefixed since the same concepts already exist
  unprefixed elsewhere on the form), and `enquiry_customer_call_logs` → the pre-existing
  `SalesEnquiryCallLog.related_name='call_logs'` table. All corrected to `Match` in
  `PARITY_MATRIX.csv`, no code changes needed.
  One real gap was fixed: **`sales_enquiry_status`/`historys`** — the reference resolves enquiry
  status against a configurable master with a change-history child table; Django's `status` was a
  fixed `TextChoices` with no master lookup and no history at all. Fixed by wiring up
  `masters.EnquiryStatusMaster` (a model that already existed, built in an earlier tier, but had
  never actually been used as an FK anywhere) as `SalesEnquiry.status_master`, auto-synced in
  `save()`, plus a new `SalesEnquiryStatusHistory` child table logging every status transition —
  this exactly mirrors the pattern already built for `ServiceEnquiry.status_master`/
  `ServiceEnquiryStatusHistory` earlier in this audit. Verified safe against the real dev DB
  (`EnquiryStatusMaster` had 0 pre-existing rows, `SalesEnquiry` had 31 — additive nullable FK,
  no backfill risk). See `sales/models.py` (`SalesEnquiry.status_master`/`save()`/
  `SalesEnquiryStatusHistory`), `sales/migrations/0029_...py`,
  `sales/tests.py::SalesEnquiryStatusHistoryTests` (3 new passing tests).
  Two real gaps remain genuinely open, documented not built: **enquiry-stage finance-terms
  capture** (`down_payment`/`emi`/`tenure`/`which_finance` — the form already has a
  `payment_type` choice of `'Finance'` but nothing captures the actual terms at enquiry stage) and
  **`name1`/`enquiry_status`** (a walk-in enquirer name field distinct from `customer`/`prospect`,
  and a boolean distinct from the `status` enum — low-value, ambiguous scope, not investigated
  further this pass). Also documented as `Deviation` (real but out of scope / already-covered a
  different way, not silently dropped): `phone_no`/`vehicle_name` (transitively available via
  `lead_phone`/`bike_model`, not stored directly), `date` (reference artifact duplicating
  `customer_enquiry_date`), `appoinment_date` (transitively available via the separate
  `SalesAppointment` table), `naming_series` (`__str__` already renders `ENQ-{pk}`, no stored
  field needed — same reasoning as other naming_series drops in this audit), `form_closed`
  (derivable from `status` CONVERTED/LOST), and `amended_from` (no `DocStatusMixin`/Submittable
  lifecycle on `SalesEnquiry` — same explicitly-out-of-scope boundary already documented for
  `ServiceEnquiry`).

- [x] **Supplier Payment — doctype was never mapped in the original Tier 9b automated pass; 1 real
  gap found and fixed, rest were false negatives** — `billing.SupplierPayment` (built in an earlier
  tier for the accounts-payable gap) had never actually been checked against this doctype's 28 CSV
  rows, so `django_app`/`django_model` were left blank and every row sat at automated-baseline
  `Missing`. Manually walked all 28 rows: `naming_series`→`payment_number` (`SUP-PAY-#####` series),
  `date`→`payment_date`, `pay_mode`/`account_from`→`account`, `items`→`allocations`
  (`SupplierPaymentAllocation`), `paid_amount`/`total_amount`→`amount`, `reference_no`→
  `payment_number` (same role), `amended_from`→`DocStatusMixin.amended_from` (already Submittable)
  — all corrected to `Match`, no code changes needed. One real gap fixed: **`branch`** — same
  systemic gap as the 18-doctype branch-field sweep elsewhere in this pass, added
  `SupplierPayment.branch` (additive nullable FK, 0 pre-existing rows, no backfill risk). See
  `billing/models.py`, `billing/migrations/0029_supplierpayment_branch.py`,
  `billing/tests.py::SupplierPaymentTests::test_branch_field_round_trip`.
  Real gaps remain genuinely open, documented not built: `bank_name`/`bank_ref_no`/`bank_ref_date`
  (no separate bank-detail fields distinct from the `account` link), `payment_type` (no separate
  cash/bank/cheque classification distinct from `account`), `reference_date` (no field distinct
  from `payment_date`), and `account_to`/`account_balance_to`/`account_balance_from` (the reference's
  shape implies a from/to account-transfer pair with running balance snapshots; Django's
  `SupplierPayment` models a single source account only — a real, more substantial shape gap not
  built speculatively in this pass).

- [x] **Regpay Creation — no payment-execution fields at all, despite the doctype name; 9 real
  fields fixed** — `rto.RegpayCreation` (a header+item batch document, same shape as its sibling
  `RTOPayment` in the same file) tracked the batch/party totals but had no actual
  payment-execution fields: `reference_erp_spec/18_Sales_Form.md:10018-10047` shows the reference
  marks `pay_from_account`/`pay_to_account`/`pay_mode` as **mandatory** Link fields, none of which
  existed on the Django model at all. Fixed by adding `payment_date`, `pay_from_account`/
  `pay_to_account` (FK to the existing `masters.Account`), `pay_mode` (FK to the existing
  `masters.ModeOfPayment`), `pay_type` (Cash/Bank/Adjustment, matching the reference's `type`
  Select and mirroring `RTOPayment.pay_type`'s existing enum), `bank_name`/`invoice_no`/
  `reference_no`/`reference_date` — all additive/nullable (2 pre-existing dev-DB rows confirmed
  intact). `party`→`items` (`RegpayCreationItem.related_name`) was a matcher false negative,
  corrected to `Match`. `naming_series` (already covered by `__str__`'s `REGPAY-{pk}`, same
  reasoning as `RTOPayment`/`SalesEnquiry`) and `regn_area` (a reference-side duplicate of
  `registration_area`, same Frappe artifact pattern seen on Exchange Vehicle Dealer) recorded as
  `Deviation`, not built. `company` remains genuinely `Missing`, consistent with the no-multi-company
  pattern already established for `Customer Payment`/`Supplier Payment`. See `rto/models.py`
  (`RegpayCreation.PayType` + new fields), `rto/migrations/0016_...py`,
  `rto/tests.py::RegpayCreationTier9bFieldsTests`.

- [x] **Fuel Slip / Fuel Voucher Master / Fuel Supplier Payment / Fuel Fill Purpose — a whole
  4-doctype sub-domain was entirely absent, built from scratch** — `reference_erp_spec/05_Fuel.md`
  describes a real workflow: a Fuel Fill Purpose catalog, a Fuel Slip (credit slip issued at a fuel
  bunk), reconciled into a Fuel Voucher Master (with a pending-balance snapshot), settled via a
  Fuel Supplier Payment (mirroring `billing.SupplierPayment`'s shape but sourced from the
  slip/voucher chain instead of Purchase Invoices, with two child tables — Voucher Details and
  Voucher Items). None of these 4 doctypes existed. The original Tier 9b automated pass had
  coincidentally pre-mapped all of them to `accounts.FuelExpense` (a simpler, unrelated
  per-vehicle fuel-cost tracker whose only overlapping field name was `amount`) — confirmed this
  wasn't a duplication risk (the two models share no other fields, no purpose/bunk/voucher
  reconciliation semantics on `FuelExpense`) before building.
  Built: `masters.FuelFillPurpose` (simple catalog master, alongside the existing `BunkName`),
  `accounts.FuelSlip` (`DocStatusMixin`, fuel_type/purpose/order_form/slip_type/fuel_unit/
  bunk_name/litre/amount), `accounts.FuelVoucherMaster` (`DocStatusMixin`, syncs
  `pending_amount = amount` in `save()` matching the reference's client-script behavior,
  snapshot fields for purpose/litre/fuel_type/bunk_receipt_number since the reference copies
  these from the linked slip at selection time rather than live-linking), `accounts.FuelSupplierPayment`
  (`DocStatusMixin`, from_account/to_account FKs to the existing `masters.Account`, pay_mode FK to
  the existing `masters.ModeOfPayment`, payment_type Cash/Bank choice, bank_name as free-text
  matching the `RTOPayment.bank_name` precedent since no `Bank` master model exists) + 2 child
  tables (`FuelSupplierPaymentVoucherDetail`/`FuelSupplierPaymentVoucherItem`). All net-new tables,
  0 backfill risk. `naming_series` recorded as `Deviation` (already covered by `__str__`'s display
  id, same reasoning applied to every other naming_series field this pass). See
  `masters/models.py` (`FuelFillPurpose`), `accounts/models.py` (`FuelSlip`/`FuelVoucherMaster`/
  `FuelSupplierPayment`/its 2 child tables), `masters/migrations/0023_fuelfillpurpose.py`,
  `accounts/migrations/0021_...py`,
  `accounts/tests.py::FuelSlipVoucherPaymentChainTests`.

- [x] **Add New Spares — doctype was never mapped in the original Tier 9b automated pass; already
  fully covered by spares.SparesItem, no code changes needed** — 16 rows corrected from
  false-Missing to `Match`/`Deviation`: `category`/`spare_category`→`category`,
  `hsn_code`→`hsn_sac`, `item_code`/`item_name`/`part_number`/`brand`/`uom`/`item_group` all
  match directly, `rack_bin_details`→`rack_bins` (`ItemRackBin.related_name`). `disable`
  (semantic inverse of the existing `is_active`) and `naming_series`/`gst` (already covered —
  `item_code` auto-generates a `SP-#####` series in `save()`; GST is already split into more
  precise `cgst`/`sgst` fields) recorded as `Deviation`. Two real gaps remain genuinely open,
  documented not built: `helmet_rate`/`helmet_code`/`helmet_name` — the reference form appears to
  double as a helmet-catalog entry point, a distinct concern from generic spares that would
  conflate two unrelated masters if force-added to `SparesItem`.

- [x] **Outwork Entry Return — no payment-execution or billing fields at all, 9 real fields fixed** —
  `service.OutworkEntryReturn` had `outwork_issue`/`job_card`/`rework`/`payment_type`/`supplier`/
  the amount rollups, but nothing matching the reference's payment/billing section
  (`reference_erp_spec/24_Creation.md:6186-6222`). Fixed by adding `entry_date` (the reference's
  `date`), `invoice_no`, `pay_mode` (FK to the existing `masters.ModeOfPayment`), `cash_account`
  (FK to the existing `masters.Account`), `spares_total_amount`/`labour_total_amount` (plain
  stored rollups, same non-auto-computed pattern as `FinalInspection`'s equivalent fields —
  `spares_total_amount` is summable from `out_work_issue_spares_list` and `labour_total_amount`
  from `outwork_details`, but auto-computing from a document's own child rows inside `save()`
  doesn't work reliably before the instance has a `pk`, same reasoning `FinalInspection` already
  established), `vendor_used_spares`, `discount`, `updated_total`, `payment_status` — all
  additive, 4 pre-existing dev-DB rows confirmed intact. `outwork_issue_no`/`job_card_no` were
  matcher false negatives (→`outwork_issue`/`job_card`), corrected to `Match`.
  `register_number`/`vehicle_code` (transitively available via `job_card`, not stored
  snapshots), `naming_series` (`__str__` already renders `OWR-{pk}`), and `bill_details`
  (a reference-side duplicate of `outwork_details` — both fields use the same child doctype,
  "Outwork Entry Return Child") recorded as `Deviation`. `company` remains genuinely `Missing`,
  consistent with the established no-multi-company pattern. `OutworkEntryReturnForm`'s explicit
  `Meta.fields` tuple meant no existing form/view code needed touching. See `service/models.py`,
  `service/migrations/0027_...py`, `service/tests.py::OutworkEntryReturnTier9bFieldsTests`.

- [x] **Inspay Creation — a whole insurance-payment-batch doctype was entirely absent, built from
  scratch** — `reference_erp_spec/18_Sales_Form.md:8843-8867` describes a real batch document
  (header + "Ins Pay Party" child rows, one per sales order), structurally the same shape as
  `rto.RegpayCreation`. The original Tier 9b automated pass had mis-mapped it to
  `masters.InsPayBaseAmount` (a simple lookup catalog, not a payment doctype) — confirmed
  genuinely absent (no model anywhere resembles the header+party-batch shape) before building.
  Built `service.InspayCreation` (`DocStatusMixin`, `pay_from_account`/`pay_to_account` FKs to the
  existing `masters.Account`, `pay_mode` FK to `masters.ModeOfPayment`, `supplier`/`branch`/
  `invoice_no`/`total_party`/`transaction_charges`/`total_amount`/`pending_amount`/
  `payment_status`) + `InspayCreationItem` (the "Ins Pay Party" child, one `sales.VehicleSalesOrder`
  per row with snapshot `party_name`/`vehicle_name`/`vehicle_code`/`amount`/`profit` fields,
  matching how the reference's client script stores them — not live FK lookups). Net-new tables,
  0 backfill risk. `naming_series` recorded as `Deviation` (`__str__` already renders
  `INSPAY-{pk}`). `company` remains genuinely `Missing`, consistent with the established
  no-multi-company pattern. See `service/models.py` (`InspayCreation`/`InspayCreationItem`),
  `service/migrations/0028_...py`, `service/tests.py::InspayCreationTests`.

- [x] **Ledger Creation — 11 real header fields fixed on billing.JournalEntry; 2 stale CSV rows
  corrected (approve/amended_from had already been fixed in an earlier tier but the matrix wasn't
  updated)** — `reference_erp_spec/14_Receipts.md:694-722` shows the reference's mandatory
  `ledger_name`/`voucher_type` fields are Links to `Ledger Name List`/`Voucher Type Master` — both
  already exist as `masters.LedgerNameList`/`masters.VoucherTypeMaster` (built in an earlier Tier
  9 pass) but had never been wired onto `JournalEntry`. Fixed by adding `ledger_name`/
  `voucher_type` FKs, plus `supplier`/`customer` (conditional on voucher_type, FKs to the existing
  `masters.Supplier`/`customers.Customer`), `voucher_name`/`voucher_name_sales` (linked
  PI/SI document-name snapshots for the reference's print-format button logic), `payment_mode`
  (Cash/Bank choice, matching the reference's simple Select rather than a `ModeOfPayment` Link),
  `bank_name` (labelled "To Account" in the reference, FK to `masters.Account`), `is_gst`, and
  `from_account`/`to_account` (FKs to `masters.Account`, shown once `approve` is checked in the
  reference) — all additive, 7 pre-existing dev-DB rows confirmed intact.
  While re-checking this doctype, found `approve` and `amended_from` were **already Match**
  (`approve` and `DocStatusMixin` were added to `JournalEntry` in an earlier Deviations fix pass —
  see the "Ledger Creation approval gate + docstatus lifecycle" item above) but the Tier 9b
  automated-pass CSV rows still showed `Missing`, since that fix predated this doctype's automated
  mapping — a stale-evidence correction, not a new capability.
  `naming_series` (auto PK, cosmetic) and `amount`/`voucher_amount_split_up`
  (`JournalEntryLine` is Django's more general line-item breakdown, already recorded as
  Deliberate-difference) were unchanged from the prior pass. `gst` (Link to Item Tax Template)
  remains genuinely `Missing` — no Item Tax Template master exists in this codebase; GST is
  already handled via the centralized `split_gst()` function elsewhere, and building a whole new
  tax-template system for one field would be disproportionate — documented, not built. See
  `billing/models.py` (`JournalEntry`), `billing/migrations/0030_...py`,
  `billing/tests.py::JournalEntryTier9bFieldsTests`.

- [x] **Sales Finance — billing.FinanceLoan was a plain models.Model despite the reference marking
  it Submittable, mirroring the exact class of gap already fixed once for
  used_vehicles.UsedVehicleFinanceLoan** — `reference_erp_spec/18_Sales_Form.md:2340-2364` shows
  the reference's `amended_from`/`naming_series` mark this doctype Submittable, and 4 fields
  (`order_form_id`/`customer_name`/`vehicle_name`/`finance_name`) are mandatory. Converted
  `FinanceLoan` to `DocStatusMixin` (same conversion already applied to
  `UsedVehicleFinanceLoan` earlier in this audit) and added `entry_date`, `order_form` (FK to the
  existing `masters.OrderFormSeries`), `customer_name` (FK to `customers.Customer`), `vehicle_name`
  (FK to `customers.BikeModel`, matching the reference's "Item" Link target), `edit_finance_name`,
  `finance_name` (FK to the existing `masters.FinanceCompany`), `emi_months`, `pfdc_amount`,
  `disbursement_amount`, `approval_date`, `approval_no` — all additive, 6 pre-existing dev-DB rows
  confirmed intact. `FinanceLoanForm`'s explicit `Meta.fields` tuple meant no existing form/view
  code needed touching. Scoped to model-level parity only, matching every other new-doctype/
  Submittable-conversion fix in this Tier 9b pass — no dedicated submit/cancel UI was built
  (`UsedVehicleFinanceLoan` got one in an earlier tier; this doctype's `docstatus` lifecycle is
  directly usable via `submit()`/`cancel()`, same as every other `DocStatusMixin` model, but
  wiring a UI for it is separate follow-up work). `naming_series` recorded as `Deviation`
  (`__str__` already renders `LOAN-{pk}`). `company` remains genuinely `Missing`, consistent with
  the established no-multi-company pattern. See `billing/models.py` (`FinanceLoan`),
  `billing/migrations/0031_...py`, `billing/tests.py::FinanceLoanTier9bFieldsTests`.

- [x] **Labor Charges Alteration — 8 real fields fixed, including a new "Labor Charge Removes"
  child table** — `reference_erp_spec/24_Creation.md:6812-6837` shows `service.LaborChargesAlteration`
  was missing `date`/`date_time` (two distinct fields, not a duplicate), the amount rollups
  (`spares_total_amount`/`labour_total_amount`/`outwork_total_amount`/`discount`/`updated_total`,
  same non-auto-computed plain-field pattern already established for `FinalInspection`/
  `OutworkEntryReturn`), and a whole `labor_charge_removes` child table tracking labor-work lines
  removed during editing — a genuinely distinct concept from the live `labor_details` table, same
  pattern as `spares.SparesIssueAlterationDeletedItem`. Built `service.LaborChargeRemove`
  (FK to the existing `masters.LabourWork`). All additive, 1 pre-existing dev-DB row confirmed
  intact. `job_card_no` was a matcher false negative (→`job_card`). `register_number`/
  `vehicle_code`/`naming_series` recorded as `Deviation` (transitively available or already
  covered by `__str__`). `company` remains genuinely `Missing`. `LaborChargesAlterationForm`'s
  explicit `Meta.fields` tuple meant no existing form/view code needed touching. See
  `service/models.py` (`LaborChargesAlteration`/`LaborChargeRemove`),
  `service/migrations/0029_...py`, `service/tests.py::LaborChargesAlterationTier9bFieldsTests`.

- [x] **Customer Payment — 7 real fields fixed on billing.Payment; 2 stale CSV rows corrected
  (payment_number/PaymentAllocation had already been built in earlier tiers but the matrix wasn't
  updated)** — `reference_erp_spec/14_Receipts.md:3-29` shows `billing.Payment` was missing
  `branch`, `pay_mode` (a distinct mandatory Link to Mode of Payment, separate from
  `payment_method`), `bank_name`/`bank_ref_no`/`bank_ref_date` (matching the `RTOPayment.bank_name`
  CharField precedent since no Bank master exists), and `payment_default_account` — all additive,
  14 pre-existing dev-DB rows confirmed intact.
  While re-checking this doctype, found `customer_items` (→ `PaymentAllocation`, built in an
  earlier tier for the "Customer Payment multi-invoice allocation" gap) and `naming_series`
  (→ `payment_number`, built in an earlier tier for the "Customer/Supplier Payment naming series"
  gap) were **already Match** — the Tier 9b automated-pass CSV rows still showed `Missing`/stale
  evidence, since those fixes predated this doctype's automated mapping — a stale-evidence
  correction, not a new capability, same class of finding as the Ledger Creation round.
  `account_from`/`account_to`/`account_balance_from`/`account_balance_to` remain genuinely
  `Missing` — the same ambiguous from/to-account-transfer shape already deferred for
  `billing.SupplierPayment`, not built speculatively here either, for consistency. `amended_from`
  (a full `DocStatusMixin` conversion) remains out of scope — `Payment.payment_status` transitioning
  to `COMPLETED` already triggers GL posting, so touching its lifecycle model would be a much
  larger, riskier rewrite than this pass's scope, the same judgment call already made for
  `ServiceEnquiry`. `company` remains genuinely `Missing`. `PaymentForm`'s explicit `Meta.fields`
  tuple meant no existing form/view code needed touching. See `billing/models.py` (`Payment`),
  `billing/migrations/0032_...py`, `billing/tests.py::PaymentTier9bFieldsTests`.

- [x] **Vehicle Allotment — sales.VehicleAllotment was a plain models.Model despite the reference
  marking it Submittable; 4 real fields fixed, several false positives spotted and NOT built** —
  `reference_erp_spec/18_Sales_Form.md:3194-3214` marks `amended_from`/`naming_series` present
  (Submittable) and `order_form_id`/`customer`/`vehicle_name`/`chasis_no` mandatory. Converted to
  `DocStatusMixin` and added `order_form` (FK to the existing `masters.OrderFormSeries`),
  `customer` (FK to `customers.Customer` — real, since the reference doesn't require `sales_order`
  itself), and `service_book_no` — additive, 3 pre-existing dev-DB rows confirmed intact.
  Deliberately did NOT build `vehicle_name`/`chasis_no`/`product_color`/`vehicle_description` as
  separate fields — all four are already transitively available via the existing `vehicle` FK
  (`customers.VehicleStock` already stores `chassis_no`/`color` directly), the exact same
  Deliberate-difference architecture already documented for `Used Vehicle`/`Vehicle Chasis Number
  Master` and `Vehicle List.vehicle_color` earlier in this audit — building near-duplicate fields
  here would have been a real modeling mistake, not a fix. `vehicle_series` (an apparent
  reference-side duplicate of `order_form_id`, both Link to Order Form Series) and `date`
  (`allotment_date` already exists, `auto_now_add=True` rather than user-editable — same concept,
  auto vs. editable) recorded as `Deviation`. `company` remains genuinely `Missing`.
  `VehicleAllotmentForm`'s explicit `Meta.fields` tuple meant no existing form/view code needed
  touching. See `sales/models.py` (`VehicleAllotment`), `sales/migrations/0030_...py`,
  `sales/tests.py::VehicleAllotmentTier9bFieldsTests`.

- [x] **Round 15 batch — 11 doctypes verified in one pass, 127 matrix rows closed, 2 brand-new
  doctypes + 6 new child tables built** (2026-07-30). Verified together rather than one at a time
  now that the pattern-recognition from the first 28 made per-doctype triage fast. All migrations
  additive, every affected model's real dev-DB row count checked first (largest was 30). Tests:
  `service/test_tier9b_batch.py` (one module for the whole batch, 10 classes).
  - **Used Vehicle Invoice** — 11 real financial/exchange fields added (`has_exchange`/
    `finance_closing`/`exchange_amount`/`item_qty`/`base_rate`/`additional_discount`/
    `delivery_discount`/`advance_payment`/`finance_amount`/`invoice_paid_amount`/`balance_amount`)
    plus a new `UsedVehicleInvoiceAdvancePayment` child table. `login` recorded as `Deviation` — a
    Frappe session artifact, not a business field.
  - **Used Vehicle Service Invoice** — 5 snapshot fields added (`warehouse_status`/`vehicle_no`/
    `vehicle_name`/`party_name`/`email`); `date`/`job_card_no`/`total` were matcher false negatives.
    The itemized `billing_details`/`spares_list` child tables were deliberately **not** duplicated —
    same acknowledged boundary already set for `service.ServiceInvoice`.
  - **Sales Appoinment Booking** — converted `sales.SalesAppointment` to `DocStatusMixin`, added
    `appointment_time`/`name1`/`duplicate_data`; 3 matcher false negatives corrected. The reference's
    per-appointment call-logs table recorded as `Deviation` (call logs belong to the enquiry).
  - **Number Receipt Entry Creation** — 7 payment-execution fields (same gap class already fixed on
    `RegpayCreation`) plus a new `NumberReceiptEntryItem` party child table.
  - **Number Plate Issue** — `issue_date`/`branch`/`number_plate_count`/
    `number_plate_fitting_charges`/`cash_account` plus a new `NumberPlateIssueItem` party child.
    Note `branch` (document owner) is deliberately kept distinct from the pre-existing
    `transfer_to_branch` (destination when issue_type is BRANCH) — this resolves the ambiguity
    flagged-but-deferred during the earlier 18-doctype branch sweep, without conflating the two.
  - **Spares Purchase Order** — `warehouse` (reference marks it mandatory) and `remarks` added;
    7 matcher false negatives corrected. A `DocStatusMixin` conversion deferred — `PurchaseOrder`
    has its own draft/submitted/received/cancelled status field, same judgment call as
    `billing.Payment`/`ServiceEnquiry`.
  - **Bay Out Creation** — `vehicle_name`/`vehicle_number` + 4 amount rollups.
  - **Add New Vehicle** — `customers.BikeModel` gained `item_code`/`item_group`/`item_subgroup`/
    `vehicle_category` (FK to the existing `masters.VehicleType`)/`hsn_sac`, plus new
    `BikeModelColor` and `BikeModelSpecialHelmet` child tables. `BikeModelColor` is the per-model
    color *catalog* — deliberately distinct from `VehicleStock.color`, which is one physical unit's
    actual color.
  - **Sales Finance Entry** (new doctype) — `billing.SalesFinanceEntry` + `SalesFinanceEntryItem`,
    the payment-receipt sibling of Sales Finance (`FinanceLoan`), recording a finance company
    actually disbursing against one or more approved loans.
  - **Job Card Updated Approve Form** (new doctype) — `service.JobCardUpdateApproval`, an approval
    record for a customer contact/address change against an existing Job Card, keeping old and new
    values side by side for audit.
  - **Job Card Creation Pre Service Child Items** (new doctype) — `service.JobCardPreServiceItem`,
    the per-topic pre-service inspection row (FK to the existing `masters.JobCardPreServiceTopic`).
    The reference's 9 verdict flags are modeled as independent `BooleanField`s rather than one
    choice field, deliberately: a row can legitimately be both `ok` and `mention_area`, or have
    none ticked.
  - `company` remains genuinely `Missing` on 5 of the 11, consistent with the no-multi-company
    pattern established throughout this audit. `naming_series` recorded as `Deviation` throughout.

- [x] **Round 16 batch — the long tail: 99 rows closed by applying existing scoping precedents,
  plus 21 doctypes verified with real code (154 rows)** (2026-07-30). Tests:
  `service/test_tier9b_batch16.py`. All migrations additive; full suite verified green.

  **16a — two precedents applied in bulk, no code.** Both rationales were already investigated and
  written down in earlier passes; these rows sat at automated-matcher `Missing` only because the
  matcher had no model to compare against:
  - Reference **UI screens** (Sales Search, Service Search, Generate Service GST, Spares Search,
    Excel to PDF Converter — 87 rows) reclassified to `N/A`. Not data-carrying doctypes.
  - **`Euler *`** doctypes (12 rows) reclassified to `Deliberate-difference` — a separate role
    workspace/brand sharing the reference Frappe instance, out of scope per
    `docs/audit/TIER9_NOT_IN_MAIN_NAV_SCOPING.md`.

  **16b — 21 doctypes with real code.** 4 new models, 5 new child tables:
  `sales.DeliveryNoteFeedback` (+answer child) and `used_vehicles.UsedVehicleSalesFinanceEntry`
  (+item child) are new doctypes; `SalesFeedbackAnswer`, `DealerPriceListItem` and
  `NumberOrderEntryItem` are new child tables on existing models. Field additions across
  `billing.Invoice` (Generate GST Bill), `rto.RTOPayment` (RTO Income/Expenses Creation),
  `service.OutworkEntryIssue`/`BayInCreation`/`JobCardRevisit`, `spares.SupplierQuote`,
  `rto.NumberOrderEntryCreation`, `used_vehicles.UsedVehicleOutworkEntryReturn`/
  `UsedVehiclePurchaseItem`, `masters.LabourWork`, and the two payment-allocation child tables.
  `sales.SalesFeedback` converted to `DocStatusMixin`.

  **Two deliberate non-builds worth recording, because the evidence pointed away from building:**
  - **Dealer Price List's 7 legacy Int columns** (`ltrt_amount`/`insurance_amount`/`pdi_amount`/
    `other`/`discount`/`ex`/`pp`) were NOT added. An earlier tier had already investigated them and
    recorded in `masters.DealerPriceList`'s own docstring that they are staged/superseded columns
    feeding the newer generic `dealer_price_table`, not live business data. Building them would
    have re-introduced dead fields this audit had deliberately dropped. Built the real
    `dealer_price_table` child (`DealerPriceListItem`) instead.
  - **AMC/RSA/Warranty Invoice's per-plan header fields** (`*_type`/`*_amount`/`quantity`) were NOT
    added to `vas.VASSupplierInvoice`. Tier 7 deliberately collapsed the reference's three parallel
    invoice doctypes into one shared model with per-plan detail on `VASSupplierInvoiceItem` rows;
    adding per-plan header fields would have unpicked that design.

  Still genuinely `Missing` and documented, not built: `company` throughout (no multi-company model,
  the pattern held across this whole audit), and `gst_` on the three VAS invoices (a Link to an Item
  Tax Template; no such master exists — GST is centralized via `billing.split_gst()`, the same open
  gap already recorded for `Ledger Creation.gst`).

- [x] **Round 17 — closing the tail: the vehicle-condition inspection checklist, plus every
  remaining explicitly-deferred item** (2026-07-30). Tests: `service/test_tier9b_batch17.py`.

  **The headline fix — one table instead of forty.** The reference models the vehicle inspection
  checklist as **eight parallel child doctypes** (`engine_table`, `brake_details`, `fork_details`,
  `lights`, `cables_details`, `bulb_details`, `others`, `supervisor_observation`) and repeats that
  whole set across **five parents** (Job Card Creation, Used Vehicle Job Card, Insurance Claim,
  Insurance Estimation Master, Final Inspection) — up to 40 near-identical tables differing only in
  which section a row belongs to. Earlier rounds flagged this repeatedly and deferred it.
  Built as one `service.VehicleConditionItem` with a `section` discriminator and nullable parent
  FKs. This is the same collapse this codebase already applies in `vas.VASStockLedger` (3 parallel
  "X Stock" doctypes → one ledger) and `used_vehicles.UsedVehicleComplaintDetail` (already shared
  across two parents by nullable FK), so it is consistent with the architecture rather than a new
  idea. The "exactly one parent set" rule is enforced by which inline formset creates the row and
  deliberately **not** by `clean()` — for the reason already documented on
  `UsedVehicleComplaintDetail`: Django assigns an inline formset child's FK only at `save()` time,
  after `is_valid()` has run, so a `clean()`-level check would reject every legitimate new row.

  **Items this audit had explicitly left open in earlier rounds, now closed:**
  - Sales Enquiry Form's enquiry-stage finance terms (`down_payment`/`emi`/`tenure`/
    `which_finance`/`name1`) — open since round 3.
  - Add New Spares' helmet cluster (`helmet_code`/`helmet_name`/`helmet_rate`) — open since round 7.
    Added to `spares.SparesItem` with an in-code note that they are only meaningful on helmet items,
    which is what the reference form actually does.
  - Supplier Payment's bank/reference cluster (`payment_type`/`bank_name`/`bank_ref_no`/
    `bank_ref_date`/`reference_date`) — open since its round.

  **Also fixed:** `sales.ExchangeVehicle` converted to `DocStatusMixin` and given the traded-in
  vehicle's own identity fields; Insurance Claim/Estimation date + amount + surveyor-approval
  fields; `service.ServiceInvoice` and `spares.SparesIssueAlteration` rollups; Discount Percentage
  Master's per-document discount caps.

  **The from/to-account question, finally answered rather than deferred again.** Customer Payment
  and Supplier Payment both show `account_from`/`account_to`/`account_balance_from`/
  `account_balance_to` as reference fields. Earlier rounds deferred these twice as "ambiguous."
  Resolved as `Deviation`, not built: Django models a single account on the document and resolves
  the counterparty through the posted `JournalEntry`, and running balances are derived from the
  General Ledger on demand rather than snapshotted onto the document. Storing a balance on a
  document is precisely the kind of denormalisation that goes stale — the GL is the source of truth
  here, and it already answers the question.

  **Systematic verdicts applied in bulk (100 rows):** layout Section/Column/Tab Breaks → `N/A` (8);
  `naming_series` → `Deviation` (38); `company` re-evidenced against the single-tenant design
  decision (54 — still `Missing` and visible in the matrix, not hidden).

- [x] **Round 18 — the last real field gaps; all 87 main-nav doctypes now individually reviewed**
  (2026-08-01). 104 rows closed. Tests: `service/test_tier9b_batch18.py`.

  **Fixed with code:** the three VAS type masters (AMC/RSA/Warranty Type) gained `branch` +
  `reference_number`; `vas.VASSupplierInvoiceItem` gained per-line scheduling/payment fields;
  `used_vehicles.UsedVehicleAdvancePayment` gained the reference's payment-entry tracking cluster
  (`payment_entry_id`/`advance_entry_status`/`draft_type`/`swipe_charges`/`ref_no`/`ref_date`);
  `UsedVehicleFitting` gained rack/bin/balance_count/uom; `UsedVechileRCBookIssue` gained issue
  routing (`issue_type`/`from_branch`/`to_branch`/`sub_dealer_name`), deliberately mirroring
  `rto.NumberPlateIssue.IssueType` rather than inventing a second shape for the same idea;
  `service.VehicleServiceMaster` gained `branch`; `masters.BunkName` gained `mobile_number`;
  `masters.ServiceTypeMaster` gained `is_default`.

  **The round-17 collapse paid off.** 15 further Used Vehicle Job Card rows turned out to be yet
  more per-part inspection sections (`oil_seals_details`, `packing_details`, `chain_details`,
  `clutch_details`, `wheel_details`, …). They needed no new tables — they map onto
  `service.VehicleConditionItem` with `section=others`. Had round 17 built 8 literal tables instead
  of one discriminated table, each of these would have been another migration.
  `InspectionSectionCoverageTests` asserts this directly rather than leaving it as an assumption.

  **A silent-failure near-miss, recorded because it is the kind of thing that hides.** The edit pass
  initially added `opening_time`/`closing_time` to `service.JobCard` — but the model *already had*
  both, as `TimeField`s, ~60 lines further down. Python silently shadows a duplicate class
  attribute: no error, no migration, and the second definition just wins. It surfaced only because
  `makemigrations` produced nothing for the app when something was expected. Duplicates removed,
  originals mapped as `Match`. The lesson worth keeping: a name-matcher saying "field missing" and
  the model actually lacking the field are different claims, and verifying the second one means
  reading the model, not trusting the matcher.

  **What remains, stated plainly:** 123 `Missing` rows. 54 are `company` — one decision (single-
  tenant vs the reference's multi-company), recorded consistently rather than built. The other 69
  are spread across 53 doctypes at ~1.3 rows each: small snapshot/convenience fields on child tables
  and masters. The most substantial named ones are `gst_`/`gst` on the VAS invoices and Ledger
  Creation — a Link to an Item Tax Template. No such master exists in this codebase and GST is
  centralized through `billing.split_gst()`; building one would be a tax-architecture change, not a
  field addition, and is not something to do speculatively at the end of a parity audit.

- [x] **Multi-company — closed as a product decision, not a gap** (2026-08-01). The reference ERP is
  multi-company and carries a `company` Link on every transactional doctype; this application is
  **single-tenant by design**. Confirmed explicitly with the product owner rather than inferred from
  the code. The 65 affected `PARITY_MATRIX.csv` rows moved from `Missing` to
  `Deliberate-difference` with a single shared rationale — it is one architectural choice, not 65
  separate gaps. The rows remain visible in the matrix; they were reclassified, not removed.
  Reversing this would mean a `masters.Company` model, a `company` FK on ~65 models with migrations,
  and query scoping plus permission rework throughout — a project in its own right, not a field
  addition.

---

### Exchange Vehicle settlement posts to inventory, not cash (2026-08-01)

**Reference:** `Exchange Vehicle Master.on_submit` calls `make_payment_entry_for_exchange_amount`,
creating an ERPNext Payment Entry — Dr Cash/Bank, Cr Accounts Receivable.

**Django:** `sales.ExchangeVehicle.post_exchange_settlement()` posts **Dr Used Vehicle Inventory,
Cr Accounts Receivable**.

**Why:** a trade-in involves no cash movement. The customer hands over a vehicle; their balance falls
by its agreed value. Debiting Cash/Bank would overstate the cash position by the trade-in value on
every single exchange, and the error compounds — it never washes out. The credit side is identical to
the reference, so the customer-facing balance matches exactly; only the contra account differs, and
ours reflects what actually happened.

**Accepted.** Recorded rather than silently mirrored. Tests:
`billing.test_revenue_bridge.ExchangeVehicleSettlementTests`.

---

### `vehicle_purchase_payment_je` is not implemented (2026-08-02)

**Reference:** `New Vehicle Sales Invoice.on_submit` calls
`ssbikez.custom_ssbikes.vehicle_purchase_payment_je` — on both branches of a
`gst_category` check, with identical arguments, so the branch itself is dead code.

**Django:** not implemented. The invoice's own sales entry posts (Dr Accounts Receivable /
Cr Sales Revenue) and `add_customer_refunds` is implemented as
`Invoice.apply_customer_advances`, but this third effect is not.

**Why:** its posting cannot be determined. The method lives in the reference *app's* Python source,
which the REST API does not serve, and the reference instance has **0 `Server Script` records** — so
there is nothing readable and nothing observable (it is a schema-only instance with no transactions).
Its name suggests a journal entry for the vehicle's purchase payment, but "suggests" is not a basis
for writing ledger entries. A wrong GL posting is worse than a missing one: a missing entry shows up
as an obvious hole, a wrong one silently corrupts every downstream report.

**Accepted, with the route to close it:** either the reference app source for
`ssbikez.custom_ssbikes`, or a reference instance with real transactions to observe. Until then this
stays recorded rather than guessed.

---

### No payment-collection flow for RTO / Insurance / Registration documents (2026-08-02)

**Reference:** Inspay Creation, Regpay Creation, RTO Expenses Creation, Number Receipt Entry
Creation, Exchange Dealer Payment, Used Vehicle Delivery/Invoice and New Vehicle Delivery Note all
carry a "Make Payment" button. Its `refresh` hook enforces a real sequence — `docStateCheck` (the
document must be submitted) then `draftPayCheck` (no unsubmitted Payment Entry may already exist
against it), plus "Payment already done for this document" once nothing is pending.

**Django:** the action does not exist. `pending_amount` is present on these models but it is a
hand-entered form field — nothing derives it, nothing decrements it, and no `Payment` row can be
linked to these documents (`Payment.invoice` is a non-null FK to `billing.Invoice`).

**Why this is recorded as a deviation and not `N/A`:** the eight guarding hooks are trivially
"not applicable" — there is no button to guard. Filing them `N/A` and moving on would make a real
missing capability disappear into a column of green. What is actually absent is the ability to record
that an RTO agent, insurer or registration office was paid against a specific document. Phase 2c
gave these documents their *revenue* posting on submit; their *collection* side is still unbuilt.

**Built 2026-08-12 — partially. Three of the eight documents now have the flow; five do not, each
for a stated reason.**

The mechanism is what this entry predicted, minus the generic relation: `billing.Payment.invoice`
became nullable and the model gained `reference_doctype` / `reference_docname`, the same
`(doctype, docname)` idiom `JournalEntry` already uses. That was chosen over Django's ContentType
framework and over eight nullable foreign keys, neither of which this codebase uses anywhere.
`accounts.PaymentCollectionMixin` derives `pending_amount` from **completed** payments — a pending
one has not been banked, so counting it would understate what is owed — and clamps at zero rather
than showing a negative balance. `billing.payment_collection_views.collect_payment` enforces both
halves of the reference sequence, `docStateCheck` then `draftPayCheck`. GL posting reuses the
existing idempotent path. Migration `billing.0040`.

| Document | State | Why |
|---|---|---|
| RegPay Creation | **Built** | |
| Number Receipt Entry Creation | **Built** | |
| Exchange Dealer Payment | **Built** | |
| Vehicle Delivery | **Built** (screen wired) | |
| RTO Expenses Creation | Not built | Money flows **out**. The collection flow would post an outgoing payment as an incoming one — worse than not posting it. Needs the running party balance in the accounts-payable entry below |
| Inspay Creation | **Closed 2026-08-14** | Screens built (`service/_inspay_views.py`); the postpaid insurer credit-limit gate from `inspay_supplier_credit_balance` is enforced on submit against `masters.PostPaidInsuranceSupplierLimit`. An unconfigured limit does not block — an absent limit is not a zero limit, and treating it as one would stop all work on day one. See `service/test_inspay_screens.py` |
| Used Vehicle Delivery | Not built | No `pending_amount` field for the balance to derive into |
| Used Vehicle Invoice | Not built | No `pending_amount`; carries its own `final_amount` / `invoice_paid_amount` / `balance_amount` mechanism instead |

Four of the eight behaviour rows are now `FIXED`; the rest stay `DEVIATION` carrying the specific
reason above rather than a shared one. Adding a `pending_amount` to the two Used Vehicle documents
is additive work that would close two more; the remaining two need decisions, not code.

---

### Job Card estimation basis: three checkboxes collapsed to one choice (2026-08-02)

**Reference:** `Job Card Creation` carries `customer_approved`, `insurance_approved` and
`insurance_claim_but_customer_approved` as three independent checkboxes, then `before_save` refuses
the save unless exactly one is ticked.

**Django:** one field, `JobCard.estimation_basis`, with those three values as choices.

**Why:** three booleans make eight combinations representable, of which the reference accepts one.
The other seven exist in the data model purely so a rule can reject them — and only rejects them at
save time, so any write that bypasses the form (an import, a fixture, a data fix) can still land
them. A choice field carries the same information with the bad states unreachable.

**Accepted.** Recorded because it is a genuine shape difference, not a rename: a caller expecting
three boolean columns will not find them. Tests:
`billing.test_gates_phase3k.EstimationBasisTests`.

---

### Service / Delivery Note feedback have no answer rows (2026-08-02)

**Reference:** `Service Feed Back` and `Delivery Note Feed Back` each carry a child table of
questions, and `before_save` refuses the save unless every `Yes/No` row has a response and every
`Ratings` row has a rating.

**Django:** `service.ServiceFeedback` and `sales.DeliveryNoteFeedback` are header-only — they hold a
job card or delivery, a submitter and free-text remarks, and no answer rows at all. The masters exist
(`masters.ServiceFeedbackQuestion`, `masters.DeliveryNoteFeedbackQuestion`) but nothing records the
answers. Only `sales.SalesFeedback` has an item table, and its rows are gated (Phase 3e).

**Why this is a deviation and not `N/A`:** the rule is trivially inapplicable — there are no rows to
check. Filing it that way would retire two rows while hiding that **service and delivery feedback is
collected as a free-text note rather than as answered questions**. The questions are configured and
never answered against a structure, so nothing can be reported on: no per-question score, no trend,
no comparison between advisors.

**Accepted, scoped as a feature.** Closing it means an answer child table on each model mirroring
`SalesFeedbackItem`, the formsets to fill them, and then the same row gate. Both behaviour rows point
here so building it closes them.

---

### Additional vehicle fittings can be removed, not just disabled (2026-08-02)

**Reference:** `New Vehicle Sales Order.before_additional_vehicle_fittings_remove` refuses the
deletion outright and sets `disabled = 1` on the row instead — an additional fitting once added is
never removed from the record, only struck out.

**Django:** `sales.AdditionalVehicleFitting` has no `disabled` field, and the row is deleted through
the ordinary inline formset.

**Why:** the reference's rule is about preserving history — a fitting that was quoted and then
dropped stays visible on the order. Django loses that. Recorded rather than implemented because the
fix is a field plus a formset change plus deciding how struck-out rows print on the order form,
which is a small feature rather than a validation rule.

**Accepted.** Behaviour row points here.

---

### Vehicle fitting lines are not linked to stock (2026-08-02)

**Resolved 2026-08-14.** Both halves are now done. The material issue landed with the fittings/outwork stock work (`sales.on_vehicle_fittings_stock`, `service.on_outwork_issue_stock`), and the totals push landed 2026-08-14: `VehicleSalesOrder.additional_fittings_amount` is recomputed from the live rows on every fitting save/delete, and `VehicleDelivery.fittings_amount` is set from the submitted `VehicleFittings` it references. Both derived, never accumulated -- a withdrawn fitting is disabled rather than deleted, so a running total would keep charging for cancelled work. See `sales/test_fitting_totals_pushback.py`.

**Reference:** `Vehicle Fittings.before_save` enforces three stock rules against a `balance_count`
carried on each row — an items row cannot exceed it, an additional-fittings row cannot exceed it, and
the two tables combined cannot exceed it for the same item code.

**Django:** the rules cannot be written, because no fitting line identifies a stock item.
`sales.VehicleFitting.item_code` and `sales.AdditionalVehicleFitting.item_code` are free-text
`CharField`s; `sales.VehicleFittingsItem.item_code` is a FK to `customers.BikeModel` — a vehicle
model, not a part. Nothing joins to `spares.SparesItem`, so there is no `StockLedger` row to read and
`balance_count` has nowhere to come from. It is `Missing` on Sales Order Fittings, Additional Vehicle
Fittings and Fitting Items in `PARITY_MATRIX.csv`.

**Why this matters beyond the rule:** fittings are physical parts that leave the godown. Phase 2c
gave Vehicle Fittings its revenue posting, so a fitting is now billed — but nothing decrements stock
for it and nothing checks stock before committing it. That is the mirror of the Counter Sale defect
this audit opened with (stock moved, revenue did not), pointing the other way: revenue moves, stock
does not.

**Closed 2026-08-03.** Done the way the entry above said it had to be — by pointing fitting lines at
a real stock item — but **additively**, which removes the data-repair step that made it feel like a
feature. `sales.VehicleFittingsItem.item` is a nullable FK to `spares.SparesItem` sitting alongside
the existing columns rather than replacing them. Rows that predate it keep NULL, keep saving, and
keep not moving stock, which is exactly what they do today; no free-text row has to be guessed at
during a migration and nothing is retroactively broken.

With a real item on the line, the rest followed:

- **Stock moves.** `on_vehicle_fittings_stock` decrements `StockLedger` on submit and gives it back
  on cancel, guarded by `stock_posted`/`stock_reversed`. Same shape as
  `spares.on_counter_sale_status_changed` — deliberately, since this document is saved several times
  across its lifecycle and would otherwise post again on each save.
- **The three reference gates are real.** `VehicleFittings.check_stock_available()` refuses a submit
  when a row exceeds stock on hand, and sums rows sharing an item/rack/bin so two individually-valid
  rows cannot exceed it together — the reference's third rule. `balance_count` is the live
  `StockLedger` figure, not a hand-typed column, which is what made the original patch-around
  pointless.
- **Checked before `super().submit()`**, so a refused submit never recognises revenue *or* moves
  stock. That ordering is the whole point: revenue and stock now move together or not at all.
- **Reachable.** `VehicleFittings` was bare-registered in admin with no item inline, so its lines —
  and therefore `item` — could never have been set from anywhere. It now has one (`sales/admin.py`).

`sales/test_fitting_stock.py`, 6 tests, covering both directions, the double-post guard, both gates,
and the legacy NULL row that must keep behaving as before.

Still true and deliberately unchanged: `sales.VehicleFitting.item_code` and
`sales.AdditionalVehicleFitting.item_code` on the sales order remain free text. Those are
pre-delivery fitting *lists*, not the document that bills and ships; the mirror-of-Counter-Sale
defect was in `VehicleFittings`, and that is what is fixed.

---

### The used-vehicle balance gate checks a number the operator types (2026-08-12)

**Found while extending the payment-collection flow, not by the parity walk** — this has no
reference counterpart, because the reference derives the figure.

`used_vehicles.UsedVehicleSale.balance_amount` and
`used_vehicles.UsedVehicleInvoice.balance_amount` are:

- **typed by the operator** — both appear in editable form field lists
  (`used_vehicles/forms.py:148` and `:228`),
- **read by two submit gates** that refuse the submit while the balance is non-zero
  (`used_vehicles/models.py:727` and `:833`, "Please pay the balance amount before submitting"),
- **read by a finance disbursement check** (`used_vehicles/models.py:649`, refusing a disbursement
  larger than the outstanding balance),
- **and computed by nothing.** Verified by grepping every assignment across the app: outside the
  field declarations there is not one.

**What that means in practice.** The gate is theatre. An operator types `0` into the balance box
and submits, whatever has actually been received. Nothing cross-checks it against payments, and the
finance disbursement limit rests on the same self-declared number. `billing.Invoice` does this
correctly for comparison — `recalculate_balance()` derives `balance_payment` from
`final_amount − advance_amount − completed payments`.

**Not fixed here, deliberately, because the fix changes behaviour on live documents.** Deriving the
balance would mean an operator who types `0` today can no longer submit until payments actually
cover the sale. That is the *correct* behaviour and the whole point of the gate, but it is a real
workflow change on documents the client is presumably already using, and it belongs to them to
schedule rather than to arrive unannounced in a patch. `allow_permission` already exists on both
models as the documented override, so the change has a designed escape hatch when it is made.

The machinery is ready: `accounts.PaymentCollectionMixin` already derives a balance from completed
payments and is in use on four documents. Pointing it at `balance_amount` with `advance_payment`
subtracted is a small change plus making the field read-only in the two forms.

---

### Spares batch / lot tracking does not exist (2026-08-12)

**Reference:** `batch` (or `batch_no`) is a `Link` field on five in-scope child tables —
`Spare Issue Alteration items Table`, `Spares Issue Return Child`, `Stock Count Items`,
`Stock Transfer Items` and `Used Vehicle Spares Issue Child` — each pointing at a Batch master.
A part is therefore identifiable not just by item code but by the lot it came from.

**Django:** there is no Batch model anywhere in the application, and no line table carries a batch
reference. Every `batch` match in the codebase is an unrelated use of the word — a *batch* of fuel
vouchers, a finance disbursement *batch*, `batch-creates` in a settings docstring.

**What it costs.** Three things a dealership normally wants become impossible rather than merely
manual:

- **Warranty claims** cannot say which lot a fitted part came from, so a manufacturer disputing a
  claim cannot be answered from the system.
- **Recalls** cannot be scoped. If a supplier reports a bad lot, there is no query that returns the
  customers who received parts from it — only "everyone who ever bought this item code".
- **Shelf life** is untracked for the stock that has it (oils, lubricants, batteries), so
  first-expiry-first-out cannot be enforced or reported on.

**Recorded, not built, and not treated as a defect.** Three reasons. All five reference rows are
`mandatory=no`, so the reference does not force batch entry either and the client's own install may
not populate it. The client has never raised it, in the corrections report or otherwise. And closing
it properly is a feature — a Batch master, a foreign key on five line tables with a migration, entry
UI on each, and the receiving/issuing logic to assign and consume lots — not a field to add.

This is the one capability difference the residue sweep of 2026-08-12 found. It is listed here so it
is a decision the client makes with the facts, rather than something they discover during a warranty
dispute.

---

### Insurance supplier prepaid/postpaid credit limits (2026-08-02)

**Reference:** `Inspay Creation.before_submit` calls `inspay_supplier_credit_balance` and refuses the
submit when a prepaid insurance supplier has less balance than the pending amount, or a postpaid one
would be pushed past its limit.

**Django:** *(corrected 2026-08-02 -- the first version of this entry said no limit exists at all,
which was wrong.)* `masters.Supplier` **does** carry `is_prepaid_supplier` and
`supplier_limit_amount`, and both are on the supplier form. What is missing is the other half: no
running balance. Nothing sums what a supplier has been billed against what they have been paid, so
there is no figure to compare the limit to, and the two fields are captured and never read -- grep
finds them in the model, the migration and the form, and nowhere else.

**Why:** this is the payables-side twin of the "No payment-collection flow" entry above. Both need
the same missing thing — a running party balance. Recorded together rather than as two unrelated
rule gaps, because building either one is most of building both.

**Accepted, scoped as a feature.**

---

### Number Plate Issue is single-party in Django (2026-08-02)

**Resolved 2026-08-14.** The premise was stale. `rto.NumberPlateIssueItem` IS the reference's party child table, one sales order per row, so the structure was never the gap -- the rule was. `NumberPlateIssueItem.clean()` now refuses the same order twice within one issue, excluding self so editing a saved row is not reported as its own duplicate. Ranged over `sales_order` rather than `order_form_id`: that is the identity our rows carry, and the stronger key. See `rto/test_plate_issue_duplicates.py`.

**Reference:** `Number Plate Issue` has a `party` child table, one row per order form, and the
`order_form_id` handler refuses both a duplicate within the table and an order form already issued a
plate on another document.

**Django:** `rto.NumberPlateIssue` is a single-party document — it links one `receipt_entry` and has
no party child table and no `order_form` field at all. The duplicate rules have nothing to range over.

**Why not `N/A`:** the shape difference is real and consequential. Issuing plates for several order
forms on one document is a batch operation the reference supports and Django does not, so the same
day's work becomes N documents instead of one, and the cross-document "already issued" check has no
column to key on.

**Accepted.** Behaviour row points here.

---

### Generate Service GST has no Django document (2026-08-02)

**Reference:** a `Generate Service GST` screen selects a submitted service invoice by chassis number
and raises a GST bill against it, gated on the customer's GSTIN being present and on the invoice date
not having passed the filing window.

**Django:** the doctype has no data model — all 24 of its field rows are `N/A` in
`PARITY_MATRIX.csv`. `service.ServiceInvoice` computes and carries its own GST at invoice time and
prints its own document, so there is no separate later step to gate.

**Why this is `N/A` and not a gap:** the reference's screen exists because its service invoice does
not itself carry GST; Django's does. The GSTIN check is subsumed (the invoice snapshots
`customer_gstin`), and the filing-window check has no operation to attach to, because there is no
retroactive generate step. The one genuinely absent capability is *re-issuing* a GST bill after the
fact, which Django has no equivalent of by design.

---

### Delivery does not seed the first-service follow-up list (2026-08-02)

**Resolved 2026-08-14.** `VehicleDelivery.submit()` now calls `seed_first_service_enquiry()`, creating the `CustomerVehicle` if needed and raising a `ServiceEnquiry` tagged with `source_delivery`; `cancel()` closes only the entries carrying that tag, so a walk-in enquiry for the same vehicle is left alone. Seeding runs after `super().submit()` and never blocks -- the vehicle has physically gone. See `sales/test_delivery_seeds_service.py`.

**Reference:** `New Vehicle Delivery Note.on_submit` calls two methods —
`delivery_based_stock_update` **and** `service_enquiry_list_insert`, which creates a Service Enquiry
for the vehicle just handed over so it enters the first-service follow-up list.

**Django:** the stock half is covered. The service-enquiry half does not exist — the only place
`service.ServiceEnquiry` is created anywhere in the codebase is a CSV bulk-import view
(`service/_gap14_31_views.py:110`). Nothing links a delivery to a service enquiry.

**Consequence:** the service department never learns a vehicle was delivered. First-service follow-up
is whatever someone remembers to type in, and the enquiry-to-appointment-to-job-card funnel starts
empty for every new vehicle sold.

**Why recorded rather than fixed here:** `ServiceEnquiry` requires `created_by` and `status_master`,
and `status_master` is a FK to a master table with no guaranteed default row. A `post_save` signal
that creates one would crash delivery submission on any install where that master is unseeded —
turning a missing follow-up into a blocked sale. Closing it properly needs a decided default status
and a seed migration, which is a small feature rather than a signal.

**How this was found, and what it says about the rest:** the `on_submit` row for this doctype was
verdicted `ENFORCED` in Phase 2b citing the stock update, and the second method in the same hook was
not looked at. The verdict was half right and read as complete. Every `ENFORCED` submit-effect whose
hook calls more than one server method carries that risk; the ones calling a single method do not.

---

### Outwork spares never leave stock (2026-08-02)

**Resolved 2026-08-14.** `service.on_outwork_issue_stock` and `used_vehicles.on_uv_outwork_issue_stock` decrement the godown on submit and restore it on cancel, with `stock_posted`/`stock_reversed` guards so repeated saves cannot post twice. See `service/test_outwork_stock.py`.

**Reference:** `Outwork Entry Issue.before_submit` and its used-vehicle twin call
`stock_count_update` — parts sent out to an external vendor are decremented from the godown, and the
message "Stock Count Updated Successfully" confirms it.

**Django:** neither module moves stock for outwork spares. `service.OutworkSpareItem` and
`used_vehicles.UsedVehicleOutworkSpareItem` appear in no signal and no ledger write; the only
`post_save` on either issue document advances the job card's status. Grep across the repo finds them
in migrations, forms and admin only.

**Consequence:** parts physically leave the godown for a vendor and the ledger does not know. Stock
on hand overstates by everything currently out at outwork, so re-order points fire late and a
stock-take never reconciles. This is the same class of defect as the Counter Sale gap this audit
opened with, on a different document.

**Why recorded rather than fixed here:** the return leg matters as much as the issue leg. Decrementing
on issue without crediting back on `Outwork Entry Return` — for the parts the vendor did not consume
— would replace an overstatement with an understatement. Both legs plus the cancel reversal are one
change, and `OutworkSpareItem` has no rack/bin to post against, unlike every other stock movement in
`spares.StockLedger`. Sized as a feature; both behaviour rows point here.

---

### Appointments do not advance the enquiry (2026-08-02)

**Resolved 2026-08-14.** `SalesAppointment.submit()` moves the enquiry to FOLLOW_UP unless it is already CONVERTED or LOST, and `ServiceAppointment.save()` moves an OPEN enquiry to SCHEDULED on creation only -- re-saving a booking must not reopen an enquiry somebody has since closed. The same submit also raises the `SalesFeedback` form, one per appointment. See `sales/test_followup_loop.py`.

**Reference:** `Sales Appoinment Booking` and `Service Appoinment Booking` both call
`sales_enquiry_status_update` / `service_enquiry_status_update` on `after_save` *and* on
`before_submit` — booking an appointment moves the originating enquiry out of its open state.

**Django:** no signal or method connects either appointment model to its enquiry's status. The FKs
exist (`SalesAppointment.enquiry`, `ServiceAppointment.service_enquiry`) and nothing reads them for
this purpose.

**Consequence:** enquiries stay open after they have been actioned. The open-enquiry list is the
sales and service follow-up worklist, so it grows without bound and the team loses the ability to
tell a genuinely untouched enquiry from one already booked.

**Accepted, scoped.** The fix is two `post_save` signals mirroring the pattern already used for job
card stages (`_advance_job_card_status`), plus a decision on which status value each transition
targets — `masters.EnquiryStatusMaster` is a configurable table, so the target cannot be hardcoded
without picking a convention. Four behaviour rows point here.

---

### Fuel bunks and suppliers are separate, unlinked tables (2026-08-02)

**Resolved 2026-08-14.** `masters.BunkName.supplier` links the two, assigned on creation only so renaming a bunk cannot move its payment history to another party, and a bunk billed through a parent company keeps the supplier chosen for it. Uses `filter().first()` rather than `get_or_create` because `Supplier.supplier_name` is not unique -- the first version 500'd the bunk form the moment two suppliers shared a name. See `masters/test_bunk_supplier_link.py`.

**Reference:** `Bunk Name.before_save` calls `bunk_supplier_create` / `add_new_supplier` — creating a
fuel bunk also creates the Supplier record that fuel purchases are billed and paid against.

**Django:** `masters.BunkName` holds a name, a mobile number and an active flag. `masters.Supplier`
is a separate table. **Nothing joins them.** `accounts.FuelSlip.bunk_name` points at `BunkName`;
`accounts.FuelSupplierPayment.supplier` points at `Supplier`.

**Consequence, and it is immediate:** Phase 3o gave `FuelSupplierPayment` its ledger posting, so fuel
payments now discharge a payable — but the fuel slips that created that payable are recorded against
a bunk, and the payment against a supplier, with no key in common. Nothing can reconcile what was
drawn from a bunk against what was paid to it. Both halves work and neither meets the other.

**Accepted, scoped.** The fix is a FK from `BunkName` to `Supplier` (or a merge of the two), plus a
data step for existing bunks. Recorded rather than done because deciding which of the two tables is
the survivor is a modelling call, not a bug fix.

---

### Used-vehicle stock appears from the invoice, never from the receipt (2026-08-02)

**Reference:** `Used_vehicle_insert` is called from **both** `Used Vehicle Purchase Receipt` and
`Used Vehicle Purchase Invoice`, so vehicles become available stock at whichever document comes
first.

**Django:** only the invoice is wired — `on_used_vehicle_purchased` fires on
`UsedVehiclePurchaseInvoice`. `UsedVehiclePurchaseReceipt` records a purchase order, supplier, target
warehouse and quantities, and has no signal at all.

**Consequence:** a goods receipt without a following invoice leaves the vehicles invisible to stock —
physically on the forecourt, absent from the system. Whether that matters depends on whether the
business ever receipts before invoicing, which is a question about their process, not about the code.

**Pattern, not an isolated case.** This is the third "capability exists, trigger document differs"
finding: register numbers are seeded from Used Vehicle Master Settings rather than the purchase
invoice (Phase 3o), and the same is true here. Each is harmless if the wired document is always used
and silent if it is not. Worth resolving as one question — *which document is the system of record
for used-vehicle stock arriving?* — rather than three separate patches.

---

### Supplier Quote does not become a Purchase Order; enquiries get no feedback form (2026-08-02)

**Resolved 2026-08-14.** Both halves closed. `SupplierQuote.convert_to_purchase_order()` copies the quoted lines onto a new order, idempotent on `PurchaseOrder.supplier_quote` so one quote cannot raise two orders, and is reachable from a Raise Purchase Order button on the quote. The feedback form is raised by `SalesAppointment.ensure_feedback_form()`. See `spares/test_quote_to_order.py` and `sales/test_followup_loop.py`.

Two document-creation effects with no Django equivalent, recorded together because they are the same
kind of absence — a downstream document the reference raises automatically and Django never raises at
all.

**`Supplier Quote.before_submit` → `quote_to_purchase_order`.** Accepting a supplier's quote turns it
into a Spares Purchase Order. Django has both `spares.SupplierQuote` and `spares.PurchaseOrder`, and
nothing converts one into the other — `PurchaseOrder.objects.create` appears in no non-test code.
Quoting and ordering are separate manual acts, so the quantities and prices agreed on the quote are
re-keyed onto the order, or diverge from it.

**`Sales Enquiry Form.before_submit` → `feedback_form_create`.** Submitting an enquiry raises the
feedback form the follow-up call is recorded against. `sales.SalesFeedback` is only ever created by
hand.

**Why these matter together:** with the Phase 3p finding that appointments do not advance the
enquiry, and the Phase 3m finding that service and delivery feedback have no answer rows, the whole
sales-and-service follow-up loop is unwired end to end — enquiries are not closed by booking, no
feedback form is raised, and two of the three feedback documents cannot record an answer. Each looked
like a small gap on its own.

**Accepted, scoped as one piece of work** rather than four, because the value only appears when the
loop closes.
