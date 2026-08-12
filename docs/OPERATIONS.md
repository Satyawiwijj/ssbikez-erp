# SSBikez ERP — Deployment & Operations Runbook

For whoever deploys, operates, or takes over this system. `README_SETUP.md` covers local
development; `PRODUCTION_DELIVERY_REPORT.md` covers what was built. This covers running it.

Every value below was read from `ssbikez/settings.py`, not remembered.

---

## 1. Environment variables

The application **refuses to start** in production unless the first two are set. That is
deliberate: an unconfigured deployment used to boot cleanly with a placeholder secret key.

| Variable | Default in code | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | placeholder | **Boot fails** with `DEBUG=False` if left at the placeholder |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | **Boot fails** with `DEBUG=False` unless a real host is listed |
| `DEBUG` | `False` | Fail-safe. Only `True` opts into development behaviour |
| `DATABASE_URL` | `sqlite:///db.sqlite3` | Set to PostgreSQL in production |
| `CSRF_TRUSTED_ORIGINS` | localhost | Must include the production origin, with scheme |
| `SECURE_SSL_REDIRECT` | `True` when `DEBUG=False` | Set `False` only if the proxy already redirects, to avoid a loop |
| `SECURE_HSTS_SECONDS` | `0` (off) | **See section 3 before enabling** |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS` | `True` | Only applies once HSTS is on |
| `SECURE_HSTS_PRELOAD` | `False` | Only applies once HSTS is on |
| `EMAIL_HOST` / `EMAIL_PORT` / `EMAIL_USE_TLS` | Gmail SMTP, 587, True | |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | empty | Required for password-reset codes to send |
| `DEFAULT_FROM_EMAIL` | `SSBikez ERP <noreply@ssbikez.com>` | |
| `EMAIL_TIMEOUT` | `10` | Seconds |

Verify a configuration before trusting it:

```bash
python manage.py check --deploy
```

One warning is expected and intentional — `SECURE_HSTS_SECONDS` — see section 3. Anything else
is a real finding.

---

## 2. Deploying

`render.yaml` describes the whole service. The build step runs, in order:

```
pip install -r requirements.txt
python manage.py collectstatic --noinput     # mandatory: WhiteNoise uses a manifest,
                                             # and every page 500s without it
python manage.py migrate
python manage.py create_default_superuser
```

`collectstatic` is not optional. Static files are served through WhiteNoise's
`CompressedManifestStaticFilesStorage`, which looks every asset up in a manifest built by that
command. Skip it and every page fails, not just the styling.

---

## 3. HSTS — a decision to make deliberately, once

HSTS is **off by default and should stay off until HTTPS has been stable in production for a
while.**

The reason is that HSTS is not a server setting a browser consults each time — the browser
**caches the instruction** and refuses plain HTTP for that domain for the whole period. If the
certificate then lapses inside the window, the site becomes unreachable and **there is nothing
you can change server-side to fix it**. Visitors are locked out until the certificate is valid
again or the cached period expires.

When HTTPS has been running reliably:

```
SECURE_HSTS_SECONDS=31536000     # one year
```

Start smaller (`86400`, one day) if you want a reversible trial first.

---

## 4. Health checks

| Endpoint | Checks | Meaning of failure |
|---|---|---|
| `/health/live/` | Nothing. Process is up | **Restart the container** |
| `/health/ready/` | Database answers `SELECT 1` | **Remove from rotation**, leave running |

`render.yaml` points `healthCheckPath` at `/health/ready/`, which is the correct one for
deciding whether a new instance may take traffic.

Liveness deliberately does **not** touch the database. If it did, a database blip would restart
every instance — and restarting cannot fix a database, so a short outage would become a restart
loop.

Both are unauthenticated by necessity: a load balancer has no session. Neither reveals anything
beyond up/down.

---

## 5. Rolling back

**All 16 data migrations are reversible** — each passes a real `backwards` function, verified
2026-08-12. A bad release can be unwound:

```bash
python manage.py migrate <app> <previous_migration_number>
```

Before any production migration, rehearse it against a **copy of live data**. Every migration in
this repository has been run against an empty test database and a populated dev database; none
has been run against the client's production data, which is the one meaningful difference.

Take a database backup immediately before migrating. That is the real rollback path — migration
reversal recovers schema, not data that a migration transformed.

---

## 6. The regression gates

Four automated gates run with the suite (`python manage.py test`). Each exists because a real
defect got past everything else, and each has been verified by deliberately reintroducing the bug
it protects against.

| Gate | Protects against | Current |
|---|---|---|
| `accounts/test_page_smoke.py` | A page that fails to load | 1,085 pages, 0 broken |
| `accounts/test_form_submit_smoke.py` | A form that crashes when actually submitted | 387 forms, 0 crashes |
| `accounts/test_post_smoke.py` | A write path that crashes on an empty body | 1,086 paths |
| `accounts/test_template_vars.py` | A view computing a value it never passes to the template | 513 pages, 0 findings |
| `accounts/test_search_audit.py` | A search box the view never reads | 17 filtering, 0 ignoring |
| `e2e/` (Playwright) | A flow that breaks in a real browser | 25 tests |
| CI: `pyflakes` | An undefined name on a path no test exercises | 0 |

**`python manage.py test` runs all of these, including the browser suite.** Django's test
discovery walks the whole source tree rather than only `INSTALLED_APPS`, so `e2e/` is collected
without being named — 753 tests, of which 25 are `e2e.*`. Confirm it for yourself with
`DiscoverRunner.build_suite([])` rather than trusting this paragraph.

That has one consequence worth knowing before you touch CI or a container image: the browser
tests are **not optional**. Running the suite without `requirements-e2e.txt` and a Chromium
binary installed does not skip them — it fails at collection time on `import playwright`. Install
both:

```bash
pip install -r requirements.txt -r requirements-e2e.txt
python -m playwright install --with-deps chromium
```

**Two things to know about the form-submission gate**, because it is the most valuable and the
easiest to weaken:

- Its **reach depends on its fixture**. A page whose required dropdown has no options cannot be
  filled, so the view fails validation and its success path is never tested. Blocked pages went
  51 → 0 by adding seed data. If you add a document type with a new required link, add a row for
  it or that page silently stops being covered.
- It asserts **"does not crash"**, not "saved the right thing". Business correctness belongs in
  each feature's own tests.

---

## 7. Known operational limits

Stated so they are decisions rather than surprises:

1. **No user acceptance testing has been done.** Automated gates find crashes; they do not find
   "this figure is wrong for how we actually work".
2. **No migration has run against production data.** See section 5.
3. **Spares batch/lot tracking does not exist** — see `docs/audit/DEVIATIONS.md`. Warranty
   provenance, recall scoping and shelf-life rotation are unavailable until it is built.
4. **The reference ERP comparison is structural, not numerical.** Their test server holds one
   sales order and no invoices, so no figure produced here has been diffed against a figure
   produced there.
