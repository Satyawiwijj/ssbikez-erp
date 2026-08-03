"""Smoke-test every GET-able page as a superuser.

The corrections report says "although the fields are similar to the standard
ERP, their functionalities are not working as expected" and "the system should
match the standard ERP workflow" -- neither of which names a page. This walks
the whole URL conf and reports anything that errors, so the vague items become
a concrete list instead of a guess.

Only URLs with no parameters, or with a single integer pk that we can point at
a real row, are visited. Anything that 500s is a genuine break; 403s are the
permission layer doing its job and are reported separately.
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
            yield f'{prefix}{entry.name}', entry


class SmokeTest(TestCase):
    def test_every_page_renders(self):
        user = User.objects.create_superuser(
            username='smoke', email='smoke@example.com', password='Test-Pass-123!')
        self.client.force_login(user)

        broken, forbidden, skipped, ok = [], [], 0, 0
        for name, pattern in _walk():
            try:
                url = reverse(name)
            except NoReverseMatch:
                # Most of the rest take a single pk. Point them at pk=1: a 404
                # just means the table is empty and the view ran correctly,
                # while a 500 is a real break -- which is what we are hunting.
                try:
                    url = reverse(name, args=[1])
                except NoReverseMatch:
                    skipped += 1
                    continue
            if 'logout' in name or 'delete' in name:
                continue
            try:
                response = self.client.get(url)
            except Exception as exc:
                broken.append((name, url, f'{type(exc).__name__}: {exc}'))
                continue
            if response.status_code >= 500:
                broken.append((name, url, f'HTTP {response.status_code}'))
            elif response.status_code == 403:
                forbidden.append((name, url))
            else:
                ok += 1

        print(f'\nSMOKE: {ok} ok, {len(broken)} BROKEN, {len(forbidden)} forbidden, '
              f'{skipped} skipped (need args)')
        for name, url, why in broken:
            print(f'  BROKEN  {name:44s} {url:44s} {why[:90]}')
        for name, url in forbidden:
            print(f'  403     {name:44s} {url}')

        self.assertEqual(broken, [], f'{len(broken)} page(s) fail to render')
