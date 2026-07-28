# Deviations Queue Fix Pass — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close every genuinely fixable item in `docs/audit/DEVIATIONS.md`'s open queue — starting with the two flagged high-priority findings (GST hardcoding repeated across Spares/Used Vehicles/VAS; Used Vehicle duplicate-registration stock-overwrite risk) — with real TDD'd fixes, not narrative claims.

**Architecture:** Most of these fixes are small, targeted corrections to existing models/forms/signals — the codebase already has the *right* patterns established (the `split_gst()` helper, the `recompute_total_from_items()` helper, the `DocStatusMixin` lifecycle, the RC-Hand-Over-style `clean()` gate) — the bugs are places those patterns weren't applied consistently. Each task closes one gap using the pattern that already works elsewhere in this codebase, cited by commit where relevant.

**Tech Stack:** Django 6.0.7 / Python 3.12, existing app structure (`spares`, `used_vehicles`, `vas`, `sales`, `rto`, `billing`, `service`, `accounts`).

## Global Constraints

- Every fix follows TDD: failing test first, then the minimal fix, then green, then commit.
- No `Co-Authored-By: Claude` trailer in any commit message — standing project requirement.
- GST/tax calculation must go through `billing.models.split_gst(gst_amount, customer=None)` — it is already duck-typed on `.state` (uses `getattr(customer, 'state', '')`), so it works correctly with any object that has a `.state` attribute, not literally only `customers.Customer` — e.g. `masters.Supplier` also has a `.state` field and can be passed directly.
- Full regression floor, must stay green throughout: `python manage.py test` (195 tests as of the last audit pass) and `python manage.py test e2e` (10 tests).
- **Explicitly out of scope for this plan** — these are real, documented, correctly-NOT-attempted-as-quick-fixes because they require a schema/architecture change touching many call sites, not a same-plan patch. Do not expand scope into these without a separate planning pass:
  - Multi-invoice payment allocation (`Customer Payment.customer_items`)
  - Chart-of-Accounts / Bank / Mode-of-Payment master data
  - Accounts-payable / Supplier Payment tracking
  - Manual Journal Entry full approval-gate + docstatus/cancel/amend lifecycle rework
  - Form 20 Creation / Registration No Creation batch-document (header + child table) restructure
  - Role & Permission architecture (single-role→multi-role, module-bucket→per-DocType permissions)
  - `jobcard_status_update`'s manual override — removing/restricting it needs a client conversation about whether managers legitimately need this escape hatch, not a unilateral removal
  - Used Vehicle Sales Finance Submittable+disbursement-validation rework (would need its own DocStatusMixin migration)
  - `Vehicle List.price_lists` Sales Order price-list validation (needs `CustomerPrice` wired into the whole sales flow, a genuinely large feature)
  - `Vehicle List.vehicle_code` spares-vs-mistake distinguishing flag (ambiguous product decision, not a bug)
  - Cosmetic/low-impact items (naming series, phone-number snapshot, etc.) — low value, defer to a dedicated cleanup pass

---

## File Structure

| File | Purpose |
|---|---|
| `spares/models.py` (modify) | GST centralization on `PurchaseInvoiceItem`, `TaxChargeLine`, `SparesIssueAlterationItem`, `ServiceSparesIssueReturnItem`/warranty-claim lines. |
| `used_vehicles/models.py` (modify) | `UsedVehicleInvoice.recompute_totals()` (GST via `split_gst`), duplicate-registration guard in `on_used_vehicle_purchased`, `UsedVehiclePurchaseInvoice.recompute_totals()` for `grand_total`. |
| `used_vehicles/views.py` (modify) | Call the new `recompute_totals()` after item formset saves; surface the duplicate-registration rejection as a form error. |
| `vas/models.py` (modify) | `branch` field + GST centralization + duplicate-`sales_order`-per-type guard on `AMCPackage`/`RSAPackage`/`ProtectionPlusPackage`. |
| `vas/forms.py` (modify) | Expose the new `branch` field; add the duplicate-`sales_order` `clean()` guard. |
| `sales/models.py` (modify) | `VehicleSalesOrder.save()` re-syncs `gst_category` on every save, not just when blank; `Exchange Vehicle` finance-details fields. |
| `sales/forms.py` (modify) | Expose new Exchange Vehicle finance fields. |
| `accounts/models.py` (modify) | `Branch.allow_without_enquiry_form` field; `CompanySettings.gl_backdating_days` field. |
| `sales/forms.py` (modify, same file as above) | `VehicleSalesOrderForm.clean()` — conditionally require `enquiry` based on the order's branch. |
| `billing/forms.py` (modify) | `JournalEntryForm.clean_entry_date()` — enforce the backdating window. |
| `rto/models.py` (modify) | `RCBookIssue.rc_book_creation` becomes nullable + conditionally required; `RegistrationNoCreation.form20` validated as submitted-only. |
| `rto/forms.py` (modify) | Matching `clean()` updates for both. |
| `service/models.py` (modify) | `JobCard.recompute_totals`-style stage-order precondition helper; `_advance_job_card_status` gains an order check. |
| `service/views.py` (modify) | Each stage-create view (`bay_in_create`, `bay_out_create`, etc.) calls the new precondition check. |

---

## Task 1: GST centralization — Spares (PurchaseInvoiceItem + TaxChargeLine family)

**What was actually found:** `spares/models.py` — `PurchaseInvoiceItem.save()` (confirmed by direct read) computes `sgst_amount`/`cgst_amount`/`total` from hardcoded `sgst`/`cgst` fields defaulting to 9% each, with no `split_gst()` call and no IGST branch. `TaxChargeLine` (the abstract base for `PurchaseOrderTax`/`PurchaseInvoiceTax`/`SupplierQuoteTax`) similarly has no centralized tax logic.

**Files:**
- Modify: `spares/models.py` (`PurchaseInvoiceItem.save()`)
- Test: `spares/tests.py`

**Interfaces:**
- Consumes: `billing.models.split_gst(gst_amount, customer=None)`.
- Produces: `PurchaseInvoiceItem.save()` now derives `sgst_amount`/`cgst_amount` (and a new `igst_amount` field) from `CompanySettings`-configured rates via `split_gst`, using the invoice's `Supplier` as the counterparty (Supplier has a `.state` field, and `split_gst` is duck-typed on `.state` — confirmed by reading `billing/models.py:split_gst`).

- [ ] **Step 1: Read the exact current model shape first**

Run: `grep -n "class PurchaseInvoiceItem" -A 25 spares/models.py` and `grep -n "class PurchaseInvoice\b" -A 15 spares/models.py` (to find the FK path to `Supplier`). Confirm the exact fields before writing the test — this plan's citations were verified while writing it, but re-confirm since other tasks in this same plan may touch nearby lines.

- [ ] **Step 2: Write the failing test**

Add to `spares/tests.py`:

```python
class PurchaseInvoiceItemGSTCentralizedTests(TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.cgst_rate = Decimal('6')
        settings_.sgst_rate = Decimal('6')
        settings_.state = 'Tamil Nadu'
        settings_.save()

    def test_intrastate_supplier_uses_company_configured_rate(self):
        from masters.models import Supplier, Warehouse
        from spares.models import SparesItem, PurchaseInvoice, PurchaseInvoiceItem

        supplier = Supplier.objects.create(supplier_name='Intrastate Supplier', state='Tamil Nadu')
        warehouse = Warehouse.objects.create(warehouse_name='Main Store')
        item = SparesItem.objects.create(item_code='GST-TEST-1', item_name='Test Part', hsn_code='1234')
        invoice = PurchaseInvoice.objects.create(supplier=supplier, invoice_date='2026-08-01', invoice_number='GST-TEST-PI-1')
        line = PurchaseInvoiceItem.objects.create(
            invoice=invoice, item=item, warehouse=warehouse, quantity=Decimal('10'), rate=Decimal('100'),
        )
        line.refresh_from_db()
        # 10 * 100 = 1000 base; 6%+6% = 120 total split evenly
        self.assertEqual(line.sgst_amount, Decimal('60.00'))
        self.assertEqual(line.cgst_amount, Decimal('60.00'))

    def test_interstate_supplier_gets_igst_not_cgst_sgst(self):
        from masters.models import Supplier, Warehouse
        from spares.models import SparesItem, PurchaseInvoice, PurchaseInvoiceItem

        supplier = Supplier.objects.create(supplier_name='Interstate Supplier', state='Karnataka')
        warehouse = Warehouse.objects.create(warehouse_name='Main Store 2')
        item = SparesItem.objects.create(item_code='GST-TEST-2', item_name='Test Part 2', hsn_code='1234')
        invoice = PurchaseInvoice.objects.create(supplier=supplier, invoice_date='2026-08-01', invoice_number='GST-TEST-PI-2')
        line = PurchaseInvoiceItem.objects.create(
            invoice=invoice, item=item, warehouse=warehouse, quantity=Decimal('10'), rate=Decimal('100'),
        )
        line.refresh_from_db()
        self.assertEqual(line.sgst_amount, Decimal('0.00'))
        self.assertEqual(line.cgst_amount, Decimal('0.00'))
        self.assertEqual(line.igst_amount, Decimal('120.00'))
```

(Check `PurchaseInvoice`'s actual required fields via Step 1's grep before running this — add any missing required field to the `PurchaseInvoice.objects.create(...)` calls above; the exact field set wasn't fully re-verified while writing this plan.)

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test spares.tests.PurchaseInvoiceItemGSTCentralizedTests -v 2`
Expected: FAIL — the interstate test fails first since there's no `igst_amount` field yet (`AttributeError`), and even after adding the field, both tests fail because `sgst_amount`/`cgst_amount` currently come from the hardcoded 9%/9% fields, not the company-configured 6%/6% rate.

- [ ] **Step 4: Add the migration and fix the model**

Add an `igst_amount` field and rewrite `save()`:

```python
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
```

(Add this field declaration next to the existing `sgst_amount`/`cgst_amount` fields — read the exact current field order from Step 1 before inserting.)

```python
    def save(self, *args, **kwargs):
        from decimal import Decimal
        from billing.models import split_gst
        is_new = self.pk is None
        self.amount = self.quantity * self.rate
        gst_total = self.amount * (self.sgst + self.cgst) / Decimal('100')
        self.cgst_amount, self.sgst_amount, self.igst_amount = split_gst(
            gst_total, customer=self.invoice.supplier
        )
        self.total = self.amount + self.sgst_amount + self.cgst_amount + self.igst_amount
```

(This keeps `sgst`/`cgst` as the rate-percent fields feeding the total GST rate — matches the existing shape rather than switching to `CompanySettings.cgst_rate`/`sgst_rate` directly, since those percent fields may be independently editable per-line in the reference. If Step 1's re-read shows the reference intends the *company's* configured rate to override the per-line `sgst`/`cgst` percent fields entirely — check `reference_erp_spec/13_Spares_Purchase.md` for the Purchase Invoice Item tax fields — switch to `gst_total = self.amount * (CompanySettings.get_instance().cgst_rate + CompanySettings.get_instance().sgst_rate) / Decimal('100')` instead. Note which approach was taken in the commit message.)

Run: `python manage.py makemigrations spares -n add_purchase_invoice_item_igst`

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test spares.tests.PurchaseInvoiceItemGSTCentralizedTests -v 2`
Expected: PASS.

- [ ] **Step 6: Run the full spares + billing suite**

Run: `python manage.py test spares billing`
Expected: all pass, no regressions.

- [ ] **Step 7: Commit**

```bash
git add spares/models.py spares/migrations/ spares/tests.py
git commit -m "fix: PurchaseInvoiceItem GST now centralized through split_gst, adds IGST support"
```

---

## Task 2: GST centralization — Spares (SparesIssueAlterationItem, ServiceSparesIssueReturnItem, warranty-claim lines)

**What was actually found:** `SparesIssueAlterationItem.sgst`/`.cgst` (hardcoded 9%/9%, no `save()` computation at all shown in the model) and the corresponding fields on `ServiceSparesIssueReturnItem` and the warranty-claim line model. These lines are linked to a `job_card` (or `used_vehicle_job_card`), not directly to a `Customer` — there is no state/counterparty context available at spares-issue time (the actual customer-facing GST determination happens later, at Service Invoice time). This matches the DEVIATIONS.md finding's own note that the reference's equivalent child doctypes also have no `igst` field — this is an internal-consistency fix (use the company's configured rate split via `split_gst(gst_total, customer=None)`, which correctly falls back to an intrastate CGST/SGST split), not a full per-transaction IGST implementation.

**Files:**
- Modify: `spares/models.py` (`SparesIssueAlterationItem`, `ServiceSparesIssueReturnItem`'s item model — confirm the exact class name via Step 1)
- Test: `spares/tests.py`

- [ ] **Step 1: Read the exact current shape of both models**

Run: `grep -n "class SparesIssueAlterationItem" -A 20 spares/models.py` and search for the `ServiceSparesIssueReturnItem`/warranty-claim line class near line 1187/1261/1482 (line numbers from the original audit — re-confirm via `grep -n "sgst\|cgst" spares/models.py`, since earlier tasks in this plan may have shifted line numbers). Identify whether each has its own `save()` method computing a total, or relies on the parent document's `save()`/a signal instead.

- [ ] **Step 2: Write the failing test**

Add to `spares/tests.py` (adapt field names to what Step 1 actually found — this is deliberately less prescriptive than Task 1 since the exact model shape needs confirming first):

```python
class SparesIssueAlterationGSTCentralizedTests(TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.cgst_rate = Decimal('6')
        settings_.sgst_rate = Decimal('6')
        settings_.save()

    def test_line_gst_uses_company_configured_rate_not_hardcoded_nine(self):
        # Build the minimal real object graph SparesIssueAlterationItem needs
        # (SparesIssueAlteration -> a job_card, per Step 1's findings) and
        # confirm cgst_amount/sgst_amount reflect 6%/6%, not 9%/9%.
        # Fill in the exact construction using the real required fields
        # found in Step 1 before running this test.
        pass
```

(This step's test body is intentionally a scaffold — Step 1 must run first to know `SparesIssueAlteration`'s exact required-field set (`job_card` construction needs a real `service.JobCard`, which itself needs a real `customer_vehicle`) before a runnable test can be written. Replace the `pass` body with a real test following Task 1's exact assertion style — `assertEqual` on computed `cgst_amount`/`sgst_amount` against the 6%/6% company rate — once the object graph is confirmed.)

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test spares.tests.SparesIssueAlterationGSTCentralizedTests -v 2`
Expected: FAIL — either an error building the fixture (fix the test first) or, once the fixture is right, a real assertion failure showing 9%/9% math instead of 6%/6%.

- [ ] **Step 4: Fix both models**

Apply the same `split_gst(gst_total, customer=None)` pattern from Task 1 to both `SparesIssueAlterationItem` and the `ServiceSparesIssueReturnItem`/warranty-claim line model's tax computation (wherever it currently lives — a `save()` method on the item, or a signal on the parent). Add `igst_amount` fields to both if going through the same pattern as Task 1 (for consistency, even though `customer=None` means IGST will always come out zero for these — this keeps the shape identical across every GST-bearing spares model, which matters for the next engineer reading this code).

Run: `python manage.py makemigrations spares -n add_igst_to_spares_issue_and_service_return`

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test spares.tests.SparesIssueAlterationGSTCentralizedTests -v 2`
Expected: PASS.

- [ ] **Step 6: Run the full spares + service suite**

Run: `python manage.py test spares service`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add spares/models.py spares/migrations/ spares/tests.py
git commit -m "fix: Spares Issue Alteration and Service Spares Issue Return GST now centralized through split_gst"
```

---

## Task 3: GST centralization — Used Vehicle Invoice

**What was actually found:** `used_vehicles.UsedVehicleInvoice` has a single collapsed `gst_amount` field (`used_vehicles/models.py`, confirmed by direct read) with no `cgst`/`sgst` split and no `save()`/`clean()` computation tying it to `subtotal` at all — it's exactly the same shape `billing.Invoice` was in before the corrections-report plan's Task 5 fix (`e79e25f`, `Invoice.recompute_totals()`). `UsedVehicleInvoice.sale` links to `UsedVehicleSale`, which has a real `customer` FK (`used_vehicles/models.py:392`, confirmed `ForeignKey('customers.Customer', ...)`).

**Files:**
- Modify: `used_vehicles/models.py` (add `UsedVehicleInvoice.recompute_totals()`, mirroring `billing.Invoice.recompute_totals()` from commit `e79e25f`)
- Modify: `used_vehicles/views.py` (call it after the items formset saves — find the exact view names via `grep -n "def.*invoice_create\|def.*invoice_update" used_vehicles/views.py`)
- Test: `used_vehicles/tests.py`

**Interfaces:**
- Consumes: `accounts.utils.recompute_total_from_items`, `billing.models.split_gst`.
- Produces: `UsedVehicleInvoice.recompute_totals()` — sums line items (find the exact related item model/field via `grep -n "class UsedVehicleInvoice" -A 5 used_vehicles/models.py` and its `related_name='items'` child, if one exists; if `UsedVehicleInvoice` has no line-items child table at all, this task instead computes GST directly from `subtotal` using `split_gst(subtotal * rate / 100, customer=self.sale.customer)`, matching the simpler pre-item-table shape `InvoiceForm.clean()` used before Task 5's fix — check which shape actually applies before writing the method).

- [ ] **Step 1: Confirm whether UsedVehicleInvoice has line items**

Run: `grep -n "UsedVehicleInvoice" used_vehicles/models.py | grep -i "related_name\|ForeignKey"` to check for a child item model. This determines which of the two `recompute_totals()` shapes below to implement.

- [ ] **Step 2: Write the failing test**

Add to `used_vehicles/tests.py`:

```python
class UsedVehicleInvoiceGSTCentralizedTests(TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.cgst_rate = Decimal('6')
        settings_.sgst_rate = Decimal('6')
        settings_.state = 'Tamil Nadu'
        settings_.save()

    def test_interstate_customer_gets_igst(self):
        from customers.models import Customer
        from used_vehicles.models import UsedVehicleSale, UsedVehicleInvoice

        customer = Customer.objects.create(full_name='Interstate UV Customer', phone='9000000100', state='Karnataka')
        # Build the minimal real UsedVehicleSale this invoice needs —
        # confirm the exact required fields via `grep -n "class UsedVehicleSale" -A 30 used_vehicles/models.py`
        # before writing this fixture.
        sale = UsedVehicleSale.objects.create(customer=customer, ...)
        invoice = UsedVehicleInvoice.objects.create(sale=sale, subtotal=Decimal('10000'), invoice_date='2026-08-01')
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertGreater(invoice.gst_amount, Decimal('0'))
        # Confirm IGST-only via split_gst's own contract (Task 1's pattern): if
        # UsedVehicleInvoice gains cgst_amount/sgst_amount/igst_amount fields in
        # Step 3, assert cgst_amount == sgst_amount == 0 and igst_amount == gst_amount here.
```

(The `UsedVehicleSale.objects.create(customer=customer, ...)` call has a literal `...` placeholder — this MUST be filled with the real required fields before running; find them via the grep command in the comment above. Do not run this test with the placeholder still present.)

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test used_vehicles.tests.UsedVehicleInvoiceGSTCentralizedTests -v 2`
Expected: FAIL with `AttributeError: 'UsedVehicleInvoice' object has no attribute 'recompute_totals'`.

- [ ] **Step 4: Implement recompute_totals()**

If Step 1 found no line-item child table (the simpler case, matching `InvoiceForm.clean()`'s pre-Task-5 shape):

```python
    def recompute_totals(self):
        from decimal import Decimal
        from accounts.models import CompanySettings
        from billing.models import split_gst
        if self.subtotal > Decimal('0'):
            try:
                rate = Decimal(str(CompanySettings.get_instance().gst_rate or 18))
            except Exception:
                rate = Decimal('18')
            gst_total = (self.subtotal * rate / Decimal('100')).quantize(Decimal('0.01'))
        else:
            gst_total = Decimal('0')
        # split_gst returns (cgst, sgst, igst) — UsedVehicleInvoice only has one
        # collapsed gst_amount field, so sum the split back into it; this keeps
        # the total GST liability correct even though the CGST/SGST/IGST
        # breakdown itself isn't separately stored (matches the model's
        # existing single-field shape — do not add new fields unless Step 1
        # found a genuine display need for the breakdown).
        cgst, sgst, igst = split_gst(gst_total, customer=self.sale.customer)
        self.gst_amount = cgst + sgst + igst
        self.final_amount = self.subtotal + self.gst_amount - (self.discount_amount or Decimal('0'))
        self.save(update_fields=['gst_amount', 'final_amount'])
```

- [ ] **Step 5: Wire it into the create/update views**

Find `used_vehicles/views.py`'s invoice create/update functions (via Step 1's earlier grep) and call `invoice.recompute_totals()` after the invoice is saved, following the exact placement pattern from `billing/views.py`'s `invoice_create`/`invoice_update` (commit `e79e25f`).

- [ ] **Step 6: Run it to verify it passes**

Run: `python manage.py test used_vehicles.tests.UsedVehicleInvoiceGSTCentralizedTests -v 2`
Expected: PASS.

- [ ] **Step 7: Run the full used_vehicles + billing suite**

Run: `python manage.py test used_vehicles billing`
Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add used_vehicles/models.py used_vehicles/views.py used_vehicles/tests.py
git commit -m "fix: Used Vehicle Invoice GST now centralized through split_gst, IGST-aware"
```

---

## Task 4: GST centralization — VAS (AMC/RSA/Protection Plus)

**What was actually found:** `AMCPackage`/`RSAPackage`/`ProtectionPlusPackage` (`vas/models.py`) all have identical `amount`/`gst_amount`/`without_gst_amount` fields with zero computation logic — no `save()` derivation, no `split_gst()` usage. Each links to `customer_vehicle` (`customer_vehicles.CustomerVehicle`), which has a real `.customer` FK, so the counterparty for IGST purposes is reachable via `self.customer_vehicle.customer`.

**Files:**
- Modify: `vas/models.py` (all three package models)
- Test: `vas/tests.py`

**Interfaces:**
- Produces: `AMCPackage.recompute_gst()`/`RSAPackage.recompute_gst()`/`ProtectionPlusPackage.recompute_gst()` (or a single shared mixin method, your call on whether the three models are similar enough to warrant a shared base class method — they currently are NOT a shared base class, only `DocStatusMixin` is shared, so either add the method three times identically or extract a small shared helper function in `vas/models.py` module scope and call it from all three `save()`s).

- [ ] **Step 1: Confirm the base-amount-vs-total-amount semantics from the reference spec BEFORE writing any calculation**

This is a genuine ambiguity that must be resolved from the source, not guessed: read `reference_erp_spec/18_Sales_Form.md` lines 11776-11789 (RSA), 12072-12089 (AMC), 12354-12382 (Protection Plus) — these are the exact client-script sections DEVIATIONS.md cites for this finding. Determine: is `amount` the tax-inclusive total the customer pays (with `without_gst_amount`/`gst_amount` back-derived from it), or is `amount` the pre-tax base (with `gst_amount` computed forward and `without_gst_amount` just echoing `amount`)? Write down which one the reference script actually does before proceeding to Step 2 — this determines the exact formula.

- [ ] **Step 2: Write the failing test** (using whichever semantics Step 1 confirmed — this example assumes `amount` is the pre-tax base; invert the formula if Step 1 found the opposite)

Add to `vas/tests.py`:

```python
class AMCPackageGSTCentralizedTests(TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.cgst_rate = Decimal('9')
        settings_.sgst_rate = Decimal('9')
        settings_.state = 'Tamil Nadu'
        settings_.save()

    def test_gst_amount_computed_from_company_rate_not_left_at_zero(self):
        # Build the minimal real CustomerVehicle -> Customer chain AMCPackage
        # needs — confirm exact required fields via
        # `grep -n "class CustomerVehicle" -A 20 customer_vehicles/models.py`
        # before writing this fixture.
        ...
        package = AMCPackage.objects.create(customer_vehicle=cv, amount=Decimal('1000'))
        package.refresh_from_db()
        self.assertGreater(package.gst_amount, Decimal('0'))
        self.assertEqual(package.without_gst_amount, Decimal('1000'))  # if Step 1 confirmed amount=base
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test vas.tests.AMCPackageGSTCentralizedTests -v 2`
Expected: FAIL — `gst_amount` stays at its default `0`.

- [ ] **Step 4: Implement the fix on all three models**

Using Step 1's confirmed semantics, add to each model's `save()` (or a shared module-level helper called from each):

```python
    def save(self, *args, **kwargs):
        # ... existing pre-save logic stays first ...
        if self.amount is not None:
            from billing.models import split_gst
            from accounts.models import CompanySettings
            rate = (CompanySettings.get_instance().cgst_rate or 0) + (CompanySettings.get_instance().sgst_rate or 0)
            gst_total = (self.amount * rate / 100).quantize(Decimal('0.01'))
            cgst, sgst, igst = split_gst(gst_total, customer=self.customer_vehicle.customer)
            self.gst_amount = cgst + sgst + igst
            self.without_gst_amount = self.amount
        super().save(*args, **kwargs)
```

(Apply the equivalent block to `RSAPackage.save()` and `ProtectionPlusPackage.save()` — each already has its own `save()` or inherits the default; add one if missing, following the exact same computation.)

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test vas.tests.AMCPackageGSTCentralizedTests -v 2`
Expected: PASS. Write and run the equivalent tests for `RSAPackage`/`ProtectionPlusPackage` (same pattern, different fixture setup fields).

- [ ] **Step 6: Run the full vas suite**

Run: `python manage.py test vas`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add vas/models.py vas/tests.py
git commit -m "fix: AMC/RSA/Protection Plus GST now centralized through split_gst"
```

---

## Task 5: Used Vehicle duplicate registration/chassis/engine-number guard

**What was actually found:** `used_vehicles/models.py`'s `on_used_vehicle_purchased` signal calls `UsedVehicleRegisterNo.objects.update_or_create(registration_no=item.registration_no, defaults={...'stock_status': AVAILABLE...})` with no pre-check — a re-submitted Purchase Invoice reusing an already-used registration number silently overwrites the existing row's vehicle/color/chassis/engine/branch data and force-resets `stock_status` back to `AVAILABLE`, even if the existing record was `SOLD`.

**Files:**
- Modify: `used_vehicles/models.py` (`on_used_vehicle_purchased` signal)
- Test: `used_vehicles/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `used_vehicles/tests.py`:

```python
class DuplicateRegistrationNoGuardTests(TestCase):

    def test_resubmitting_a_purchase_invoice_with_an_already_sold_registration_no_is_rejected(self):
        from django.core.exceptions import ValidationError
        from used_vehicles.models import UsedVehicleRegisterNo, UsedVehiclePurchaseInvoice, UsedVehiclePurchaseInvoiceItem
        from accounts.models import User

        user = User.objects.create_superuser(username='dup_reg_admin', email='dupreg@example.com', password='Test-Pass-123!')

        existing = UsedVehicleRegisterNo.objects.create(
            registration_no='TN09AB1234', chassis_no='CHASSIS-ORIGINAL', engine_no='ENGINE-ORIGINAL',
            stock_status=UsedVehicleRegisterNo.StockStatus.SOLD,
        )

        # Build a second Purchase Invoice reusing the same registration_no —
        # confirm the exact required fields for UsedVehiclePurchaseInvoice and
        # UsedVehiclePurchaseInvoiceItem via
        # `grep -n "class UsedVehiclePurchaseInvoice\b" -A 20 used_vehicles/models.py`
        # before writing this fixture.
        invoice = UsedVehiclePurchaseInvoice.objects.create(...)
        item = UsedVehiclePurchaseInvoiceItem.objects.create(
            invoice=invoice, registration_no='TN09AB1234', chassis_no='CHASSIS-DIFFERENT', engine_no='ENGINE-DIFFERENT', ...
        )

        with self.assertRaises(ValidationError):
            invoice.submit(user)

        existing.refresh_from_db()
        # The existing SOLD record must NOT have been overwritten
        self.assertEqual(existing.chassis_no, 'CHASSIS-ORIGINAL')
        self.assertEqual(existing.stock_status, UsedVehicleRegisterNo.StockStatus.SOLD)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test used_vehicles.tests.DuplicateRegistrationNoGuardTests -v 2`
Expected: FAIL — no `ValidationError` is raised, and `existing.chassis_no`/`.stock_status` end up overwritten with the new invoice's data.

- [ ] **Step 3: Fix the signal**

Replace the unconditional `update_or_create` in `on_used_vehicle_purchased`:

```python
@receiver(post_save, sender=UsedVehiclePurchaseInvoice)
def on_used_vehicle_purchased(sender, instance, **kwargs):
    """Submitting a Purchase Invoice makes its line-item register numbers
    available stock, mirroring sales.VehicleAllotment's save()-side-effect
    convention from Phase 1. Rejects reusing a registration number that's
    already SOLD or RESERVED, to prevent silently overwriting an existing
    vehicle's stock record — the reference server's before_save script
    (register_num_exist_check) rejects this the same way."""
    if instance.docstatus != UsedVehiclePurchaseInvoice.DocStatus.SUBMITTED:
        return
    from django.core.exceptions import ValidationError
    for item in instance.items.all():
        if not item.registration_no:
            continue
        existing = UsedVehicleRegisterNo.objects.filter(registration_no=item.registration_no).first()
        if existing and existing.stock_status in (
            UsedVehicleRegisterNo.StockStatus.SOLD,
            UsedVehicleRegisterNo.StockStatus.RESERVED,
        ):
            raise ValidationError(
                f"Registration number {item.registration_no} is already recorded as "
                f"{existing.get_stock_status_display()} — cannot re-purchase a vehicle "
                f"still tied to an existing sold/reserved record."
            )
        UsedVehicleRegisterNo.objects.update_or_create(
            registration_no=item.registration_no,
            defaults={
                'used_vehicle': item.used_vehicle,
                'color': item.color,
                'chassis_no': item.chassis_no,
                'engine_no': item.engine_no,
                'branch': instance.branch,
                'stock_status': UsedVehicleRegisterNo.StockStatus.AVAILABLE,
                'purchase_date': instance.invoice_date,
            },
        )
```

(Confirm `UsedVehicleRegisterNo.StockStatus` actually has a `RESERVED` value before using it — check via `grep -n "class StockStatus" -A 6 used_vehicles/models.py`; if it only has `AVAILABLE`/`SOLD`, drop the `RESERVED` reference from the `in (...)` tuple.)

Since this signal now raises inside a `post_save` handler (which runs mid-transaction during `instance.submit()`), confirm `UsedVehiclePurchaseInvoice.submit()` doesn't swallow the exception — check `used_vehicles/models.py`'s `submit()` method (likely inherited from `DocStatusMixin`, which doesn't wrap `save()` in a try/except, so this should propagate correctly, but verify).

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test used_vehicles.tests.DuplicateRegistrationNoGuardTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full used_vehicles suite**

Run: `python manage.py test used_vehicles`
Expected: all pass — in particular, confirm no existing test submits a Purchase Invoice with a registration number that happens to collide with another test's fixture data in a way that now trips this new guard (unlikely given Django's test isolation, but check).

- [ ] **Step 6: Commit**

```bash
git add used_vehicles/models.py used_vehicles/tests.py
git commit -m "fix: reject re-purchasing an already Sold/Reserved registration number instead of silently overwriting it"
```

---

## Task 6: Sales Order GST category re-sync on every save

**What was actually found:** `VehicleSalesOrder.save()` (`sales/models.py:466-468`, confirmed) only sets `gst_category` `if not self.gst_category and self.customer_id` — once set, it's never refreshed even if the linked customer changes.

**Files:**
- Modify: `sales/models.py:466-468`
- Test: `sales/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `sales/tests.py`:

```python
class SalesOrderGSTCategoryResyncTests(TestCase):

    def test_gst_category_resyncs_when_customer_changes(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder

        customer_a = Customer.objects.create(full_name='GST Resync Customer A', phone='9000000200', gst_category='Registered')
        customer_b = Customer.objects.create(full_name='GST Resync Customer B', phone='9000000201', gst_category='Unregistered')

        order = VehicleSalesOrder.objects.create(customer=customer_a, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        self.assertEqual(order.gst_category, 'Registered')

        order.customer = customer_b
        order.save()
        order.refresh_from_db()
        self.assertEqual(order.gst_category, 'Unregistered')
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test sales.tests.SalesOrderGSTCategoryResyncTests -v 2`
Expected: FAIL — `order.gst_category` stays `'Registered'` after switching to `customer_b`.

- [ ] **Step 3: Fix the save() method**

In `sales/models.py`, replace:

```python
    def save(self, *args, **kwargs):
        if not self.gst_category and self.customer_id:
            self.gst_category = self.customer.gst_category
```

with:

```python
    def save(self, *args, **kwargs):
        if self.customer_id:
            self.gst_category = self.customer.gst_category
```

(This makes `gst_category` always mirror the linked customer's current value — matching the reference's live-resync behavior confirmed in `31_LIVE_VERIFIED_flows.md` §3. If a user needs to manually override `gst_category` independent of the customer, that capability is removed by this fix — check `sales/forms.py` for whether `gst_category` is still editable on the form after this change; if the reference genuinely supports both auto-sync AND manual override with auto-sync only applying on customer *change* specifically, this needs a `customer` change-detection check instead — e.g. tracking the previous `customer_id` via `__init__`'s loaded state — but the live-verified reference behavior already documented in this repo describes an unconditional resync, so implement the simpler version above unless testing reveals otherwise.)

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test sales.tests.SalesOrderGSTCategoryResyncTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full sales suite**

Run: `python manage.py test sales`
Expected: all pass — check specifically whether any existing test relies on setting `gst_category` manually and having it stick without an accompanying customer change; if one does and it's testing a real intended capability (not the bug this fix closes), that's a real conflict — stop and report it rather than silently breaking or forcing through.

- [ ] **Step 6: Commit**

```bash
git add sales/models.py sales/tests.py
git commit -m "fix: Sales Order gst_category now always reflects the linked customer, not just on first save"
```

---

## Task 7: Sales Enquiry per-branch dynamic requiredness

**What was actually found:** the reference live-verified that `sales_enquiry_form` is mandatory at some branches (Coimbatore/Sulur-E/Tiruppur) and not others (Gobi/Nambiyur/Puliampatti/Sathyamangalam/Sulur/Trichy), via `Branch.allow_without_enquiry_form`. `accounts.Branch` (`accounts/models.py:93-99`, confirmed) has no such field; `VehicleSalesOrder.enquiry` is unconditionally optional.

**Files:**
- Modify: `accounts/models.py:93-99` (add field to `Branch`)
- Modify: `sales/forms.py` (`VehicleSalesOrderForm.clean()`)
- Test: `sales/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `sales/tests.py`:

```python
class SalesOrderPerBranchEnquiryRequirednessTests(TestCase):

    def test_enquiry_required_when_branch_does_not_allow_skipping_it(self):
        from accounts.models import Branch
        from customers.models import Customer
        from sales.forms import VehicleSalesOrderForm

        branch = Branch.objects.create(branch_name='Strict Branch', allow_without_enquiry_form=False)
        customer = Customer.objects.create(full_name='Branch Enquiry Customer', phone='9000000300')

        form = VehicleSalesOrderForm(data={
            'customer': customer.pk, 'branch': branch.pk, 'booking_amount': '1000', 'discount_amount': '0',
            'total_amount': '50000',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('enquiry', form.errors)

    def test_enquiry_optional_when_branch_allows_skipping_it(self):
        from accounts.models import Branch
        from customers.models import Customer
        from sales.forms import VehicleSalesOrderForm

        branch = Branch.objects.create(branch_name='Lenient Branch', allow_without_enquiry_form=True)
        customer = Customer.objects.create(full_name='Branch Enquiry Customer 2', phone='9000000301')

        form = VehicleSalesOrderForm(data={
            'customer': customer.pk, 'branch': branch.pk, 'booking_amount': '1000', 'discount_amount': '0',
            'total_amount': '50000',
        })
        # Not asserting is_valid() True here since other required fields may
        # be missing in this minimal payload — only assert 'enquiry' is NOT
        # in the error set specifically.
        form.is_valid()
        self.assertNotIn('enquiry', form.errors)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test sales.tests.SalesOrderPerBranchEnquiryRequirednessTests -v 2`
Expected: FAIL — `Branch(...allow_without_enquiry_form=False)` raises `TypeError` (field doesn't exist yet).

- [ ] **Step 3: Add the field and the form logic**

In `accounts/models.py`, add to `Branch` (after `is_active`):

```python
    allow_without_enquiry_form = models.BooleanField(
        default=True,
        verbose_name='Allow Sales Order without Enquiry Form',
        help_text='If unchecked, a Sales Order at this branch must be linked to a Sales Enquiry.',
    )
```

Run: `python manage.py makemigrations accounts -n branch_allow_without_enquiry_form`

In `sales/forms.py`, add to `VehicleSalesOrderForm`:

```python
    def clean(self):
        cleaned = super().clean()
        branch = cleaned.get('branch')
        enquiry = cleaned.get('enquiry')
        if branch and not branch.allow_without_enquiry_form and not enquiry:
            self.add_error('enquiry', 'This branch requires a linked Sales Enquiry before a Sales Order can be created.')
        return cleaned
```

(If `VehicleSalesOrderForm` already has a `clean()` method — check via `grep -n "def clean" sales/forms.py` — merge this into the existing method rather than adding a second one, which Python would silently let override the first.)

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test sales.tests.SalesOrderPerBranchEnquiryRequirednessTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full sales + accounts suite**

Run: `python manage.py test sales accounts`
Expected: all pass. Set `allow_without_enquiry_form=True` as the model default specifically so existing branches/tests that don't explicitly configure it keep today's permissive behavior — check no existing test creates a `Branch` and separately expects `enquiry` to be rejected without setting this field explicitly.

- [ ] **Step 6: Commit**

```bash
git add accounts/models.py accounts/migrations/ sales/forms.py sales/tests.py
git commit -m "feat: Sales Enquiry link is now conditionally required per-branch, matching the reference's allow_without_enquiry_form rule"
```

---

## Task 8: Exchange Vehicle — Finance Details section

**What was actually found:** reference's `Exchange Vehicle Master` has a mandatory Finance Details section (`finance_name`, `finance_closing_amount`, `balance_amount`) for a financed trade-in's loan payoff. `sales.ExchangeVehicle` (`sales/models.py:663-713`, confirmed) has no such fields.

**Files:**
- Modify: `sales/models.py` (`ExchangeVehicle`)
- Modify: `sales/forms.py` (expose the new fields — find `ExchangeVehicleForm` via `grep -n "class ExchangeVehicleForm" sales/forms.py`)
- Modify: `templates/sales/exchange_vehicle_form.html` (or wherever the form is rendered — find via `grep -rn "ExchangeVehicleForm" templates/`)
- Test: `sales/tests.py`

- [ ] **Step 1: Write the failing test**

Add to `sales/tests.py`:

```python
class ExchangeVehicleFinanceDetailsTests(TestCase):

    def test_finance_fields_exist_and_are_saveable(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder, ExchangeVehicle

        customer = Customer.objects.create(full_name='Finance Exchange Customer', phone='9000000400')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        exchange = ExchangeVehicle.objects.create(
            sales_order=order,
            finance_name='Sample Finance Co',
            finance_closing_amount=Decimal('25000'),
            balance_amount=Decimal('5000'),
        )
        exchange.refresh_from_db()
        self.assertEqual(exchange.finance_name, 'Sample Finance Co')
        self.assertEqual(exchange.finance_closing_amount, Decimal('25000'))
        self.assertEqual(exchange.balance_amount, Decimal('5000'))
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test sales.tests.ExchangeVehicleFinanceDetailsTests -v 2`
Expected: FAIL with `TypeError: 'finance_name' is an invalid keyword argument`.

- [ ] **Step 3: Add the fields**

In `sales/models.py`, add to `ExchangeVehicle` (after `payment_status`):

```python
    finance_name            = models.CharField(max_length=200, blank=True, verbose_name='Finance Company')
    finance_closing_amount  = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name='Finance Closing Amount')
    balance_amount          = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name='Balance Amount')
```

Run: `python manage.py makemigrations sales -n exchange_vehicle_finance_details`

Add the three fields to `ExchangeVehicleForm`'s `Meta.fields` tuple (`sales/forms.py`) and to the template following the existing field-block pattern (read the template first to match its style).

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test sales.tests.ExchangeVehicleFinanceDetailsTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full sales suite**

Run: `python manage.py test sales`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add sales/models.py sales/migrations/ sales/forms.py templates/sales/ sales/tests.py
git commit -m "feat: Exchange Vehicle gains Finance Details section (finance company, closing amount, balance)"
```

---

## Task 9: Used Vehicle Purchase Invoice — grand_total recompute

**What was actually found:** `UsedVehiclePurchaseInvoice.grand_total`/`.pending_amount` (`used_vehicles/models.py:328-329`, confirmed) are plain stored fields with no `save()`/`clean()` recompute tying them to `total_amount - discount`.

**Files:**
- Modify: `used_vehicles/models.py`
- Test: `used_vehicles/tests.py`

- [ ] **Step 1: Read the exact field set first**

Run: `grep -n "class UsedVehiclePurchaseInvoice\b" -A 30 used_vehicles/models.py` to confirm the exact field names (`total_amount`, `discount`, `grand_total`, `pending_amount`, any payment-received field `pending_amount` should subtract) before writing the fix — the plan's line-number citation may have shifted after Tasks 1-8.

- [ ] **Step 2: Write the failing test**

Add to `used_vehicles/tests.py` (using the exact fields confirmed in Step 1):

```python
class UsedVehiclePurchaseInvoiceGrandTotalRecomputeTests(TestCase):

    def test_grand_total_reflects_total_amount_minus_discount(self):
        from used_vehicles.models import UsedVehiclePurchaseInvoice
        # Fill in the real required fields confirmed in Step 1.
        invoice = UsedVehiclePurchaseInvoice.objects.create(
            total_amount=Decimal('100000'), discount=Decimal('2000'), ...
        )
        invoice.recompute_totals()
        invoice.refresh_from_db()
        self.assertEqual(invoice.grand_total, Decimal('98000'))
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test used_vehicles.tests.UsedVehiclePurchaseInvoiceGrandTotalRecomputeTests -v 2`
Expected: FAIL with `AttributeError: no attribute 'recompute_totals'`.

- [ ] **Step 4: Add the method**

```python
    def recompute_totals(self):
        from decimal import Decimal
        self.grand_total = (self.total_amount or Decimal('0')) - (self.discount or Decimal('0'))
        self.save(update_fields=['grand_total'])
```

(Adjust the exact field names to what Step 1 confirmed — `discount` might be named `discount_amount`, confirm before writing.) Wire a call to `recompute_totals()` into the relevant create/update view, following the same pattern as Task 3.

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test used_vehicles.tests.UsedVehiclePurchaseInvoiceGrandTotalRecomputeTests -v 2`
Expected: PASS.

- [ ] **Step 6: Run the full used_vehicles suite**

Run: `python manage.py test used_vehicles`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add used_vehicles/models.py used_vehicles/views.py used_vehicles/tests.py
git commit -m "fix: Used Vehicle Purchase Invoice grand_total now recomputed from total_amount/discount"
```

---

## Task 10: AMC/RSA/Protection Plus — branch field

**What was actually found:** reference makes `branch` a Link on all three sale docs (mandatory on AMC). None of the three Django models has a `branch` FK at all.

**Files:**
- Modify: `vas/models.py` (all three models)
- Modify: `vas/forms.py`
- Test: `vas/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class VASPackageBranchFieldTests(TestCase):

    def test_amc_package_has_branch_field(self):
        from vas.models import AMCPackage
        self.assertIn('branch', [f.name for f in AMCPackage._meta.get_fields()])
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test vas.tests.VASPackageBranchFieldTests -v 2`
Expected: FAIL — `branch` not in the field list.

- [ ] **Step 3: Add the field to all three models**

```python
    branch = models.ForeignKey('accounts.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
```

(Add this line to `AMCPackage`, `RSAPackage`, `ProtectionPlusPackage` — each needs its own `related_name` since Django requires unique reverse accessors; use `related_name='amc_packages'`/`'rsa_packages'`/`'protection_plus_packages'` respectively, matching the existing naming convention on their `customer_vehicle` FK.)

Run: `python manage.py makemigrations vas -n add_branch_to_vas_packages`

Add `branch` to each form's `Meta.fields` in `vas/forms.py`.

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test vas.tests.VASPackageBranchFieldTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full vas suite**

Run: `python manage.py test vas`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add vas/models.py vas/migrations/ vas/forms.py vas/tests.py
git commit -m "feat: AMC/RSA/Protection Plus packages gain a branch field"
```

---

## Task 11: AMC/RSA/Protection Plus — reject reusing the same Sales Order for a second package of the same type

**What was actually found:** reference explicitly rejects reusing an Order Form ID for a second AMC/RSA/Warranty package. `sales_order` on all three Django models is a plain nullable FK with no uniqueness/duplicate check.

**Files:**
- Modify: `vas/forms.py` (add `clean()` to each of the three forms)
- Test: `vas/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class VASPackageDuplicateSalesOrderTests(TestCase):

    def test_cannot_create_a_second_amc_package_for_the_same_sales_order(self):
        from customers.models import Customer
        from sales.models import VehicleSalesOrder
        from customer_vehicles.models import CustomerVehicle
        from vas.forms import AMCPackageForm
        from vas.models import AMCPackage

        customer = Customer.objects.create(full_name='Dup VAS Customer', phone='9000000500')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        # Build the minimal real CustomerVehicle this needs — confirm exact
        # required fields via `grep -n "class CustomerVehicle" -A 20 customer_vehicles/models.py`.
        cv = CustomerVehicle.objects.create(customer=customer, ...)
        AMCPackage.objects.create(customer_vehicle=cv, sales_order=order, amount=Decimal('1000'))

        form = AMCPackageForm(data={'customer_vehicle': cv.pk, 'sales_order': order.pk, 'amount': '1000'})
        self.assertFalse(form.is_valid())
        self.assertIn('sales_order', form.errors)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test vas.tests.VASPackageDuplicateSalesOrderTests -v 2`
Expected: FAIL — the second form validates successfully (`form.is_valid()` returns `True`).

- [ ] **Step 3: Add the guard to each form**

```python
    def clean(self):
        cleaned = super().clean()
        sales_order = cleaned.get('sales_order')
        if sales_order:
            existing = AMCPackage.objects.filter(sales_order=sales_order).exclude(pk=self.instance.pk)
            if existing.exists():
                self.add_error('sales_order', 'This Sales Order already has an AMC package linked to it.')
        return cleaned
```

(Add the equivalent `clean()` to `RSAPackageForm`/`ProtectionPlusPackageForm`, filtering their own respective model. If any of the three forms already has a `clean()` method, merge into it rather than adding a second.)

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test vas.tests.VASPackageDuplicateSalesOrderTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full vas suite**

Run: `python manage.py test vas`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add vas/forms.py vas/tests.py
git commit -m "fix: reject creating a second AMC/RSA/Protection Plus package against the same Sales Order"
```

---

## Task 12: RC Book Issue — rc_book_creation optional for the exchange-vehicle path

**What was actually found:** reference only requires `rc_book_creation` when `has_exchange_vehicle == 0`. `rto.RCBookIssue.rc_book_creation` (`rto/models.py:526`, confirmed `on_delete=models.PROTECT`, no `null=True`) is mandatory for every row regardless of path.

**Files:**
- Modify: `rto/models.py` (`RCBookIssue.rc_book_creation`)
- Modify: `rto/forms.py` (conditional requirement)
- Test: `rto/tests.py`

- [ ] **Step 1: Confirm RCBookIssue has (or needs) a has_exchange_vehicle-equivalent flag**

Run: `grep -n "class RCBookIssue\b" -A 40 rto/models.py` to see the full field set — confirm whether an `issue_type` choice (`CUSTOMER`/`BRANCH`/`SUB_DEALER`, already seen in this plan's research) or a separate boolean is the right signal for "this is the exchange-vehicle path," since the reference's `has_exchange_vehicle` may map to one of these existing fields rather than needing a new one.

- [ ] **Step 2: Write the failing test**

```python
class RCBookIssueExchangeVehiclePathTests(TestCase):

    def test_rc_book_creation_not_required_for_exchange_vehicle_issue(self):
        from rto.forms import RCBookIssueForm
        # Use whatever field Step 1 confirmed signals the exchange-vehicle path
        form = RCBookIssueForm(data={'issue_type': 'customer', 'is_exchange_vehicle': True})
        form.is_valid()
        self.assertNotIn('rc_book_creation', form.errors)
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test rto.tests.RCBookIssueExchangeVehiclePathTests -v 2`
Expected: FAIL — `rc_book_creation` appears in `form.errors` since it's still a required model field.

- [ ] **Step 4: Make the field nullable and conditionally required**

In `rto/models.py`:

```python
    rc_book_creation = models.ForeignKey(RCBookCreation, on_delete=models.PROTECT, related_name='issues', null=True, blank=True)
```

Run: `python manage.py makemigrations rto -n rc_book_issue_creation_optional_for_exchange`

In `rto/forms.py`'s `RCBookIssueForm`:

```python
    def clean(self):
        cleaned = super().clean()
        is_exchange = cleaned.get('is_exchange_vehicle')  # or whatever field Step 1 confirmed
        rc_book_creation = cleaned.get('rc_book_creation')
        if not is_exchange and not rc_book_creation:
            self.add_error('rc_book_creation', 'This field is required unless issuing an exchange vehicle\'s own RC book.')
        return cleaned
```

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test rto.tests.RCBookIssueExchangeVehiclePathTests -v 2`
Expected: PASS.

- [ ] **Step 6: Run the full rto suite**

Run: `python manage.py test rto`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add rto/models.py rto/migrations/ rto/forms.py rto/tests.py
git commit -m "fix: RC Book Issue no longer requires rc_book_creation on the exchange-vehicle path"
```

---

## Task 13: Registration No Creation — restrict form20 to submitted Form 20 records only

**What was actually found:** reference's picker filters to `Form 20 Creation.docstatus == 1` only. `rto.RegistrationNoCreation.form20` (`rto/models.py:231`, confirmed nullable FK) has no such restriction.

**Files:**
- Modify: `rto/forms.py` (`RegistrationNoCreationForm.clean()`)
- Test: `rto/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class RegistrationNoCreationForm20SubmittedOnlyTests(TestCase):

    def test_rejects_a_draft_form20(self):
        from sales.models import VehicleSalesOrder
        from customers.models import Customer
        from rto.models import Form20Creation
        from rto.forms import RegistrationNoCreationForm

        customer = Customer.objects.create(full_name='Reg No Test Customer', phone='9000000600')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('50000'))
        draft_form20 = Form20Creation.objects.create(sales_order=order)

        form = RegistrationNoCreationForm(data={'sales_order': order.pk, 'form20': draft_form20.pk})
        self.assertFalse(form.is_valid())
        self.assertIn('form20', form.errors)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test rto.tests.RegistrationNoCreationForm20SubmittedOnlyTests -v 2`
Expected: FAIL — the Draft `Form20Creation` is accepted.

- [ ] **Step 3: Add the validation**

```python
    def clean(self):
        cleaned = super().clean()
        form20 = cleaned.get('form20')
        if form20 and form20.docstatus != Form20Creation.DocStatus.SUBMITTED:
            self.add_error('form20', 'The linked Form 20 must be Submitted before a registration number can be created against it.')
        return cleaned
```

(Confirm `Form20Creation` uses `DocStatusMixin` — check via `grep -n "class Form20Creation" rto/models.py` — this plan's earlier research showed it as a plain `DocStatusMixin` model, so `DocStatus.SUBMITTED` should exist; if not, adapt to whatever status field it actually has.)

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test rto.tests.RegistrationNoCreationForm20SubmittedOnlyTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full rto suite**

Run: `python manage.py test rto`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add rto/forms.py rto/tests.py
git commit -m "fix: Registration No Creation now requires a Submitted Form 20, not Draft/Cancelled"
```

---

## Task 14: Ledger Creation Date Master — backdating window on manual GL postings

**What was actually found:** reference restricts how many days back a manual Journal Entry's date can be set. `billing.forms.JournalEntryForm` (`billing/forms.py:278-296`, confirmed) has no `clean_entry_date`.

**Files:**
- Modify: `accounts/models.py` (add `CompanySettings.gl_backdating_days`)
- Modify: `billing/forms.py` (`JournalEntryForm.clean_entry_date`)
- Test: `billing/tests.py`

- [ ] **Step 1: Write the failing test**

```python
class JournalEntryBackdatingWindowTests(_TestCase):

    def setUp(self):
        from accounts.models import CompanySettings
        settings_ = CompanySettings.get_instance()
        settings_.gl_backdating_days = 7
        settings_.save()

    def test_rejects_an_entry_date_older_than_the_backdating_window(self):
        from datetime import date, timedelta
        from billing.forms import JournalEntryForm

        too_old = date.today() - timedelta(days=30)
        form = JournalEntryForm(data={'entry_date': too_old.isoformat(), 'description': 'Backdating test'})
        self.assertFalse(form.is_valid())
        self.assertIn('entry_date', form.errors)

    def test_accepts_an_entry_date_within_the_window(self):
        from datetime import date, timedelta
        from billing.forms import JournalEntryForm

        recent = date.today() - timedelta(days=3)
        form = JournalEntryForm(data={'entry_date': recent.isoformat(), 'description': 'Recent test'})
        form.is_valid()
        self.assertNotIn('entry_date', form.errors)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python manage.py test billing.tests.JournalEntryBackdatingWindowTests -v 2`
Expected: FAIL — `CompanySettings(...gl_backdating_days=7)` raises `TypeError` (field doesn't exist).

- [ ] **Step 3: Add the setting and the form validation**

In `accounts/models.py`, add to `CompanySettings`:

```python
    gl_backdating_days = models.PositiveIntegerField(
        default=90,
        verbose_name='GL Backdating Window (days)',
        help_text='Manual Journal Entry dates cannot be older than this many days.',
    )
```

Run: `python manage.py makemigrations accounts -n company_settings_gl_backdating_days`

In `billing/forms.py`'s `JournalEntryForm`:

```python
    def clean_entry_date(self):
        from datetime import date, timedelta
        from accounts.models import CompanySettings
        entry_date = self.cleaned_data['entry_date']
        window_days = CompanySettings.get_instance().gl_backdating_days
        earliest_allowed = date.today() - timedelta(days=window_days)
        if entry_date < earliest_allowed:
            raise forms.ValidationError(
                f'Entry date cannot be more than {window_days} days in the past.'
            )
        return entry_date
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python manage.py test billing.tests.JournalEntryBackdatingWindowTests -v 2`
Expected: PASS.

- [ ] **Step 5: Run the full billing + accounts suite**

Run: `python manage.py test billing accounts`
Expected: all pass — the `default=90` should keep any existing test posting a Journal Entry with a realistic recent date unaffected.

- [ ] **Step 6: Commit**

```bash
git add accounts/models.py accounts/migrations/ billing/forms.py billing/tests.py
git commit -m "feat: manual Journal Entry dates now respect a configurable backdating window"
```

---

## Task 15: Job Card — enforce stage-document submission order

**What was actually found:** `service/models.py`'s `_advance_job_card_status` unconditionally overwrites `service_status`; the stage-create views (`bay_in_create`, `bay_out_create`, etc.) have no precondition on the Job Card's current status. `JobCard.ServiceStatus` order (confirmed): `PENDING → WATER_WASH → IN_BAY → IN_PROGRESS → OUTWORK → FINAL_INSPECTION → READY → INVOICED`.

**Files:**
- Modify: `service/models.py` (add a stage-order precondition helper)
- Modify: `service/views.py` (call it from each stage-create view)
- Test: `service/tests.py`

**Interfaces:**
- Produces: `service.models.check_stage_order(job_card, required_min_status) -> None` — raises `ValidationError` if `job_card.service_status` is earlier in the pipeline than `required_min_status`.

- [ ] **Step 1: Find every stage-create view and its minimum required prior status**

Run: `grep -n "^def .*_create" service/views.py` to list every stage-creation view. Map each to the `ServiceStatus` value that must already be reached before that stage can start (Water Wash requires `PENDING`; Bay In requires `WATER_WASH`; Bay Out requires `IN_BAY`; Outwork requires `IN_PROGRESS`; Final Inspection requires `OUTWORK` — confirm this exact mapping against `reference_erp_spec/08_Maintenance_Vehicle.md` and the existing signal code in `service/models.py`, since the precise required-predecessor for each stage should match what `_advance_job_card_status`'s call sites already imply, not be guessed independently).

- [ ] **Step 2: Write the failing test**

Add to `service/tests.py`:

```python
class JobCardStageOrderEnforcementTests(TestCase):

    def test_bay_out_creation_rejected_before_bay_in(self):
        from django.test import Client
        from django.urls import reverse
        from accounts.models import User
        from customer_vehicles.models import CustomerVehicle
        from customers.models import Customer
        from service.models import JobCard

        user = User.objects.create_superuser(username='stage_order_admin', email='stageorder@example.com', password='Test-Pass-123!')
        customer = Customer.objects.create(full_name='Stage Order Customer', phone='9000000700')
        # Build the minimal real CustomerVehicle this JobCard needs — confirm
        # exact required fields via `grep -n "class CustomerVehicle" -A 20 customer_vehicles/models.py`.
        cv = CustomerVehicle.objects.create(customer=customer, ...)
        job_card = JobCard.objects.create(customer_vehicle=cv)  # starts at PENDING by default

        client = Client()
        client.force_login(user)
        response = client.post(reverse('service:bay_out_create'), {'job_card': job_card.pk})

        job_card.refresh_from_db()
        self.assertNotEqual(job_card.service_status, JobCard.ServiceStatus.IN_PROGRESS)
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python manage.py test service.tests.JobCardStageOrderEnforcementTests -v 2`
Expected: FAIL — the Bay Out Creation succeeds even though the Job Card never went through Water Wash/Bay In, and `job_card.service_status` ends up advanced anyway.

- [ ] **Step 4: Add the precondition helper and wire it into each stage-create view**

In `service/models.py`, add near `_advance_job_card_status`:

```python
STAGE_ORDER = [
    JobCard.ServiceStatus.PENDING,
    JobCard.ServiceStatus.WATER_WASH,
    JobCard.ServiceStatus.IN_BAY,
    JobCard.ServiceStatus.IN_PROGRESS,
    JobCard.ServiceStatus.OUTWORK,
    JobCard.ServiceStatus.FINAL_INSPECTION,
    JobCard.ServiceStatus.READY,
    JobCard.ServiceStatus.INVOICED,
]


def check_stage_order(job_card, required_min_status):
    """Raise ValidationError if job_card hasn't yet reached required_min_status
    in the pipeline. Called from each stage-create view before allowing a
    new stage document — the reference's chain-of-Submittable-documents
    design implicitly enforces this ordering; this app's single-status-field
    reimplementation needs an explicit check for the same guarantee."""
    from django.core.exceptions import ValidationError
    current_idx = STAGE_ORDER.index(job_card.service_status)
    required_idx = STAGE_ORDER.index(required_min_status)
    if current_idx < required_idx:
        raise ValidationError(
            f"This Job Card is at '{job_card.get_service_status_display()}' — "
            f"it must reach '{dict(JobCard.ServiceStatus.choices)[required_min_status]}' first."
        )
```

In `service/views.py`, add a call to `check_stage_order` at the top of each stage-create view's POST handling, using the mapping from Step 1. For `bay_out_create` specifically:

```python
@login_required
@require_module_action('service', 'create')
def bay_out_create(request):
    initial = {}
    if request.GET.get('jc'):
        initial['job_card'] = request.GET['jc']
    form = BayOutCreationForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        from service.models import check_stage_order, JobCard
        from django.core.exceptions import ValidationError
        try:
            check_stage_order(form.cleaned_data['job_card'], JobCard.ServiceStatus.IN_BAY)
        except ValidationError as e:
            messages.error(request, str(e))
            return render(request, 'service/bay_out_form.html', {'form': form, 'title': 'Bay Out Creation'})
        obj = form.save()
        log_action(request, 'Bay Out Creation', 'create', obj.pk)
        messages.success(request, 'Bay Out recorded.')
        return redirect('service:bay_out_detail', pk=obj.pk)
    return render(request, 'service/bay_out_form.html', {'form': form, 'title': 'Bay Out Creation'})
```

(Apply the equivalent pattern to every other stage-create view found in Step 1, each with its own required minimum status from Step 1's mapping — repeat this exact shape, don't skip any.)

- [ ] **Step 5: Run it to verify it passes**

Run: `python manage.py test service.tests.JobCardStageOrderEnforcementTests -v 2`
Expected: PASS.

- [ ] **Step 6: Run the full service suite**

Run: `python manage.py test service`
Expected: all pass — this is the highest-risk task in this plan for breaking an existing legitimate test flow, since several existing tests likely create stage documents directly via the ORM (bypassing the view layer, and therefore this new check) rather than through the view — those should be unaffected. Any EXISTING test that goes through the view layer AND creates stage documents out of order was itself exercising the bug; if one fails, that's expected and its assertions should be updated to expect the new rejection, not the old silent success.

- [ ] **Step 7: Commit**

```bash
git add service/models.py service/views.py service/tests.py
git commit -m "fix: Job Card stage documents can no longer be submitted out of the documented pipeline order"
```

---

## Self-Review Notes

- **Spec coverage:** all items in `docs/audit/DEVIATIONS.md`'s open queue that don't require the architectural rework explicitly deferred in Global Constraints are covered: Tasks 1-2 (Spares GST), Task 3 (Used Vehicle Invoice GST), Task 4 (VAS GST), Task 5 (Used Vehicle duplicate registration — the second flagged priority item), Task 6 (Sales Order GST re-sync), Task 7 (per-branch enquiry), Task 8 (Exchange Vehicle finance fields), Task 9 (Used Vehicle grand_total), Tasks 10-11 (VAS branch + duplicate guard), Task 12 (RC Book Issue optional path), Task 13 (Registration No Form20-submitted check), Task 14 (GL backdating window), Task 15 (Job Card stage order).
- **Placeholder scan:** several tasks (2, 3, 5, 9, 12, 13, 15) have an explicit "Step 1: read the exact field set first" — this is deliberate investigation-before-code, not a forbidden placeholder (same pattern already proven in this session's RTO fix task, which found the plan's guessed class/field names were wrong and needed real investigation). Task 4's Step 1 similarly requires reading the reference spec before choosing a formula, rather than guessing financial math. No step describes an action without showing the code to do it once the investigation step resolves the open question.
- **Type/name consistency:** `recompute_totals()` is used consistently for the total/GST-recompute pattern across Tasks 3 and 9, matching the name already established in `sales.VehicleSalesOrder`/`billing.Invoice`/`sales.VehicleDelivery` from the corrections-report plan. `split_gst(gst_amount, customer=None)`'s signature is used identically across Tasks 1, 2, 3, 4 — always passing the actual counterparty object (`Supplier`, `Customer`, or `None`), never a hand-rolled rate calculation.
