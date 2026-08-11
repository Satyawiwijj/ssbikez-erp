"""Every page, checked for template variables the view never passed.

`accounts.dashboard` computed `setup_steps` and `setup_incomplete` and passed
neither into the context. The dashboard template guards its whole "Your
Shortcuts" card with {% if setup_steps %}, and Django resolves an unknown
variable to '' rather than raising -- so a finished feature silently never
rendered and nothing complained. That is the failure mode this catches.

Method: re-render every GET-able page with `string_if_invalid` set to a marker,
then scan the HTML for markers. A variable that reaches the template and cannot
be resolved leaves a trace.

Known blind spot: Django does NOT apply `string_if_invalid` inside {% if %} --
it treats an unresolved name there as falsy. So this catches variables that are
PRINTED ({{ x }}) but not ones used only in a condition. `setup_steps` itself
was used both ways, which is why it would have been caught. Anything found here
is real; a clean run is not proof of absence.
"""
import re

from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from accounts.test_page_smoke import _walk

MARKER_PREFIX = 'XUNDEFX'

# Two things resolve to nothing legitimately and would otherwise drown the
# signal. Both are narrow on purpose -- anything else gets reported.
BENIGN = (
    # base.html's global search box prints the current query. On a page visited
    # without ?q= there is nothing to print, which is correct, not a bug.
    'request.GET.q',
    # A *_create page renders the same template as *_update, where the object
    # does not exist yet, so `<object>.<field>` cannot resolve. The form is what
    # matters on those pages.
)


def _is_benign(var, url_name):
    if var in BENIGN:
        return True
    if url_name.endswith('_create') and '.' in var and not var.startswith('form.'):
        return True
    return False


def _templates_with_marker():
    from django.conf import settings
    templates = [dict(t) for t in settings.TEMPLATES]
    templates[0] = dict(templates[0])
    templates[0]['OPTIONS'] = dict(templates[0].get('OPTIONS', {}))
    templates[0]['OPTIONS']['string_if_invalid'] = MARKER_PREFIX + '%s' + MARKER_PREFIX
    return templates


class UndefinedTemplateVariableTests(TestCase):
    def test_no_page_prints_an_undefined_variable(self):
        user = User.objects.create_superuser(
            username='tplvars', email='tplvars@example.com', password='Test-Pass-123!')
        self.client.force_login(user)

        findings = {}
        checked = 0
        with override_settings(TEMPLATES=_templates_with_marker()):
            for name, _pattern in _walk():
                try:
                    url = reverse(name)
                except NoReverseMatch:
                    try:
                        url = reverse(name, args=[1])
                    except NoReverseMatch:
                        continue
                if 'logout' in name or 'delete' in name:
                    continue
                try:
                    response = self.client.get(url)
                except Exception:
                    continue
                if response.status_code != 200 or not response.content:
                    continue
                checked += 1
                body = response.content.decode('utf-8', 'ignore')
                for var in set(re.findall(
                        MARKER_PREFIX + r'(.*?)' + MARKER_PREFIX, body)):
                    if _is_benign(var, name):
                        continue
                    findings.setdefault(var or '(unnamed)', set()).add(name)

        print(f'\nTEMPLATE VARS: {checked} pages checked, '
              f'{len(findings)} undefined variable(s) printed')
        for var, pages in sorted(findings.items(), key=lambda kv: -len(kv[1])):
            shown = ', '.join(sorted(pages)[:4])
            more = f' (+{len(pages) - 4} more)' if len(pages) > 4 else ''
            print(f'  {var[:44]:46s} {len(pages):3d} page(s): {shown}{more}')

        self.assertEqual(
            findings, {},
            'template variables printed but never passed by the view -- '
            'this is how the dashboard shortcuts card stayed invisible')
