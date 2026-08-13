"""Every field a form declares must actually reach the page.

A field can be defined on a ModelForm, validated by it, and saved by it, and
still never appear on screen -- because the template writes its inputs out by
hand and nobody added the new one. The form works, the tests pass, and the
operator simply cannot enter that value. This project has hit it before:
`masters/views.py` still carries SUPPLIER_FIELDS_RENDERED_EXPLICITLY and a
catch-all loop, added after `supplier_group` went missing exactly this way.

Neither the Django view tests nor the Playwright screen pass catch it. The view
tests assert a 200; the browser pass asserts the page renders and its JavaScript
runs. Only a comparison of `response.context['form'].fields` against the HTML
that came back can tell you a declared field never made it out.

This walks every argument-free page in the application, and for any that renders
a form or formset, asserts each declared field appears in the response by name.
"""
import re

from django.forms.models import InlineForeignKeyField
from django.test import TestCase
from django.urls import NoReverseMatch, get_resolver, reverse

from accounts.models import User

# Formset bookkeeping, not operator input. `DELETE` renders only for rows that
# already exist (`{% if f.instance.pk %}`), so a create form legitimately has
# none; `id` is the hidden primary key.
SET_BY_THE_FORMSET = {'DELETE', 'id'}

# Pages that legitimately render a form with fields the template deliberately
# withholds. Each needs a reason, not just an entry.
EXPECTED_PARTIAL = {
    # The global search box posts a single `q`; the page's other context is not
    # a form the operator fills in.
    'accounts:search',
}


def field_is_present(html, name, prefixes=('',)):
    """A field counts as rendered if an input/select/textarea carries its name.

    Formset rows namespace their inputs (`items-0-quantity`), so the prefixed
    forms are accepted too.
    """
    for prefix in prefixes:
        candidate = f'{prefix}{name}' if prefix else name
        if re.search(rf'name=["\']{re.escape(candidate)}["\']', html):
            return True
        # Formset rows: any index.
        if re.search(rf'name=["\'][\w-]*-\d+-{re.escape(name)}["\']', html):
            return True
    return False


class FormFieldCompletenessTests(TestCase):
    """Sweeps the whole application, not a hand-listed subset -- a page left off
    a list is exactly the page whose missing field nobody notices."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser(
            username='fieldsweep', email='fs@example.com', password='Test-Pass-123!')

    def setUp(self):
        self.client.force_login(self.user)

    def _argument_free_urls(self):
        resolver = get_resolver()
        found = []
        for namespace, (_prefix, sub) in resolver.namespace_dict.items():
            for name in sub.reverse_dict.keys():
                if not isinstance(name, str):
                    continue
                full = f'{namespace}:{name}'
                try:
                    path = reverse(full)
                except NoReverseMatch:
                    continue           # needs arguments; covered by its parent screen
                found.append((full, path))
        return sorted(set(found))

    def test_every_declared_form_field_is_rendered(self):
        missing = []
        forms_checked = 0
        pages_visited = 0

        for url_name, path in self._argument_free_urls():
            # Django's own admin is not our template work, and its changelist
            # management forms are bookkeeping rather than operator input.
            if url_name.startswith('admin:') or url_name in EXPECTED_PARTIAL:
                continue
            # Re-authenticate every time. The sweep visits accounts:logout like
            # any other page, and without this every page after it redirects to
            # the login screen -- which silently reduced this sweep from 294
            # pages to 23 and made it look like it had passed.
            self.client.force_login(self.user)
            try:
                response = self.client.get(path)
            except Exception:                              # noqa: BLE001
                # Broken pages are the screen pass's job to report, not this one's.
                continue
            if response.status_code != 200 or not response.context:
                continue
            pages_visited += 1

            html = response.content.decode('utf-8', errors='replace')

            for key in ('form', 'formset', 'details', 'items'):
                try:
                    obj = response.context[key]
                except KeyError:
                    continue
                if obj is None:
                    continue

                # A formset exposes .forms; a plain form exposes .fields.
                subforms = getattr(obj, 'forms', None)
                candidates = subforms if subforms else ([obj] if hasattr(obj, 'fields') else [])
                for form in candidates:
                    fields = getattr(form, 'fields', None)
                    if not fields:
                        continue
                    forms_checked += 1
                    for field_name, field in fields.items():
                        if field_name in SET_BY_THE_FORMSET:
                            continue
                        # The parent link on an inline row is assigned from
                        # formset.instance on save; it is never something an
                        # operator types, so its absence from the page is
                        # correct rather than a gap.
                        if isinstance(field, InlineForeignKeyField):
                            continue
                        if not field_is_present(html, field_name):
                            missing.append(
                                f'{url_name} ({path}) :: "{field_name}" is declared on '
                                f'{form.__class__.__name__} but never rendered')
                    break      # one representative row is enough for a formset

        # Printed, not just asserted. This sweep silently fell from 294 pages to
        # 23 once (accounts:logout logged the client out mid-walk) and still
        # reported a pass on the pages it did reach. The numbers belong on
        # screen where a drop is visible.
        print(f'\nFIELD SWEEP: {forms_checked} forms across {pages_visited} pages; '
              f'{len(missing)} declared fields never rendered')
        self.assertGreater(forms_checked, 100,
                           f'only found {forms_checked} forms across {pages_visited} pages '
                           f'-- the sweep is not reaching the application')
        self.assertEqual(
            missing, [],
            f'{len(missing)} declared form field(s) never reach the page:\n  '
            + '\n  '.join(missing))
