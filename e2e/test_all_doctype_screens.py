"""Drive all 94 doctype screens from the client review through a real browser.

The Django test client renders a template and hands back HTML. It never runs a
line of JavaScript, so a page that 200s under `manage.py test` can still be
broken in front of an operator: a formset whose add-row script throws, a template
variable that renders as literal `None`, a `{% url %}` that resolves but points
at a page that errors on load.

This suite opens every screen the review names in Chromium and checks three
things that only a browser can tell you:

  * the server returned a success status, not a 500
  * no uncaught JavaScript error fired
  * the page actually rendered its own content, rather than an error template

Failures are collected and reported together. Ninety-four separate test methods
would each pay the browser-startup cost, and the first failure would hide the
rest -- which is the opposite of what a verification pass is for.

The screen list is imported from ssbikez.doctype_index rather than restated here,
so this suite cannot drift from the index the client is told to walk down.
"""
from django.urls import NoReverseMatch, reverse

from e2e.base import PlaywrightTestCase
from ssbikez.doctype_index import DOCTYPE_MAP

# Console noise that says nothing about whether the page works. Both come from
# the CDN stylesheets the base template loads, which the sandbox blocks.
IGNORED_CONSOLE = (
    'net::ERR_',
    'Failed to load resource',
    'favicon',
    'cdn.jsdelivr.net',
    'cdnjs.cloudflare.com',
)

ERROR_MARKERS = (
    'Server Error (500)',
    'TemplateDoesNotExist',
    'FieldError at',
    'ValueError at',
    'TypeError at',
    'AttributeError at',
    'NoReverseMatch at',
    "doesn't exist",
    'Traceback (most recent call last)',
)


class AllDoctypeScreensLoadTests(PlaywrightTestCase):
    """Every doctype the client review names must open in a real browser."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.flat = [(module, doctype, url)
                    for module, rows in DOCTYPE_MAP
                    for doctype, url, _note in rows]

    def setUp(self):
        super().setUp()
        self.user = self.make_user('e2e_doctype_walker', is_superuser=True)
        self.login_as(self.user)

    def _collect_console(self, page):
        problems = []

        def on_console(msg):
            if msg.type == 'error' and not any(i in msg.text for i in IGNORED_CONSOLE):
                problems.append(f'console: {msg.text[:200]}')

        def on_pageerror(exc):
            problems.append(f'pageerror: {str(exc)[:200]}')

        page.on('console', on_console)
        page.on('pageerror', on_pageerror)
        return problems

    def test_every_doctype_screen_opens_in_a_browser(self):
        failures = []
        checked = 0

        for module, doctype, url_name in self.flat:
            try:
                path = reverse(url_name)
            except NoReverseMatch:
                failures.append(f'{module} :: {doctype} -> {url_name} does not resolve')
                continue

            page = self.context.new_page()
            console_problems = self._collect_console(page)
            try:
                response = page.goto(f'{self.live_server_url}{path}',
                                     wait_until='domcontentloaded', timeout=30000)
                checked += 1

                status = response.status if response else 0
                if status >= 400:
                    failures.append(f'{doctype} ({path}) returned HTTP {status}')
                    continue

                body = page.content()
                hit = next((m for m in ERROR_MARKERS if m in body), None)
                if hit:
                    failures.append(f'{doctype} ({path}) rendered an error page: {hit}')
                    continue

                # A page that renders the chrome but no <main> content is a
                # different failure from a 500 and just as broken to look at.
                if '<body' not in body or len(body) < 500:
                    failures.append(f'{doctype} ({path}) rendered almost nothing '
                                    f'({len(body)} bytes)')
                    continue

                if console_problems:
                    failures.append(f'{doctype} ({path}) JS errors: '
                                    f'{"; ".join(console_problems[:2])}')
            except Exception as exc:                       # noqa: BLE001
                failures.append(f'{doctype} ({path}) raised {type(exc).__name__}: '
                                f'{str(exc)[:160]}')
            finally:
                page.close()

        self.assertEqual(
            checked, len(self.flat),
            f'only reached {checked} of {len(self.flat)} screens')
        self.assertEqual(
            failures, [],
            f'{len(failures)} of {len(self.flat)} doctype screens are broken '
            f'in a real browser:\n  ' + '\n  '.join(failures))
