"""Every write path, posted to, asserting it does not crash.

The page smoke test proves 1,083 pages LOAD. Almost nothing proved they SAVE,
and saving is where every defect the client reported actually lived:

  * `jc_label` raised NameError on the POST branch of Issue Spare -- after the
    stock had already moved, so a retry deducted twice. No test posted there.
  * Issuing the same spare a second time raised IntegrityError and 500'd.
  * The Supplier form saved fine but never rendered half its fields.

A measured 256 of 362 write paths had no test posting to them at all. Writing a
hand-crafted test for each is the wrong shape for the first pass: what those
defects have in common is not wrong business logic, it is *crashing*. So this
posts an empty body to every write path and requires the response not to be a
500.

An empty POST is a legitimate request. A form view must answer it by
re-rendering with validation errors (200), redirecting (302), or refusing on
permissions (403). Anything that raises is a bug in the view, not a
consequence of the empty payload -- an unbound name, an unhandled integrity
error, a missing context key, an attribute on None.

This deliberately does NOT assert correct business behaviour. It is a crash
net. Flow-level tests with valid data are still worth writing, and exist
separately for the high-value paths.
"""
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from accounts.test_page_smoke import _walk

# Names whose whole purpose is to remove something or end the session. Posting
# to them proves nothing useful and destroys the fixtures the rest of the walk
# depends on.
SKIP_FRAGMENTS = ('delete', 'logout', 'remove', 'destroy', 'purge')


class PostSmokeTest(TestCase):
    def test_no_write_path_crashes_on_an_empty_post(self):
        user = User.objects.create_superuser(
            username='postsmoke', email='postsmoke@example.com',
            password='Test-Pass-123!')
        self.client.force_login(user)

        crashed, ok, skipped = [], 0, 0
        for name, _pattern in _walk():
            if any(frag in name for frag in SKIP_FRAGMENTS):
                skipped += 1
                continue
            try:
                url = reverse(name)
            except NoReverseMatch:
                try:
                    url = reverse(name, args=[1])
                except NoReverseMatch:
                    skipped += 1
                    continue
            try:
                response = self.client.post(url, {})
            except Exception as exc:
                crashed.append((name, url, f'{type(exc).__name__}: {exc}'))
                continue
            if response.status_code >= 500:
                crashed.append((name, url, f'HTTP {response.status_code}'))
            else:
                ok += 1

        print(f'\nPOST SMOKE: {ok} write paths answered, {len(crashed)} CRASHED, '
              f'{skipped} skipped')
        for name, url, why in crashed:
            print(f'  CRASH  {name:46s} {url:40s} {why[:110]}')

        self.assertEqual(
            crashed, [],
            f'{len(crashed)} write path(s) raise on an empty POST')
