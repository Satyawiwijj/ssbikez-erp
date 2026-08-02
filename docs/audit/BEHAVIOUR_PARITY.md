# Behaviour Parity — the reference's client-script rules (2026-08-01)

## Why this exists

Every prior sign-off in this audit measured **field-level data-model parity** — does the Django
model carry the same fields as the reference doctype. That is necessary but nowhere near sufficient
for "just like the reference server."

The reference's actual business rules live in its **client scripts**: "you cannot save an RC Hand
Over without the RC book and NOC in hand", "block submit when stock is zero", auto-calculations,
field-visibility gates. A system can carry every field and still behave differently on every form.

Before this pass, the audit had fixed maybe 6-10 such rules *opportunistically* — whenever a tier
walk happened to read a script. It had never enumerated them. This document is that enumeration.

## What was extracted

`docs/audit/BEHAVIOUR_MATRIX.csv` — every client-script hook in `reference_erp_spec/`, parsed from
the 176 embedded script blocks.

**1,234 hooks across 163 doctypes.**

They are deliberately **classified rather than listed flat**. A `refresh` hook that sets a link
filter is not the same obligation as a `before_save` that blocks the save; conflating them inflates
the number and buries the real work.

| Kind | Count | Business rule? | What it is |
|---|---|---|---|
| `field-autofill` | 415 | yes (soft) | fetches/derives dependent values when a field changes |
| `field-other` | 354 | no | field handler with no obvious rule |
| `ui-only` | 226 | no | link filters, field visibility, custom buttons |
| `lifecycle-other` | 133 | yes | lifecycle hook, effect not clear from the script alone |
| `submit-side-effect` | 39 | **yes** | work performed on submit (posts entries, creates linked docs) |
| **`validation-gate`** | **37** | **yes (hard)** | **blocks save/submit via `frappe.validated = false`** |
| `warning` | 17 | yes (soft) | warns but does not block |
| `auto-compute` | 7 | yes | derives values in a lifecycle hook |
| `field-validation` | 5 | yes | blocks on field change |
| `ui-hook-with-rule` | 1 | yes | UI hook that also enforces something |

**The 37 validation gates are the critical set** — they are the rules that make the reference refuse
to save bad data.

## Two extractor bugs, caught and fixed before trusting the output

1. **Header styles.** `27_not_in_main_nav.md` uses `####` headers while every other file uses `##`.
   The first run attributed 347 hooks to `UNKNOWN` doctype. Fixed by taking whichever marker is
   nearest above the block.
2. **Commented-out code counted as live rules.** The reference scripts carry a lot of disabled code,
   including whole commented-out `validate` handlers. The first run counted these, reporting **46**
   validation gates; stripping JS comments first brings it to the true **37**. Caught by spot-checking
   `Vehicle Fittings`, whose "gate" turned out to be entirely inside a `//`-commented block.

Both are recorded because they are the same class of error the field matcher hit in Tier 9b: an
automated pass is only as trustworthy as its spot-checks.

## Gate enforcement status

For each of the 37 gates, searched the mapped Django model for any enforcement signal
(`clean()`, `ValidationError`, custom `submit()`, form/view guards):

| Status | Count | Meaning |
|---|---|---|
| `ENFORCEMENT-FOUND` | 25 | enforcement code exists near this model — **signal only**, not proof it implements this specific rule |
| `N/A` | 5 | reference UI screen / bulk-import tool, no Django data model, no equivalent obligation |
| `UNMAPPED` | 5 | 4 are `Euler *` (out of scope); 1 is `Dealer Price Creation`, genuinely unmapped |
| `NO-SIGNAL` | 2 | nothing found — strong signal the gate is unenforced |

### The 2 unenforced gates — and where they came from

Both are on models **this audit built earlier in the same session**, during the Tier 9b Fuel round.
The data model was carried over from the reference; the validation rules attached to it were not.
That is worth stating plainly: building the fields is not the same as building the doctype.

| Doctype | Reference rule | Status |
|---|---|---|
| Fuel Voucher Master | `before_save`: amount must be > 0 | **fixed** — `FuelVoucherMaster.clean()` |
| Fuel Supplier Payment | `before_save`: voucher_details non-empty, voucher_items non-empty, payment_type set, pay_mode set | **fixed** — `FuelSupplierPayment.clean()` |

Tests: `accounts/test_fuel_gates.py` (9 tests, written before the fix and confirmed failing first).

One design note on the Fuel Supplier Payment gate: the child-table checks are skipped while
`self.pk is None`. An unsaved instance cannot have child rows yet, so firing the gate then would
make every create form unusable — the same trap already documented on
`used_vehicles.UsedVehicleComplaintDetail`. There is an explicit test for this
(`test_unsaved_payment_does_not_trip_the_child_table_checks`).

## Pass 2 — reading the 25 "ENFORCEMENT-FOUND" gates (2026-08-01)

"Enforcement code exists near this model" is a much weaker claim than it sounds, which is why pass 1
recorded it as a signal rather than a verdict. Pulling the actual JS condition for each gate and
reading the Django code against it proved that caution correct: **4 of the gates checked so far have
enforcement code near the model that does not implement the reference's rule.**

| Doctype | Reference rule | Was it enforced? |
|---|---|---|
| Used Vehicle Sale | `before_save`: sale_amount < vehicle_value → block | **Yes** — `used_vehicles/forms.py:157`. Genuine match. |
| Counter Sale | `before_save`: total_qty <= 0 → block | No — model had `submit()` and a stock check, but no quantity gate. **Fixed.** |
| Used Vehicle Delivery | `before_submit`: balance_amount != 0 → block unless `allow_permission` | No — no `submit()` override at all. **Fixed.** |
| Used Vehicle Invoice | `before_submit`: balance_amount != 0 → block unless `allow_permission` | No — same. **Fixed.** |
| New Vehicle Sales Invoice | `before_submit`: balance_payment != 0 → block unless `allow_permission` | No — `Invoice.submit()` existed but carried no balance check. **Fixed.** |

These are not cosmetic. "Do not submit a delivery or invoice while money is outstanding" is a core
dealership control, and it was absent on all three documents.

### A correction to an earlier judgment in this audit

Tier 9b round 17 classified `allow_permission` on New Vehicle Delivery Note as *"a reference UI
permission toggle, not stored business state"* and recorded it as a `Deviation` rather than building
it. **That was wrong.** `allow_permission` is the manager override that lets a submit proceed despite
an outstanding balance — it is load-bearing business state, and without it the gate above cannot be
overridden at all. It has now been added to `billing.Invoice`, `used_vehicles.UsedVehicleDelivery`
and `used_vehicles.UsedVehicleInvoice`.

This is worth recording as a pattern, not just a one-off: when a field-level pass cannot see *why* a
field exists, "it is only a UI toggle" is a tempting and dangerous conclusion. The behaviour pass is
what makes the purpose visible.

### Implementation notes

- The Counter Sale quantity gate is enforced at **submit**, not save. Django builds the header before
  its line items exist, so `total_qty` is legitimately 0 mid-entry; blocking at save would make the
  create form unusable. Same class of trap as the Fuel Supplier Payment child-table checks.
- The balance gates block on **non-zero**, not just positive — the reference blocks over-payment too,
  since an over-paid invoice is just as unreconciled as an under-paid one. There is a test for it.

Tests: `service/test_balance_gates.py` (11 tests, written before the fixes).

## Honest status

- **37 hard gates enumerated.** 2 had no enforcement at all (fixed in pass 1). Of the 25 that
  showed an enforcement signal, 5 have now been read line-by-line: 1 genuinely implemented the rule,
  **4 did not and are now fixed**. **20 remain unread** — on the evidence so far, expect roughly a
  third of those to be gaps too.
- **39 submit-side-effects, 133 lifecycle-other, 7 auto-compute, 5 field-validation, 17 warnings**
  (201 rows) are enumerated but **not yet checked at all**.
- **415 field-autofill** hooks are convenience behaviour (form fetches a dependent value). These
  matter for UX fidelity but not for data correctness; lowest priority.
- **580 presentation-only** hooks need no Django equivalent.

So: the critical set is enumerated and the two outright holes are closed, but this is the
*beginning* of behaviour parity, not the end. The honest headline is that ~1,234 behaviours were
previously unmeasured and are now counted, classified, and prioritised.

## Phase 2 complete — all 37 validation gates now have a verdict (2026-08-01)

The remaining 19 gates were read against the reference's **actual JS condition**, not the hook name.

| Verdict | Gates |
|---|---|
| `ENFORCED` — Django already implements the rule | 17 |
| `FIXED` — was unenforced, now implemented + tested | 10 |
| `N/A` — reference UI screen / bulk-import tool, no Django obligation | 5 |
| `UNMAPPED` — `Euler *`, out of scope | 5 |

### The 3 gaps found in this pass

| Doctype | Reference rule | What was there |
|---|---|---|
| New Vehicle Delivery Note | `before_submit`: block if `is_fitting` and the linked Vehicle Fittings is still Draft; block if `pending_amount > 0` unless `allow_permission` **or** `finance_approved` | No `submit()` override at all — and `allow_permission` did not exist on this model either |
| Number Receipt Entry Creation | `before_save`: block zero `total`; require `payment_type` | No `clean()` |
| Exchange Vehicle Dealer | `before_save`: block duplicate `registration_number` across item rows; block any row with `vehicle_amount < vehicle_value` | No `clean()` |

The Exchange Vehicle Dealer duplicate check matters more than it looks: the same registration number
listed twice in one transfer would double-count the stock move, and a `post_save` signal on this
model already flips each row's vehicle to `SOLD`.

### What was already correct (worth recording, so it is not re-litigated)

- **RSA / Warranty / AMC stock gates** — `submit()` already raises `ValueError` when the plan type has
  no stock. Tier 7's claim held up under direct reading. Now guarded by a regression test so it stays
  that way.
- **Add Used Vehicle duplicate check** — enforced by `UsedVehicleModel.code` being `unique=True`,
  i.e. at the database level rather than in application code. Stronger than the reference's client
  script, which can be bypassed by an API write.
- **New Vehicle Sales Order / Registration No Creation duplicate-order-id gates** — same story, via
  `OrderFormSeries.order_form_no` being unique.

That last pattern is worth naming: several reference "gates" are duplicate checks implemented in
JavaScript, which only protects the form. Django enforces the same rules as database constraints,
which protects every write path. Those are recorded as `ENFORCED`, not as deviations.

### Running total for behaviour parity

Of the **10 gates fixed across both Phase 2 passes**, every one was a rule that silently did not
exist: unlimited zero-quantity counter sales, submitting deliveries and invoices with money
outstanding, saving zero-total receipt entries, duplicate vehicles in a dealer transfer. None of
these would have surfaced as a crash — they simply let bad data through.

**Still unchecked: 617 non-gate business-rule hooks** (39 submit-side-effects, 133 lifecycle-other,
17 warnings, 7 auto-compute, 5 field-validation, 415 field-autofill, 1 ui-hook-with-rule).
The submit-side-effects are next and carry the most risk, since they post ledger entries and create
linked documents.

## Phase 2b — all 39 submit-side-effects verdicted (2026-08-01)

| Verdict | Count |
|---|---|
| `ENFORCED` — Django performs an equivalent effect | 17 |
| `N/A` — the hook makes no server call (UI only) | 12 |
| `GAP` — no equivalent effect | **5** |
| `UNMAPPED` — `Euler *`, out of scope | 5 |

### The 5 gaps are all the same thing: revenue is not posted

The reference bridges its custom doctypes into standard ERPNext accounting by calling a
`*_sales_invoice` server method on submit. Django implements that bridge for **VAS packages**
(`vas._create_vas_invoice`) and **used-vehicle purchases** — but not for these five:

| Doctype | Reference effect | Django today |
|---|---|---|
| **Counter Sale** | `counter_sale_sales_invoice` | stock IS decremented, but **no revenue is recognised** |
| **Vehicle Fittings** | `vehicle_fittings_sales_invoice` | no `submit()`, no signal |
| **Inspay Creation** | `inspay_sales_invoice` | no `submit()`, no signal |
| **Regpay Creation** | `ltrt_sales_invoice` | no `submit()`, no signal |
| **Exchange Vehicle Master** | `make_payment_entry_for_exchange_amount` | no `submit()`, no signal |

Counter Sale is the most consequential: over-the-counter spares sales move stock out of the godown
and never reach the ledger. Inventory and revenue disagree by exactly the value of counter trade.

### Why this is not a straightforward fix

`billing.Invoice.sales_order` is a **mandatory** FK. A counter sale has no sales order — its
`customer` is a plain `CharField`, not even a `Customer` FK. So the bridge cannot simply reuse
`Invoice.objects.create(...)` the way `_create_vas_invoice` does (which is why that helper explicitly
skips packages with no `sales_order`).

Two defensible designs, with different accounting consequences. This needs a product decision rather
than an implementation guess, and is recorded here pending one.

## Phase 2c — the 5 revenue gaps closed (2026-08-01)

**Product decision taken:** `billing.Invoice.sales_order` becomes **nullable**, and `Invoice` gains a
direct `customer` FK. The alternative — a JournalEntry-only path with no Invoice — would have created
a *second* revenue path invisible to every invoice-based report (GST return, sales register, customer
statement). One revenue path is worth the nullable FK.

Guard rails on the looser FK:

| Guard | Where |
|---|---|
| `Invoice.clean()` rejects an invoice with neither a sales order nor a customer | `billing/models.py` |
| `Invoice.effective_customer` — direct customer first, else the order's customer | `billing/models.py` |
| The 2 call sites that dereferenced `invoice.sales_order.customer` now use `effective_customer` | `billing/views.py:95`, `billing/pdf_views.py:249` |

The other 23 `sales_order` references are NULL-safe ORM lookups (`filter(...)`, `select_related`),
checked one by one rather than assumed.

### The shared bridge

`billing.post_source_revenue(source, prefix, amount, customer=None, ...)` — raises an `Invoice`,
calls `post_journal_entry()`, and stamps the source's `invoice` FK via a queryset `update()` so it
never re-enters `save()`. Idempotent (returns the existing invoice) and a no-op for a zero amount.
Modelled on the proven `vas._create_vas_invoice`.

| Doctype | Reference method | Django | Prefix |
|---|---|---|---|
| Counter Sale | `counter_sale_sales_invoice` | `CounterSale.submit` | `CS-INV` |
| Vehicle Fittings | `vehicle_fittings_sales_invoice` | `VehicleFittings.submit` | `VF-INV` |
| Inspay Creation | `inspay_sales_invoice` | `InspayCreation.submit` | `IP-INV` |
| Regpay Creation | `ltrt_sales_invoice` | `RegpayCreation.submit` | `RP-INV` |

Posting happens **after** `super().submit(user)` in every case, so a rejected submit — e.g. Counter
Sale's zero-quantity gate — never recognises revenue. There is a test for exactly that.

### Exchange Vehicle Master is a deviation, not a copy

The reference calls `make_payment_entry_for_exchange_amount`, which in ERPNext credits Accounts
Receivable from a Cash/Bank account. **No money moves in a trade-in.** Debiting Cash would overstate
cash by the trade-in value on every exchange. `ExchangeVehicle.post_exchange_settlement()` therefore
posts **Dr Used Vehicle Inventory / Cr Accounts Receivable** — same credit, honest debit. Logged in
`DEVIATIONS.md` as a deviation-with-reason.

### Verification honesty

The plan was to confirm posted values against the live reference before writing accounting code. That
turned out to be impossible: the reference is a **schema-only instance** — 0 Counter Sales, 0 Sales
Invoices, 0 Job Cards. There is nothing to observe. These 13 tests therefore encode the reference's
documented behaviour plus the in-repo `_create_vas_invoice` precedent, and that limitation is stated
in the test module's own docstring rather than left implicit.

**Behaviour matrix after Phase 2c:** 34 `ENFORCED`, 15 `FIXED`, 17 `N/A`, 10 `UNMAPPED` (all
`Euler *`, out of scope). **Zero `GAP` rows remain** among gates and submit-side-effects.

## Correction — 10 of the 12 "N/A" submit verdicts were wrong (2026-08-01)

Phase 2b reported 12 submit-side-effects as `N/A — the hook makes no server call (UI only)`.
**Ten of those twelve were wrong.** The extractor that produced the verdict took each hook body as
"text up to the next thing that looks like a hook", and its hook pattern accepted `name(frm` — which
also matches `if(frm.doc.x)`. Every body was therefore cut at its first `if(frm`, and since these
hooks open with a guard clause, what remained was the function signature and nothing else. An empty
remainder read as "no server call".

Rewritten with real brace matching (`scratchpad/hooks.py`: find the hook only where it is a key in
an object literal, then match braces to the true closing brace). Re-derived verdicts:

| Doctype | Body | Reference calls | Corrected verdict |
|---|---|---|---|
| Fuel Supplier Payment | 490ch | — | `N/A` (stands: sums a child table, no server call) |
| RTO Expenses Creation | 41ch | — | `N/A` (stands: genuinely empty) |
| Generate GST Bill | 1,388ch | `sales_gst_bill_sales_invoice` | `ENFORCED` — this doctype *is* `billing.Invoice` in Django |
| Warranty Invoice | 1,909ch | `pp_purchase_to_purchase_invoice` | **`GAP`** |
| AMC Invoice | 1,932ch | `amc_purchase_to_purchase_invoice` | **`GAP`** |
| RSA Invoice | 1,911ch | `rsa_purchase_to_purchase_invoice` | **`GAP`** |
| Spares Purchase Invoice | 2,419ch | `spares_purchase_to_purchase_invoice` | **`GAP`** |
| Service Invoice | 1,778ch | `create_service_invoice` + 3 more | **`GAP`** |
| Ledger Creation | 445ch | `create_new_journal_entry` | **`GAP`** |
| Number Plate Issue | 449ch | `create_payment_entry_for_number_plate_issue` | **`GAP`** |
| New Vehicle Sales Invoice | 921ch | `add_customer_refunds`, `vehicle_purchase_payment_je` | **`GAP`** (partial) |
| Sales Finance Entry | 2,237ch | `d_amount_update` + 2 more | **`GAP`** |

The 17 `ENFORCED` verdicts were re-checked against the corrected bodies and all hold — those hooks
are short (169–3,137ch) and their server calls were captured correctly. The 5 Phase 2c fixes hold
too. Only the `N/A` bucket was corrupted, because `N/A` was the verdict that *depended on absence*,
and a truncating extractor manufactures absence.

**Lesson, recorded because it has now bitten this audit three times:** a verdict of "nothing there"
must never rest on an extractor's silence. Absence has to be confirmed by reading the source. The
same class of bug earlier counted commented-out JS as live rules and mis-attributed 347 hooks to
`UNKNOWN` via a header regex.

### The corrected picture: 9 open gaps, mostly accounts payable

The Phase 2c work closed the *sales* side. The corrected reading shows the **purchase** side was
never posted at all:

- `vas.VASSupplierInvoice` (Warranty / AMC / RSA supplier bills) — data model only, no GL.
- `spares.PurchaseInvoice` — has `submit()`/`cancel()`, no `post_journal_entry()`.

Stock and policies arrive; the payable is never recognised. Plus `service.ServiceInvoice` has no
`submit()` at all, so **service revenue never reaches the ledger either** — the same shape of defect
as Counter Sale, in the largest-volume module.

**Submit-side-effects now: 18 `ENFORCED`, 5 `FIXED`, 9 `GAP`, 2 `N/A`, 5 `UNMAPPED` (Euler).**

## Phase 2d — the 9 corrected gaps closed (2026-08-02)

`billing.post_gl_entry(source, reference_doctype, debit_account, credit_account, amount, ...)` is the
shared primitive: one balanced two-line entry against a source document, idempotent on
(reference_doctype, reference_docname, reference_number), a no-op for a non-positive amount.
`reverse_gl_entry` posts its mirror on cancel. This is the generic form of what
`Invoice.post_journal_entry` already did for sales invoices.

| Doctype | Posting | Where |
|---|---|---|
| Spares Purchase Invoice | Dr Purchases / Cr Accounts Payable | `spares/models.py` |
| Warranty / AMC / RSA Invoice | Dr Purchases / Cr Accounts Payable (+ reversal on cancel) | `vas/models.py` |
| Service Invoice | Dr Accounts Receivable / Cr Sales Revenue | `service/models.py` |
| Number Plate Issue | Dr Cash / Cr Sales Revenue | `rto/models.py` |
| Sales Finance Entry | Dr Cash\|Bank / Cr Accounts Receivable + disbursement propagation | `billing/models.py` |
| New Vehicle Sales Invoice | advances applied to the invoice | `billing/models.py` |

Two verdicts are not fixes:

- **Ledger Creation → `ENFORCED`.** A correction to the correction: this doctype *is*
  `billing.JournalEntry` (26 field rows map to it), and `create_new_journal_entry` creates the
  journal entry, which here is the document itself. `JournalEntry.submit()` already gates on
  `approve` and `is_balanced`. The stale comment on `accounts.LedgerCreationDateMaster` saying the
  doctype "hasn't been built in Django yet" was written before that mapping existed.
- **`vehicle_purchase_payment_je` → `DEVIATIONS.md`.** Its posting cannot be determined — the method
  is app Python source the REST API does not serve, the instance has 0 `Server Script` records, and
  0 transactions to observe. Recorded rather than guessed: a wrong GL posting is worse than a
  missing one.

### Design calls worth stating

**Service Invoice posts directly; Counter Sale mints an `Invoice`.** The test asserts the difference.
The distinction is whether the document *is* an invoice. Counter Sale is a sale document with no
invoice of its own, so Phase 2c gave it one. `service.ServiceInvoice` already has an invoice number,
a GST split and its own PDF — raising a second invoice for it would double-count service work in
every invoice-based report.

**`ServiceInvoice.submit()` is a plain method, not a `DocStatusMixin` override.** The model predates
the mixin and carries its own `status` field that the service views already read; adopting the mixin
would collide with it and change that vocabulary. Flagged rather than quietly reshaped.

**Sales Finance Entry gained 5 child fields** (`actual_amount`, `disbursement_amount`, `dc_amount`,
`finance_entry_status`, `finance_name`, migration `billing/0038`). They were `Missing` rows in
`PARITY_MATRIX.csv` and the behaviour could not be implemented without them — a case where a
behaviour gap and a field gap were the same gap.

**Submit-side-effects: 19 `ENFORCED`, 13 `FIXED`, 2 `N/A`, 5 `UNMAPPED` (Euler). Zero `GAP`.**

## Phase 3 — the classification itself was wrong (2026-08-02)

The same truncation that corrupted 10 submit verdicts also corrupted the `kind` column, and far more
widely. A `before_save` whose body was cut before its `frappe.validated = false` looked like a
lifecycle hook that did nothing, so it was filed as `lifecycle-other` — a low-priority bucket — when
it is a hard gate that refuses the save.

Re-derived every row's kind from correctly brace-matched bodies. **92 rows became
`validation-gate`:**

| Was | Rows |
|---|---|
| `lifecycle-other` | 61 |
| `ui-only` | 11 |
| `warning` | 9 |
| `field-validation` | 5 |
| `auto-compute` | 2 |
| `field-other` | 2 |
| `field-autofill` | 1 |
| `ui-hook-with-rule` | 1 |

The audit had been working from "37 validation gates". The real figure is **129** — the gates were
hiding in the buckets a truncating extractor puts them in.

`on_submit` rows keep `submit-side-effect` even when they also throw: a submit hook can gate *and*
have effects, and those 39 are already verdicted. Two new columns record the evidence per row:
`blocks_save` (yes/no/unknown) and `body_chars_v2` (the correctly-matched body length), so this
claim is checkable without re-running anything.

**Coverage, stated rather than assumed:** 1,183 of 1,234 rows have a recoverable body. The 51 that
do not are all `refresh` hooks, all already classified `ui-only`, and none are business rules — they
are second occurrences within a doctype that the object-literal pattern matches once. Marked
`blocks_save=unknown` rather than silently defaulted to `no`. Of the 129 `refresh` hooks that *were*
recovered, 12 do block the save and are now gates, so `refresh` is not a safe bucket to dismiss.

**Validation gates: 17 `ENFORCED`, 10 `FIXED`, 5 `N/A`, 5 `UNMAPPED`, 92 unverdicted.**

## Phase 3a — the presence gates (2026-08-02)

Of the 92 newly-found gates, the largest single family is "Please Select \<Field\>": the reference
refuses the save until a field is filled. Pairing each message with the Django field it names
(`scratchpad/gate_verdicts.tsv`) split them mechanically — 3 already required, **22 optional in
Django where the reference makes them mandatory**.

Implemented as `clean()`, matching `rto.NumberReceiptEntryCreation.clean()`: it runs through
ModelForm (how the UI writes), reports every missing field at once rather than failing on the first,
and does not retroactively invalidate existing rows the way `blank=False` would.

| Document | Field(s) | Model |
|---|---|---|
| Warranty / AMC / RSA Invoice | `payment_type`, `pay_mode` | `vas.VASSupplierInvoice` |
| Supplier Payment | `payment_type` | `billing.SupplierPayment` |
| Customer Payment | `pay_mode` | `billing.Payment` |
| Spares Purchase Invoice | `payment_type` | `spares.PurchaseInvoice` |
| Used Vehicle Purchase Invoice | `payment_type` | `used_vehicles.UsedVehiclePurchaseInvoice` |
| RTO Income Creation | `pay_type` | `rto.RTOPayment` |
| Dealer | `gstin` | `sales.Dealer` |
| Insurance Claim | credited account, positive amount, `ref_no`, `ref_date` | `service.InsuranceClaim.submit()` |

### Three judgement calls

**Not every candidate became a gate.** `New Vehicle Sales Invoice`'s "Please Select Payment Type"
fires from a `refresh` hook — it guards the create-payment-entry button, not the save. Making
`payment_type` mandatory on every `Invoice` would have enforced a rule the reference does not have.
Verdicted `N/A` with that reasoning rather than implemented because it appeared in the candidate list.

**`InsuranceClaim` gates on submit, not on settlement status.** The first attempt hung the rule off
the `SETTLED` status transition, on the belief that the model had no submit lifecycle. It does —
`DocStatusMixin` was added in Tier 9b. The rule belongs in `submit()`, exactly where the reference
puts it. Corrected before commit.

**A gate on a field the form does not expose is unsatisfiable.** `PaymentForm` and
`SupplierPaymentForm` did not include `pay_mode` / `payment_type`, so the new `clean()` made those
screens impossible to submit — the model raised for a field the user had no way to fill. Both forms
now expose the field. This is why the gates were run against the full suite rather than only their
own tests: the failures were the ones that mattered.

Eight existing tests broke, and all eight were creating data the reference refuses (a payment with no
mode, a dealer with no GSTIN, an insurance claim settled with no reference number). They were updated
to supply the field rather than the gates weakened.

**Validation gates: 20 `FIXED`, 17 `ENFORCED`, 6 `N/A`, 17 `UNMAPPED` (Euler), 69 remaining.**

## Phase 3b/3c — the rules with logic in them (2026-08-02)

| Shape | Reference rule | Django |
|---|---|---|
| Format | `Phone number is Invalid` (×4 documents) | one shared `accounts.validators.validate_phone_number` |
| Conditional | `RC Book Received Yes and RC Book Number Need..` | `RCHandOver.clean()`, `UsedVehicleRCHandOver.clean()` |
| Exactly-one | `Please Check Only One AMC Type..` | `AMCPackage.clean()` |
| Exactly-one | `Ins Amount Credit to SS or ..to Customer` | `InsuranceClaim.clean()` |
| Minimum | `RSA Amount should be greater than 0` | `RSAType.clean()` |
| Date window | `Date must be within the last ${allowed_days} days` | `JournalEntry.clean()` |
| Zero rows | `Please Remove Fitting Amount Zero Items` | `VehicleFittings.submit()` |
| Completion | `All complaints could be completed` / rework | `FinalInspection.submit()` |
| Empty batch | `Please Give Atleast One Data in ..Child Table` | `SalesFinanceEntry.submit()` |

### Where each rule lives, and why

`clean()` for save-time rules, `submit()` for submit-time ones — matching where the reference puts
each hook. Submit-time gates raise `ValueError`, because that is what `DocStatusMixin.submit()`
already raises for a refused transition; callers catch one exception type rather than two.

The `VehicleFittings` gate runs **before** `super().submit()`, so a rejected submit never reaches the
Phase 2c revenue bridge. There is a test asserting exactly that, because the ordering is the kind of
thing that silently reverses during a later refactor.

**`LedgerCreationDateMaster` finally has a consumer.** It has carried a comment since Tier 9b saying
the doctype it gates "hasn't been built in Django yet" — that was wrong twice over: Ledger Creation
*is* `billing.JournalEntry`, and now `JournalEntry.clean()` enforces the window. `allowed_days = 0`
means no restriction, since any other reading would retroactively invalidate every voucher ever
posted.

**One gate was already enforced.** `Ledger Creation.before_submit` ("Please fill in the Approval
Details.") is `JournalEntry.submit()`, which has refused unapproved and unbalanced entries since
Tier 9b. Verdicted rather than rewritten.

**Validation gates: 32 `FIXED`, 18 `ENFORCED`, 6 `N/A`, 17 `UNMAPPED`, 56 remaining.**

## Phase 3d — the payment-sequencing family (2026-08-02)

Nine gate rows (8 documents; `Regpay Creation.refresh` appears twice in the matrix) share one rule:
before the reference's **Make Payment** button will act, `docStateCheck` requires the document to be
submitted and `draftPayCheck` requires that no unsubmitted Payment Entry already exists against it.

Django has no such button — and, more to the point, **no payment-collection flow for these documents
at all**. `pending_amount` exists on the models but is a hand-entered field: nothing derives it,
nothing decrements it, and `Payment.invoice` is a non-null FK to `billing.Invoice`, so no payment row
can point at an Inspay/Regpay/RTO Expenses document.

**Verdicted `DEVIATION`, not `N/A`.** The gates are trivially inapplicable — there is no button to
guard. Filing them `N/A` would be technically defensible and practically dishonest: it would retire
nine rows into a column of green while a real missing capability disappeared with them. What is
absent is the ability to record that an RTO agent, insurer or registration office was actually paid.
Phase 2c gave these documents their revenue posting on submit; their collection side is unbuilt.

Sized and scoped in `DEVIATIONS.md` rather than improvised here: it needs a payment model that can
point at any of these documents, a derived `pending_amount`, and the submitted-plus-no-draft
sequence. That is a feature, not a parity fix. The nine rows point at that entry, so building it
closes them.

**Validation gates: 32 `FIXED`, 18 `ENFORCED`, 9 `DEVIATION`, 7 `N/A`, 17 `UNMAPPED`, 46 remaining.**

## Phase 3n — every gate and every submit-effect verdicted (2026-08-02)

**Validation gates: 63 `FIXED`, 25 `ENFORCED`, 16 `DEVIATION`, 8 `N/A`, 17 `UNMAPPED` (Euler). Zero
unverdicted.**
**Submit-side-effects: 19 `ENFORCED`, 13 `FIXED`, 2 `N/A`, 5 `UNMAPPED`. Zero unverdicted.**

The last five gates all resolved to shape differences rather than missing rules, and two of them are
worth more than their verdict.

### Fittings are billed but not stocked

`Vehicle Fittings.before_save` enforces three stock rules against a `balance_count` on each row. None
can be written, because **no fitting line identifies a stock item**: `item_code` is free text on
`VehicleFitting` and `AdditionalVehicleFitting`, and a `BikeModel` FK on `VehicleFittingsItem`.
Nothing joins to `spares.SparesItem`.

Phase 2c gave Vehicle Fittings its revenue posting. So a fitting is now billed while nothing
decrements stock for it and nothing checks stock before committing it — **the exact mirror of the
Counter Sale defect this audit opened with**, pointing the other way. Recorded rather than patched: a
hand-populated `balance_count` would satisfy the rule and mean nothing.

### Three gaps, one missing concept

`Inspay Creation`'s prepaid/postpaid supplier limits, the payment-collection family from Phase 3d,
and `Used Vehicle Sale`'s account checks all need the same thing Django does not have: **a running
party balance**. Recorded together in `DEVIATIONS.md` rather than as three unrelated rule gaps,
because building any one of them is most of building all three.

### What the gate work found overall

Of 129 gates, **63 were genuinely missing rules that are now enforced**. A further 25 were already
enforced — and in four of those Django's version is the stronger one (live `StockLedger` reads where
the reference compares a stale row snapshot; `select_for_update` where the reference does a
client-side round-trip; DB constraints where the reference does a client check).

The 16 deviations cluster into four missing capabilities, not sixteen missing rules: party balances,
fitting-to-stock links, multi-party plate issue, and structured feedback answers. That is a more
useful shape for planning than a list of sixteen unenforced validations.

## Phase 3o — the lifecycle rules, and a correction that changes how to read the ENFORCED column

### One real accounting gap, closed

`Fuel Supplier Payment.before_submit` calls `fuel_payment_entry` to settle a batch of fuel vouchers
with the bunk. Django recorded the payment and posted nothing, so fuel purchases accumulated as a
payable that was never discharged. `FuelSupplierPayment.submit()` now posts Dr Accounts Payable /
Cr Cash|Bank — the same shape as `billing.SupplierPayment`, one step further down the chain.

### The correction: `ENFORCED` did not mean what it looked like

`New Vehicle Delivery Note.on_submit` was verdicted `ENFORCED` in Phase 2b, citing
`delivery_based_stock_update`. **The hook calls two methods and the second was never looked at.**
`service_enquiry_list_insert` seeds the first-service follow-up list, and Django creates
`service.ServiceEnquiry` in exactly one place: a CSV bulk-import view. Nothing links a delivery to a
service enquiry, so the service department never learns a vehicle was delivered.

Reclassified to `DEVIATION`. Then the obvious follow-up: **how many other `ENFORCED` submit-effects
call more than one method?** Two. Both checked immediately:

- `New Vehicle Sales Order` — evidence already named both methods. Holds.
- `Used Vehicle Purchase Invoice` — `create_new_all_chasis_no_entry` seeds `UsedVehicleRegisterNo`
  rows. Django does create them, but from Used Vehicle Master Settings rather than from the purchase
  invoice. Capability present, trigger document differs; evidence corrected to say so.

That exposure is now closed: every `ENFORCED` submit-effect either calls one method, or has had all
its methods checked.

### The 66 lifecycle rules: 17 verdicted, 49 marked `UNVERIFIED`

| | Count |
|---|---|
| `N/A` — no server call; recomputes totals or toggles display client-side | 17 |
| `UNVERIFIED` — cross-document effect, Django equivalent not individually checked | 49 |
| `UNMAPPED` — Euler | 19 |

**`UNVERIFIED` is a staging label, not a verdict, and it does not count toward done.** These 49 call
53 distinct server methods that propagate status, create master rows, cascade cancels and recompute
amounts across documents. Declaring them `ENFORCED` in bulk is precisely the move that produced the
delivery-note error corrected above, in the same phase, on a hook that had already been signed off.

They cluster into five families, which is how they should be worked rather than one at a time:
status propagation (~12), master auto-creation (~12), stock updates (~4), amount recomputation (~6),
cancel cascades (~3), plus document creation (~4) and the remainder.

## Phase 3p — first pass through the `UNVERIFIED` 49

Nine resolved on evidence, and two of them are gaps of the same class this audit opened with.

| Verdict | Rows | Evidence |
|---|---|---|
| `ENFORCED` | 3 | Final Inspection + its used-vehicle twin advance the job card via `post_save`; AMC decrements `VASStockLedger` on submit *and reverses on cancel*, which the reference hook does not do |
| `DEVIATION` | 6 | outwork spares (2), appointment→enquiry status (4) |

### Outwork spares never leave stock

`Outwork Entry Issue.before_submit` calls `stock_count_update` — parts sent to an external vendor are
decremented. Django moves **no stock at all** for `OutworkSpareItem` or its used-vehicle twin; the
only `post_save` on either issue document advances the job card's status. Grep finds those models in
migrations, forms and admin only.

Parts physically leave the godown and the ledger does not know, so stock on hand overstates by
everything currently out at outwork. Not fixed here because the return leg matters as much: crediting
back only what the vendor did not consume is part of the same change, and `OutworkSpareItem` has no
rack/bin to post against, unlike every other movement in `spares.StockLedger`.

### Appointments do not advance the enquiry

Both booking documents call `*_enquiry_status_update` on `after_save` **and** `before_submit`. No
signal connects either appointment to its enquiry. The FKs exist and nothing reads them for this.

Enquiries therefore stay open after being actioned — and the open-enquiry list *is* the follow-up
worklist, so it grows without bound and stops distinguishing an untouched enquiry from a booked one.

### 40 still `UNVERIFIED`

Twelve master-auto-creation hooks, five amount-recomputation, three remaining status, and the tail.
Still a staging label, still not counted as done. The rate through this first pass — nine rows for
roughly a dozen targeted greps and file reads — is the honest measure of what the other 40 cost:
they are individual checks, not a family that can be settled in one judgement.

## Phase 3r/3s — a gate that passed by default, and the pull-vs-push pattern

### The Phase 0 balance gate was reading a hand-typed field

`Invoice.submit()` has refused to submit while `balance_payment != 0` since Phase 0, and
`service/test_balance_gates.py` proves the gate fires. But `balance_payment` was **hand-entered** —
on the form, in the model, read by the gate, and computed nowhere.

The gate was therefore only as good as whoever typed the number, and the field defaults to `0`, so it
**waved through every invoice where nobody typed one**. That is worse than having no gate: the matrix
recorded it as enforced and a passing test proved it fired.

`Invoice.recalculate_balance()` now derives it — `final_amount − advance_amount − COMPLETED payments`
— called from `save()` and from a `post_save` on `Payment`, so it follows the money rather than the
form. Only completed payments count; treating a pending payment as settled is how the gate would have
been talked around.

**The failure mode, named:** a field that one half of the system writes and another half reads, with
nothing joining them. This is the third instance in three rounds — fuel payments meeting an unlinked
bunk, fittings revenue meeting unlinked stock, and now a gate meeting an underived number. Both
matrices check that things *exist*; neither has a column for whether two things that should connect
actually do.

### Pull versus push

Four `form_in_check` rows verdict `ENFORCED`, and the reasoning generalises. The reference pushes the
document total and discount up to the job card so it holds a running accumulated figure. Django
derives instead: `ServiceInvoice.calculate_totals()` aggregates labour, spares and outwork from the
stage documents at the point of use. Same numbers — but no accumulator to go stale when a stage
document is amended or cancelled.

`updatePastComplaint` is the same shape and verdicts `N/A`: the reference maintains a per-vehicle
complaint history list, Django keeps `ComplaintDetail` rows on each job card permanently and the
history is a query away.

**Running totals: 78 `FIXED`, 51 `ENFORCED`, 26 `DEVIATION`, 30 `N/A`, 41 `UNMAPPED`, 27
`UNVERIFIED`.**
