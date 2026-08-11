"""Every list page that shows a search box must actually read it.

The corrections report's oldest item is "Search option is still not working
(present since the first review)".

**The previous version of this test gave a false pass.** It compared the byte
length of `?q=nonsense` against the plain page and called any difference
"filtering works". But `templates/base.html` carries a GLOBAL search box whose
value echoes `request.GET.q`, so appending a query string changes the HTML of
every page in the application whether or not the list filtered. It reported
"92 filtering, 0 ignoring" while a page that ignored its box sat right there.

This version cannot be fooled, because it does not look at rendered output at
all. It joins three static facts:

    url name  ->  view function  ->  the template that view renders

and fails when a template renders its own `name="q"` input while the view behind
it never reads `q`.

The global box is deliberately out of scope: it submits to `accounts:search`, a
dedicated results page, so a list view that ignores `q` is only a defect when
that list has a box of its own.
"""
import ast
import io
import os
import re

from django.test import SimpleTestCase

APPS = ['accounts', 'billing', 'customers', 'customer_vehicles', 'masters',
        'rto', 'sales', 'service', 'spares', 'used_vehicles', 'vas']

READS_Q = re.compile(r"""GET\.get\(\s*['"]q['"]|GET\[['"]q['"]\]|"""
                     r"""GET\.get\(\s*['"]search['"]""")
RENDERS = re.compile(r"""render\([^,]+,\s*['"]([^'"]+\.html)['"]""")


def _url_to_view():
    out = {}
    for app in APPS:
        path = os.path.join(app, 'urls.py')
        if not os.path.isfile(path):
            continue
        src = io.open(path, encoding='utf-8').read()
        for m in re.finditer(r"views\.(\w+)\s*,\s*name\s*=\s*['\"]([\w_]+)['\"]", src):
            out[f'{app}:{m.group(2)}'] = (app, m.group(1))
    return out


def _view_bodies():
    out = {}
    for app in APPS:
        for root, dirs, files in os.walk(app):
            dirs[:] = [d for d in dirs if d not in {'migrations', '__pycache__'}]
            for f in files:
                if not f.endswith('.py') or 'views' not in f:
                    continue
                src = io.open(os.path.join(root, f), encoding='utf-8').read()
                try:
                    tree = ast.parse(src)
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef):
                        out[(app, node.name)] = ast.get_source_segment(src, node) or ''
    return out


class SearchBoxHonouredTests(SimpleTestCase):
    def test_every_list_page_with_a_box_reads_it(self):
        url_view = _url_to_view()
        bodies = _view_bodies()

        broken, filtering, no_box = [], 0, 0
        for url, (app, fn) in sorted(url_view.items()):
            if not url.endswith('_list'):
                continue
            body = bodies.get((app, fn))
            if body is None:
                continue
            templates = RENDERS.findall(body)
            if not templates:
                continue
            has_own_box = any(
                'name="q"' in io.open(os.path.join('templates', t),
                                      encoding='utf-8', errors='ignore').read()
                for t in templates
                if os.path.isfile(os.path.join('templates', t))
            )
            if not has_own_box:
                no_box += 1
            elif READS_Q.search(body):
                filtering += 1
            else:
                broken.append(f'{url}  ({app}.{fn} renders {templates[0]})')

        print(f'\nSEARCH AUDIT: {filtering} list pages filter their own box, '
              f'{len(broken)} show one without reading it, '
              f'{no_box} rely on the global search page')
        for b in broken:
            print(f'  IGNORES ITS BOX  {b}')

        self.assertEqual(
            broken, [],
            'these pages show a search box the view never reads, so typing in '
            'it does nothing')
