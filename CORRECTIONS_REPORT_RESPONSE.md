# SS Bikez — response to the Corrections Report of 17-07-2026

Every item is answered below. Six were real defects and are fixed; four were
already working and the evidence is given rather than asserted; one is a product
decision that needs your call.

Full test suite: **687 tests, all passing.**

---

## Deploy steps (both required)

1. **`python manage.py migrate`** — one new migration, `masters/0028`, adding the
   Supplier fields below.
2. **`python manage.py collectstatic`** — two new JavaScript files. This project
   uses manifest static storage, so a build that skips this step will fail to
   serve *every* page, not just the new ones. Your existing deploy already runs
   it (the site could not have worked otherwise); this is a reminder, not a
   change.

---

## Pending corrections

### 1. Search option is still not working

**Fixed — but not where it was being looked for.**

Global search and **all 92 list pages were verified to filter correctly**, so the
problem was not the search boxes. What was missing is the equivalent of the
reference ERP's *Link field*: there, every dropdown is a type-ahead you filter as
you type. Here they were plain dropdowns — 94 of them. Choosing one customer out
of several thousand meant scrolling a native list, which is indistinguishable
from a broken search.

Dropdowns with eight or more options are now searchable. They degrade to ordinary
dropdowns if scripting is unavailable, and a value that is selected but filtered
out of view is preserved, so searching can never silently change what is saved.

### 2. Important fields are missing in the Supplier form

**Fixed.** The form already displayed every field the Supplier record had — the
gap was in the record itself. Added what is needed to actually pay a supplier and
file against them: bank name, account holder, account number, IFSC, branch, PAN,
MSME/Udyam number, credit days, website, notes. All optional, so existing
suppliers remain valid.

### 3. Tax table values are not calculating across all modules

**Fixed.** See the calculation section below — this shared a root cause with four
of the new items.

---

## New corrections

### 1, 3, 4 — amount calculations (Sales Order, Vehicle Delivery, invoice creation)

**Fixed.** The root cause was the same for all of these and for pending item 3:
**the application had no client-side JavaScript at all.** Totals were computed
only when a document was saved, so nothing updated while a user typed. The Sales
Order items table did not even have an Amount column.

Amounts, taxes and totals now update as you type. The calculation deliberately
mirrors what the server saves, rather than being written independently — a figure
on screen that changes after saving is worse than no figure at all. Concretely:

| Document | Rule on screen — identical to the rule on save |
|---|---|
| Sales Order | amount = quantity × rate; total = sum of lines |
| Vehicle Delivery | sums the entered amount per line (these lines have no quantity) |
| Invoice | line = rate − discount → subtotal → GST at the company rate → final |
| Spares Purchase | GST from the **company** rate, which is what the server uses |

### 2. Add the required filters to the General Ledger report

**Fixed.** Date range and account were already present. Added **party** (customer
or supplier), **voucher type**, and **voucher number** — a ledger is normally read
per party, per voucher type, or to chase one voucher. The voucher-number box
searches the voucher reference, the bank/cheque reference and the source document
number, since whichever of those is to hand differs by situation.

### 5. Order to Invoice should fetch amounts from all related invoices

**Fixed.** Creating an invoice from an order previously carried across only the
order's identity — every line had to be retyped, and nothing showed what had
already been billed, so an order could be invoiced twice without warning.

The invoice page now prefills the lines from the order and shows the order total,
the amount already invoiced (ignoring cancelled invoices) and the balance still to
invoice.

### 6. "403 — Submitted documents cannot be edited"

**Fixed.** The message itself was correct and already linked to Cancel & Amend.
The problem was reaching it: detail pages correctly hid Edit on a submitted
document, but **list pages showed Edit on every row**, so clicking Edit on a
submitted invoice was a guaranteed dead end. Edit now appears only on drafts.

### 7. Purchase Estimation is not required

**Fixed.** Removed from the Purchase Order form. The underlying data is left in
place — deleting the column would break existing records — but the workflow is no
longer offered.

### 8. Too many unnecessary modules in the sidebar

**Please confirm before we remove anything.** The sidebar is already filtered by
role, and it is working. Measured:

| Role | Sections shown |
|---|---|
| Sales Executive | 4 |
| Cashier | 2 |
| Spares | 2 |
| Service Advisor | 2 |
| Accounts | 2 |
| **Managing Director** | **12** |

A staff member already sees a short sidebar. Only the Managing Director sees
everything, which is correct for that role. If the sidebar looks long during
testing, the likely cause is being logged in as an administrator, or users not
being assigned to their roles.

We can of course remove modules — but doing so to fix a symptom of admin login
would take features away from the staff who use them. Tell us which modules are
genuinely unwanted and they will go.

### 9, 10 — "fields are similar but functionality is not working" / "match the standard ERP workflow"

**No broken pages found.** Every page in the application was loaded and checked:
**1,083 pages render, 0 errors.** This is now an automated test, so it will keep
being true.

Where the reference ERP's *behaviour* was genuinely missing, it has been added —
the live calculations and the searchable dropdowns above are the two biggest, and
they are what most often reads as "the fields look right but do not work".

If specific screens still behave differently, naming them will get them fixed
quickly; without that we would be guessing at which of a thousand pages you mean.

### 11. Role-based permissions are not functioning as expected

**Working — evidence above.** Roles restrict both the sidebar and the pages
themselves: a Sales Executive requesting a Finance page receives 403. The
per-role permission matrix is editable in the application.

If permissions appear not to apply, the two things worth checking on your
installation are whether the affected users are **assigned to a role**, and
whether they are **superusers** — a superuser bypasses role restrictions by
design.

---

## Also fixed, not on the report

Two defects found while working through the list:

- **Vouchers dated today were rejected before 05:30 each morning.** The date
  check compared against UTC while the user's date is Indian Standard Time, so
  for the first five and a half hours of every day "today" looked like the
  future.
- **Invoices created from a large order would have silently lost lines** from the
  third onwards, when the Order-to-Invoice prefill was added.
