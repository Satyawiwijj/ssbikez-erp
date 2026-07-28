# Task 1 Report: GST centralization — Spares PurchaseInvoiceItem

**HEAD at start:** f59af3823c06fd17bab11db459272802b61a8b7a
**HEAD after commit:** 1ea130d

## Status: DONE

## What changed

- `spares/models.py`: `PurchaseInvoiceItem` gained an `igst_amount` field and its `save()`
  now computes GST via `billing.models.split_gst()` instead of hardcoded 9%/9% math, with
  a proper IGST branch for interstate suppliers.
- `spares/migrations/0016_add_purchase_invoice_item_igst.py`: adds the `igst_amount` column.
- `spares/tests.py`: added `PurchaseInvoiceItemGSTCentralizedTests` with two cases
  (intrastate CGST/SGST split, interstate IGST-only).

## Deviation from the brief's literal test/field names

Step 1 re-verification found the brief's test snippet used field names that don't exist on
the actual models:
- `Warehouse.warehouse_name` → actual field is `name`
- `SparesItem.hsn_code` → actual field is `hsn_sac`
- `PurchaseInvoice.invoice_date` / `invoice_number` → actual fields are `date` (required)
  and `invoice_no` (auto-generated in `save()`, `editable=False`, must not be passed to
  `.create()`)

Test was written using the real field names; the assertions/values were kept as specified.

## Deviation from the brief's Step 4 primary approach (rate source)

The brief's default implementation summed the per-line `sgst`/`cgst` percent fields
(defaulting to 9/9 each, independent of `CompanySettings`) into `gst_total`. Running the
brief's own test values against that approach failed: with `CompanySettings.cgst_rate` /
`sgst_rate` set to 6/6 in `setUp`, the per-line fields still defaulted to 9/9, producing
`180.00` total GST instead of the test's expected `120.00` (60/60 split, 120 IGST).

This confirms the test itself resolves the ambiguity flagged in the brief (item 3): the
reference intends the **company-configured rate** (`CompanySettings.cgst_rate` /
`sgst_rate`) to drive the GST calculation, not the per-line `sgst`/`cgst` percent fields.
I switched to the brief's documented fallback:

```python
gst_total = self.amount * (company_settings.cgst_rate + company_settings.sgst_rate) / Decimal('100')
```

The per-line `sgst`/`cgst` fields remain on the model (unchanged, still default 9/9) but are
no longer used in the tax computation — they were already effectively vestigial since
nothing else in the file referenced them for calculation purposes beyond the old `save()`.
I did not remove them since the brief only asked to fix the GST computation, not to change
the model's field surface, and removing them would be a bigger, out-of-scope change (could
affect forms/admin/serializers referencing them).

`reference_erp_spec/` search for "Purchase Invoice Item" tax fields turned up only the
standard Frappe doctype schema dump (25 custom fields, field list, client scripts) — nothing
that definitively resolves per-line-vs-company-rate at a skim level within a few minutes, so
per brief instruction 3 I deferred to the simpler/test-driven signal above.

## Test summary

- `PurchaseInvoiceItemGSTCentralizedTests`: 2/2 pass (intrastate CGST/SGST split via
  company rate; interstate IGST-only, zero CGST/SGST)
- Full `spares` + `billing` suite: 50/50 pass, no regressions (two pre-existing
  `RuntimeWarning: naive datetime` warnings unrelated to this change, from
  `StockTransfer.date_and_time` and `Payment.payment_date` in unrelated tests)

## Concerns / follow-ups for later tasks

- `PurchaseInvoiceItem.sgst` / `.cgst` percent fields are now dead weight for tax
  calculation (kept for schema/back-compat only) — worth a follow-up cleanup task if the
  reference confirms they should be removed or repurposed as read-only display of the
  effective company rate.
- `TaxChargeLine` family (`PurchaseOrderTax`, `PurchaseInvoiceTax`, `SupplierQuoteTax`)
  mentioned in the brief's title was **not** touched — the brief's actual steps only
  covered `PurchaseInvoiceItem.save()`. If `TaxChargeLine` also needs `split_gst()`
  centralization, that should be a separate task/step (not covered here).

## Note on report file collision

This report file previously contained an unrelated Task 1 report from an earlier plan
("Freshness Probe Against Live Reference Server", commit 23177c6). That content has been
replaced with this report per the coordinator's explicit path instruction for this task.
