# Tier 10 — the 3,104 rows that were never walked at all (2026-08-01)

## Why this exists

Tier 9b existed because 87 "main nav" doctypes had matrix rows scaffolded from the reference API
but never actually cross-checked, while earlier narrative reports described several of them as
"confirmed." With Tier 9b closed (all 87 verified), the obvious next question was whether the same
thing was true of the **3,104 rows still sitting at blank status** — which every prior sign-off
described as "`Euler *` workspace duplicates, generic platform tooling, and doctypes never reached
by any tier."

That description turned out to be **partly wrong**, and in the same direction as before.

## What the 3,104 rows actually are

| Category | Rows | Doctypes | Verdict |
|---|---|---|---|
| `Euler *` (separate brand/workspace) | 765 | 34 | Genuinely out of scope — precedent already documented |
| Generic platform tooling (Data Science, TeleCMI, Chat, bulk-import/search helpers) | 205 | 27 | Genuinely out of scope |
| **In-scope SS Bikez doctypes** | **2,134** | **254** | **Not out of scope. Never populated.** |

The in-scope bucket includes the core of the application:

| Doctype | Blank rows | Rows previously filled |
|---|---|---|
| Job Card Creation | 109 | 10 |
| New Vehicle Sales Order | 63 | 6 |
| New Vehicle Sales Invoice | 58 | 1 |
| Counter Sale | 41 | 1 |
| Spares Purchase Invoice | 37 | 1 |
| Counter Sale Return | 30 | 1 |

These are exactly the doctypes the 8 priority tiers claim to have walked. The walks did happen — the
code is there, as the baseline below shows — but the matrix rows backing those claims were never
filled in.

## The automated baseline

Mapped 102 of the 254 in-scope doctypes to Django models with confidence (1,326 rows). The other 152
doctypes / 808 rows are **deliberately left unmapped**: they are mostly child tables whose parent is
ambiguous from the name alone (`Job Card Chasis Table` / `Table2` / `Table3`, `Engine Details
Table`, `Labor Spares Items`), and the Tier 9b lesson was that a mapping asserted without checking
is worse than an admitted gap.

Ran the same field matcher that established the Tier 9b baseline, including both bug fixes it
needed (plain `ForeignKey`/`OneToOneField` fields, and reference spelling variants — extended here
with `vechile`→`vehicle`, `appoinment`→`appointment`, `labour`→`labor`, `mehanic`→`mechanic`).

Result across the 1,326 mapped rows: **534 Match, 395 Missing, 397 N/A** (layout breaks).

## Read this before treating a Tier 10 `Missing` as a gap

Same caveat as Tier 9b, and it matters more here. Spot-checking `Job Card Creation` — the largest
single entry, 69 `Missing` rows — shows what these actually are:

| Group | Rows | What they really are |
|---|---|---|
| AMC/RSA/warranty flags | 13 | `vas.AMCPackage` / `RSAPackage` / `ProtectionPlusPackage`, linked via `customer_vehicle` |
| Insurance claim/estimate state | 7 | `service.InsuranceClaim` / `InsuranceEstimation`, both FK'd to `job_card` (`related_name='insurance_claims'` / `'insurance_estimations'`) — **verified, not assumed** |
| Inspection tables | 8 | `service.VehicleConditionItem`, built in Tier 9b round 17 |
| Vehicle identity (`chasis_no`, `engine_no`, `register_no`) | — | `customer_vehicle.vehicle` (`customers.VehicleStock.chassis_no` / `engine_no`) |

The reference models Job Card Creation as one fat 109-field doctype. Django **decomposes** it into
stage documents and linked records — Bay In/Out, Final Inspection, Labor Charges Alteration,
Insurance Claim, VAS packages, the condition checklist. That is a deliberate architectural
difference this audit has documented repeatedly, not 69 missing capabilities.

So: `Missing` here means *"no same-named field on the mapped model."* It does **not** mean the
capability is absent. Converting these into real verdicts requires the same per-doctype human review
the 87 Tier 9b doctypes received.

## Second pass — mapping the child tables (2026-08-01)

The 152 initially-unmapped doctypes were overwhelmingly child tables whose parent is not inferable
from the name (`Job Card Chasis Table2`, `Labor Spares Items`, `Reg Pay Party`). Rather than leave
them, I mapped them by hand against the real model list — **54 more doctypes / 470 rows**. Several
resolved to child tables built earlier in this very audit (`rto.NumberReceiptEntryItem`,
`rto.NumberPlateIssueItem`, `service.InspayCreationItem`, `billing.SalesFinanceEntryItem`), and
several to per-section inspection models that already existed (`service.EngineDetailRow`,
`ChasisDetailRow`, `LightDetail`, `JobCardSupervisorObservation`).

The mapping script validates every entry against the real model list before applying it and rejects
anything that does not exist — it caught one bad guess (`Spares Receipt Item`, no such model) which
was dropped rather than written.

Result on those 470 rows: **256 Match, 158 Missing, 56 N/A** — a 54% direct match rate, again
consistent with the child tables genuinely having been built.

### A finding worth owning

Spot-checking `Number Receipt Entry Party` against `rto.NumberReceiptEntryItem` — a table **built
earlier in this audit (round 15)** — shows it carries 4 fields against the reference's 11. Django
keeps `rate`/`cgst`/`sgst`/`total` on the header (`NumberReceiptEntryCreation`) rather than per
party row, so the per-vehicle amount breakdown genuinely is not there. That is a real (small) gap in
work this audit produced, not in legacy code, and it is recorded here rather than glossed over.

## Honest status

- The **code** appears sound — 534 direct name matches plus verified transitive coverage on the
  largest entry is consistent with the 8-tier walks having genuinely happened.
- The **ledger** was incomplete, again, and the prior sign-off's description of these rows was
  inaccurate. That is now corrected here rather than left standing.
- **1,796 rows now carry real evidence** instead of blank status (1,326 + 470 from the second pass).
- **338 rows across 98 doctypes remain unmapped** and are recorded as such — not guessed at. These
  are the genuinely ambiguous residue (`Service Invoice Child`, `PP Amount Child Table`,
  `Dealer RSA Table`) where picking a parent would be invention rather than mapping.
- No per-doctype human review has been done for Tier 10. That is the honest boundary; the baseline
  is a triage tool, not a verdict.

## Phase 1 — verified against the LIVE reference server (2026-08-01)

With read-only live access authorised, the audit stopped inferring from the extracted markdown and
checked the real server (`scripts/reference_api.py`, GET-only by construction). All **429 doctypes
in the `Ssbikez` module** were fetched, 0 failures.

### Correction: the "spec drift" that prompted this phase was not real

The plan for this phase opened by claiming the extraction had drifted — *"Job Card Creation has 119
fields live vs 109 in the spec."* **That was wrong, and it was my error.** The 109 came from grepping
a markdown table; the **matrix itself already had all 119 rows** for that doctype. The live diff
settles it:

| Check | Result |
|---|---|
| Live doctypes absent from the matrix | **0** |
| Live fields absent from the matrix | **0** |
| Matrix fields no longer on the live server | 1,246 — of which **1,245 are layout breaks**, an artefact of my diff excluding layout types on one side only |
| Genuinely stale rows | **1** (`New Vehicle Sales Invoice.gst_split_cgst_sgst_igst`, a Computed/virtual field, already `Match`) |

So the extracted spec is **complete and current**. That is a better outcome than the plan assumed,
and the plan's premise is corrected here rather than left standing.

### What live access actually bought

The real value was not drift detection — it was the **parent link**. Every `Table` field's `options`
names the child doctype it embeds, so inverting that gives child → parent for **179 child tables**.
That is precisely what name-matching could never infer, and it closed the entire unmapped backlog:

| | Rows |
|---|---|
| In-scope unmapped before | 338 (98 doctypes) |
| Mapped to a Django model via the live parent | 255 |
| Closed as `Deviation` (deliberately not mapped) | 83 |
| **In-scope unmapped after** | **0** |

Remaining blank rows: **970** — exactly `Euler *` (765) + platform tooling (205), the genuinely
out-of-scope set. Nothing in-scope is unexamined any more.

### An automated resolver that was built, tested, and thrown away

A scoring heuristic was written to pick the Django child model automatically. Spot-checking its
output killed it: it mapped `Final Inspection Spares Issue Table` → `VehicleConditionItem` (a
condition checklist, not a spares table) and `Ledger Name List Child` → `JournalEntry` (the parent,
not a child). It was discarded and the 98 doctypes were hand-mapped against the live parent instead.

The live parent is reliable; scoring a child model from it is not. Worth recording, because the
heuristic looked convincing on the summary line — 15 "resolved" — and was wrong in at least 3 of them.

### The round-17 collapse validated a third time

Sixteen of the unmapped doctypes turned out to be Used Vehicle Job Card inspection tables
(`Brake Details Table`, `Bulb Details Table`, `Chain Details Table`, `Clutch Details Table`,
`Oil Seals Details Table`, `Packing Details Table`, …). All map onto the single
`service.VehicleConditionItem` built in Tier 9b round 17. Had that round built eight literal tables
per parent, each of these would now be another migration.

### Deliberately left unmapped (16 doctypes, 83 rows, recorded as `Deviation`)

Two clusters, both principled rather than lazy:
- **Itemized invoice-line tables** (`Service Invoice Child`, `Sales Invoice Bill Details`,
  `Sales Invoice Spares List`, …) — Django computes invoice totals from the labor/spares/outwork
  sources instead of storing snapshot lines. A documented boundary since Tier 9b round 1.
- **Genuinely ambiguous** (`Dealer RSA Table`, `PP Amount Child Table`, `GST Item Child`) — the
  Dealer\* cluster has four near-identical Django models and the live meta does not disambiguate.
  Picking one would be invention.
