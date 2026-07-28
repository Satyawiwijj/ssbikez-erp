# Auth-bypass patterns found via /cso audit (2026-07-27)

## Pattern 1: insecure defaults on unset env vars

`DEBUG = os.environ.get('DEBUG', 'True') == 'True'` defaults to the INSECURE
value. Any Django (or similar) boolean security setting sourced from an env
var must default to the safe value, not the convenient one — an admin who
forgets to set it should get a loud failure, not silent insecurity. Fixed in
`ssbikez/settings.py` (commit fef762f): default flipped to `'False'`, which
made the existing "placeholder SECRET_KEY" startup guard actually effective
by default instead of only firing when DEBUG was already correctly set.

**Lesson:** when auditing config-from-env patterns, check what happens with
*zero* env vars set, not just the documented/expected ones.

## Pattern 2: framework login entrypoints bypass custom auth flows

This app's real login (`accounts/views.py` `login_view` → `verify_otp`)
requires OTP + has account lockout. Django's stock `/admin/login/` is a
second entrypoint into the SAME session mechanism (Django sessions aren't
scoped to `/admin/`) that has neither — found via `/cso`, fixed via
`accounts/admin_otp.py` patching `admin.site.login` onto the existing
singleton (not a new `AdminSite()`, to avoid re-registering every
`ModelAdmin`).

**Lesson for future audits:** whenever an app builds a custom auth flow
(2FA, lockout, rate limiting) on top of a framework's default auth, grep for
every OTHER way the framework can call its own `login()`/session-creation
function. In Django specifically: `/admin/login/`, DRF's `TokenAuthentication`
if ever added, any `LoginView` wired directly instead of through the app's
own view, management commands that call `login()`. Each one is a potential
bypass unless explicitly routed through the same flow.

## Pattern 3: gate on identity-change, not a before/after boolean

First attempt at fixing Pattern 2 checked `was_already_authenticated`
(boolean) before delegating to the framework's login view, and skipped
interception if `True`. That has a live bypass: an attacker who already
holds ANY authenticated session (even a legitimately-obtained low-privilege
one) can re-submit a DIFFERENT, higher-privilege account's correct
credentials through the same entrypoint and get silently switched into that
session — `was_already_authenticated` is `True` in both the safe case (same
user re-visiting) and the exploit case (switching to a different user), so a
boolean can't tell them apart.

**Fix:** capture the actual identity (`user.pk`) before and after, and treat
it as "a login just happened" whenever the pk changed — including a change
FROM one authenticated user TO another, not just anonymous-to-authenticated.

## Pattern 4: don't infer failure from HTTP status when multiple failure modes share one status

When wiring shared lockout/rate-limit logic across two entrypoints for the
same account, don't use "did the form re-render (200) vs redirect (302)" as
the failure signal if the framework's form can render 200 for reasons OTHER
than wrong credentials (e.g. `AdminAuthenticationForm.confirm_login_allowed`
rejects a CORRECT password for a non-staff account with the same 200 a wrong
password gets). That conflation let a legitimate user's own correct password
count as a failed attempt and risk locking them out of the real app.

**Fix:** determine "were the credentials actually wrong" independently and
directly — e.g. call `authenticate()` yourself (read-only, no side effects,
safe to call twice) rather than pattern-matching the framework's response.

---

These four patterns compound: fixing an auth bypass by patching a framework
entrypoint is exactly the kind of change that looks simple, obviously
correct on first read, and had three distinct real bugs across three review
rounds before it actually closed the gap without introducing new ones.
Treat any patch to a framework auth entrypoint as needing the same
rigor (independent review, live reproduction of the edge cases, not just
reading the diff) as the original vulnerability did.
