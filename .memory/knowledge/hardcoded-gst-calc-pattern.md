# Recurring bug class: hardcoded tax formulas bypassing split_gst()

**Pattern:** A model's `save()` computes `total` from a flat, hardcoded or
per-row-default tax percentage instead of calling `billing.models.split_gst()`
with `CompanySettings.cgst_rate`/`sgst_rate`. Symptoms: totals ignore the
company's actual configured GST rate, and interstate counterparties never
get IGST (always CGST/SGST even when they shouldn't).

**Known occurrences fixed so far** (chronological):
- `PurchaseInvoiceItem`, `SparesIssueAlterationItem`, `ServiceSparesIssueReturnItem`
  — fixed in an earlier pass (see PRODUCTION_DELIVERY_REPORT.md).
- `ServiceSparesWarrantyItem` — fixed 2026-07-26 (commit 69bf56d). Used
  `self.sgst`/`self.cgst` fields directly instead of split_gst().
- `CounterSaleItem` — fixed 2026-07-26 (commit 69bf56d), found only in code
  review after the ServiceSparesWarrantyItem fix shipped. Used a single
  `gst_percent` field, which the standard grep for `sgst`/`cgst`/`gst` field
  names missed because the field isn't named any of those three.

**Known occurrences left alone (feature discontinued, not a live bug):**
- `SparesPurchaseEstimationItem`, `SparesPurchaseEstimationLabor` — inside
  the Purchase Estimation feature, which new-record creation is blocked for
  as of commit 69bf56d (client corrections report item 11). Not worth fixing
  calculation logic in a feature no longer accepting new records.

**Lesson for future audits:** don't grep for the three known field names
(`gst`, `sgst`, `cgst`). Grep for the *shape* of the bug instead — any
`self.total = ... / 100` or `self.total = ... * self.\w+ / 100` pattern,
regardless of what the percentage field is called (`gst_percent`, `tax_rate`,
etc.). A model-by-model reading of every `save()` method touching `total` in
a given app is more reliable than a name-based grep when the codebase has
no consistent field-naming convention for tax rates.

**Testing gotcha:** models that only store a combined `total` (no separate
`cgst_amount`/`sgst_amount`/`igst_amount` columns) can't have their interstate
routing verified by asserting on `total` alone — cgst+sgst+igst always sums
to the same `gst_total` regardless of how `split_gst()` routes it internally,
so a broken routing regression would still pass. Use
`unittest.mock.patch('billing.models.split_gst', wraps=billing.models.split_gst)`
and assert on the call args (`customer=...`) instead. Note the patch target
must be `billing.models.split_gst` (where the function is defined), not the
calling module — callers do a local `from billing.models import split_gst`
inside their `save()` method, so there's no module-level name to patch on
the caller's side.
