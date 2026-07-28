# Spec: Sidebar Simplification

**Source:** Client corrections report, 2026-07-17, New Correction #8 — "There are too many unnecessary modules in the sidebar. It should be simplified to match the standard ERP layout." Related to New Correction #10 ("system should match the standard ERP workflow and functionality wherever applicable").

**Status:** Draft — needs client input on target layout before any nav restructuring. This is a product/UX decision, not something to guess at in code.

## Current State (facts, gathered 2026-07-26)

13 top-level sidebar sections, 120 individual nav links total:

| Section | Link count |
|---|---|
| Spares | 20 |
| Sales | 15 |
| Service | 14 |
| Finance | 10 |
| Used Vehicles | 10 |
| Masters | 11 |
| VAS | 9 |
| Admin | 9 |
| RTO | 7 |
| Vehicle Master | 5 |
| Customers | 4 |
| Reports | 4 |
| Main | 2 |

Already fixed this session (from item #7/#11 in the same report): the Purchase Estimation feature is no longer creatable and could be dropped from any future nav entirely (it was already unlinked from the sidebar before this pass, so it doesn't appear in the count above).

## Why This Needs Client Input, Not a Guess

"Simplify to match the standard ERP layout" doesn't name which ERP, or which of these 120 links the client considers "unnecessary." Cutting or hiding the wrong ones risks breaking a workflow someone at the dealership actually depends on daily. Three plausible readings of the complaint, each with a different fix:

1. **Too many top-level sections** — the 13 sections themselves should collapse into fewer, broader categories (e.g. Sales / Inventory / Finance / Service / Settings / Reports — a ~6-section pattern common in Tally/Zoho-style ERPs), with today's sections becoming sub-groups or tabs within those.
2. **Too many links within sections, not too many sections** — e.g. Spares' 20 links could be trimmed or reorganized (some are genuinely rare-use, like `MRP Price Revisions` or `PO Used Qty Report`) while the 13-section structure itself stays.
3. **Specific modules the client considers dead weight** — separate from count, they may mean particular features (Purchase Estimation was one; possibly RTO, VAS, or Used Vehicles feel like scope creep beyond what a "standard" dealership ERP needs, if this dealership doesn't actually sell used vehicles or handle RTO in-house).

## Candidate Consolidation Groupings (for discussion, not a decision)

If the answer is reading #1, a rough standard-ERP-shaped regrouping might look like:

- **Sales** (Sales + Customers + Vehicle Master + a "New Vehicle Sales" grouping of today's separate sections)
- **Inventory** (Spares + Masters' stock-related items)
- **Service** (Service, unchanged — already a coherent single domain)
- **Finance** (Finance + RTO's payment-related items, since RTO registration fees are a finance-adjacent workflow)
- **Used Vehicles** (kept separate — genuinely distinct workflow from new-vehicle Sales)
- **Settings** (Masters' pure-configuration items + Admin, consolidating today's scattered "*Settings" links across Spares/Used Vehicles/Customers sections into one place)
- **Reports** (unchanged)

This would take 13 sections to roughly 7, without deleting a single feature — purely regrouping.

## Recommended Next Step

This is a design/IA (information architecture) exercise, not a code task to jump into. Per this project's own conventions, UI restructuring of this scope should go through the `/spartan:ux` workflow (at minimum the `prototype` phase, since existing design tokens already exist in this app) before any template changes — reshuffling nav for 120 links without a plan risks the same kind of "everything technically still works but nothing is where a Sales Executive expects it" complaint that prompted this ticket in the first place.

**Question to put back to the client before starting that design pass:** which of the three readings above matches their intent, and if it's #3, which specific modules/sections do they consider unnecessary (RTO? VAS? Used Vehicles?) — since removing an entire module is a very different scope than regrouping the same 120 links under fewer headings.
