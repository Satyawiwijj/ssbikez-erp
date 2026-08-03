"""Find search boxes that render but do not filter.

Corrections report P1: "search option is still not working (this issue has been
present since the first review)". Global search works and a sample of list
pages filtered correctly, so the complaint has to be a specific page. This
checks every list page: does it show a search box, and does typing in it
actually change the result set?

A page whose box is ignored looks exactly like a broken search to a user, and
is invisible to a test suite that only checks status codes.
"""
from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver, reverse, NoReverseMatch

from accounts.models import User


def _walk(resolver=None, prefix=''):
    resolver = resolver or get_resolver()
    for entry in resolver.url_patterns:
        if isinstance(entry, URLResolver):
            ns = entry.namespace
            yield from _walk(entry, f'{prefix}{ns}:' if ns else prefix)
        elif isinstance(entry, URLPattern) and entry.name:
            yield f'{prefix}{entry.name}'


class SearchAudit(TestCase):
    def test_every_list_page_search(self):
        user = User.objects.create_superuser(
            username='sa', email='sa@example.com', password='Test-Pass-123!')
        self.client.force_login(user)

        ignored, working, no_box = [], 0, []
        for name in _walk():
            if not name.endswith('_list') or name.startswith('admin:'):
                continue
            try:
                url = reverse(name)
            except NoReverseMatch:
                continue
            plain = self.client.get(url)
            if plain.status_code != 200:
                continue
            has_box = b'name="q"' in plain.content
            filtered = self.client.get(url, {'q': 'zzq_no_such_value_zzq'})
            if filtered.status_code != 200:
                continue
            changed = len(filtered.content) != len(plain.content)
            if not has_box:
                no_box.append(name)
            elif not changed:
                ignored.append((name, url))
            else:
                working += 1

        print(f'\nSEARCH AUDIT: {working} filtering, {len(ignored)} IGNORE THE BOX, '
              f'{len(no_box)} have no box')
        for name, url in ignored:
            print(f'  IGNORED  {name:46s} {url}')
        for name in no_box:
            print(f'  NO BOX   {name}')

        self.assertEqual(ignored, [],
                         'these pages show a search box that does not filter')
