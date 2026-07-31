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

## Honest status

- The **code** appears sound — 534 direct name matches plus verified transitive coverage on the
  largest entry is consistent with the 8-tier walks having genuinely happened.
- The **ledger** was incomplete, again, and the prior sign-off's description of these rows was
  inaccurate. That is now corrected here rather than left standing.
- **1,326 rows now carry real evidence** instead of blank status.
- **808 rows across 152 doctypes remain unmapped** and are recorded as such — not guessed at.
- No per-doctype human review has been done for Tier 10. That is the honest boundary; the baseline
  is a triage tool, not a verdict.
