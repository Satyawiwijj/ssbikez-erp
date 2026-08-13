"""The doctype index must not be able to lie.

Its whole reason for existing is that the client's evaluators could not find
screens that were there. A stale index -- one claiming a screen that no longer
resolves, or silently dropping a doctype the reference has -- would recreate the
same problem while looking like the fix for it.

So: the page derives availability at render time rather than storing it, and
these tests pin the two ways the map itself could drift.
"""
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from ssbikez.doctype_index import DOCTYPE_MAP, resolved_map


class DoctypeIndexTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='dtidx', email='dt@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_the_page_renders(self):
        r = self.client.get(reverse('doctype_index'))
        self.assertEqual(r.status_code, 200)

    def test_it_covers_every_doctype_the_client_review_names(self):
        """94 rows across the review's nine modules. A doctype dropped from this
        map disappears from the index without anything failing, which is exactly
        the kind of silent gap this page exists to close."""
        total = sum(len(rows) for _, rows in DOCTYPE_MAP)
        self.assertEqual(total, 94, f'doctype map has {total} rows, expected 94')
        self.assertEqual(len(DOCTYPE_MAP), 9)

    def test_every_mapped_url_actually_resolves(self):
        """A row pointing at a renamed URL would render as "Not available" and
        under-report working software -- the original complaint, inverted."""
        broken = []
        for module_name, rows in DOCTYPE_MAP:
            for doctype, url_name, _note in rows:
                if not url_name:
                    continue
                try:
                    reverse(url_name)
                except NoReverseMatch:
                    broken.append(f'{module_name} :: {doctype} -> {url_name}')
        self.assertEqual(broken, [], 'doctype index points at URLs that do not resolve:\n'
                                     + '\n'.join(broken))

    def test_availability_is_derived_not_asserted(self):
        """resolved_map() must compute `available` from real reversals. If it
        ever returns a stored number, a screen could be deleted and the index
        would go on reporting it."""
        modules = resolved_map()
        for module in modules:
            counted = sum(1 for row in module['rows'] if row['href'])
            self.assertEqual(module['available'], counted, module['name'])

    def test_no_duplicate_doctype_within_a_module(self):
        for module_name, rows in DOCTYPE_MAP:
            names = [d for d, _u, _n in rows]
            self.assertEqual(len(names), len(set(names)), module_name)
