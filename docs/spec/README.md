# The build specification

`SSBIKEZ_BUILD_SPECIFICATION.html` is the document the client approves. Once
signed, the system is measured against it rather than against the reference ERP
directly — which is what stops every deliberate design decision coming back as a
defect on the next review.

## It is generated, not written

Every count, document list, screen address, ledger posting and rule total in it
is read out of the running application. A specification whose numbers are typed
by hand is a second thing to keep in sync, and the first thing to go stale — and
a stale spec is worse than none, because people trust it.

To regenerate after the system changes:

```bash
export DJANGO_SECRET_KEY=...        # any value; the scripts only read metadata
export DEBUG=True
python scripts/derive_spec.py  docs/spec/_source     # reads models + URLs
python scripts/build_spec.py   docs/spec             # writes the HTML
```

`scripts/derive_flows.py` prints the document chains by walking real foreign
keys between lifecycle documents. Use it to check Section 8 after adding or
re-pointing a link — the flows in the spec came from its output rather than from
anyone's memory of how the system fits together.

## What the sections are for

Most of the document describes what exists. Two sections do different work and
are the reason it is worth signing:

- **Section 3 — Out of scope.** Multi-company, the Euler brand, and platform
  tooling. Each is a thing the reference ERP has and we deliberately do not.
- **Section 9 — Deliberate differences.** Places we did not copy the reference,
  each with the reason. This is the section that converts "why doesn't it match
  the reference?" into a decision that was already made and agreed.

Section 11 states what approval does *not* cover — UAT, report reconciliation,
data migration — so that scope is explicit rather than assumed in either
direction.

## Keeping it honest

If a difference is discovered later that is not in Section 9, that is a genuine
finding and the section is wrong — add it, do not argue it. The value of the
document is entirely in it being complete and true; a spec that omits an
inconvenient difference buys one quiet review and loses the argument permanently
the next time.
