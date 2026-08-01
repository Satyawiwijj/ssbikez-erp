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

## Honest status

- **37 hard gates enumerated**; 2 found unenforced and fixed; 25 have enforcement code present but
  **have not been read line-by-line** to confirm they implement the reference's specific condition.
  That per-gate read is the obvious next step and has **not** been done.
- **39 submit-side-effects, 133 lifecycle-other, 7 auto-compute, 5 field-validation, 17 warnings**
  (201 rows) are enumerated but **not yet checked at all**.
- **415 field-autofill** hooks are convenience behaviour (form fetches a dependent value). These
  matter for UX fidelity but not for data correctness; lowest priority.
- **580 presentation-only** hooks need no Django equivalent.

So: the critical set is enumerated and the two outright holes are closed, but this is the
*beginning* of behaviour parity, not the end. The honest headline is that ~1,234 behaviours were
previously unmeasured and are now counted, classified, and prioritised.
