"""Derive the specification's raw material from the built system.

A spec written from memory is a second thing to keep in sync. Everything here is
read out of the code that runs, so what the client approves is what exists.
"""
import ast
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ssbikez.settings')
import django                                            # noqa: E402
django.setup()

from django.urls import NoReverseMatch, reverse          # noqa: E402

from ssbikez.doctype_index import DOCTYPE_MAP            # noqa: E402

APPS = ['accounts', 'billing', 'customers', 'customer_vehicles', 'masters',
        'rto', 'sales', 'service', 'spares', 'used_vehicles', 'vas']
OUT = pathlib.Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 1. Which models carry the Draft -> Submit -> Cancel lifecycle, and which
#    of those support Amend.
# ---------------------------------------------------------------------------
lifecycle = {}
for app in APPS:
    src = pathlib.Path(app, 'models.py').read_text(encoding='utf-8')
    tree = ast.parse(src)
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        bases = ' '.join(ast.unparse(b) for b in node.bases)
        if 'DocStatusMixin' not in bases:
            continue
        methods = {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
        lifecycle[f'{app}.{node.name}'] = {
            'submit_override': 'submit' in methods,
            'cancel_override': 'cancel' in methods,
            'has_clean': 'clean' in methods,
            'collects_payment': 'PaymentCollectionMixin' in bases,
            'pays_out': 'SupplierPaymentMixin' in bases,
        }

# ---------------------------------------------------------------------------
# 2. The rules that actually stop an operator: every message raised from a
#    model's clean() or submit(). These are what the spec must enumerate --
#    a rule nobody wrote down is a rule the client discovers as a "bug".
# ---------------------------------------------------------------------------
RAISE = re.compile(
    r"raise (?:ValidationError|ValueError)\(\s*(?:\{[^}]*?['\"]([^'\"]{15,})|"
    r"f?['\"]([^'\"]{15,}))", re.S)
rules = []
for app in APPS:
    path = pathlib.Path(app, 'models.py')
    src = path.read_text(encoding='utf-8')
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for fn in node.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            if fn.name not in ('clean', 'submit', 'cancel', 'save'):
                continue
            body = ast.get_source_segment(src, fn) or ''
            for m in RAISE.finditer(body):
                msg = (m.group(1) or m.group(2) or '').strip()
                if msg:
                    rules.append({'app': app, 'model': node.name,
                                  'when': fn.name, 'message': msg})

# ---------------------------------------------------------------------------
# 3. What posts to the general ledger, and against which accounts.
# ---------------------------------------------------------------------------
GL = re.compile(
    r"post_gl_entry\(\s*[^,]+,\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]"
    r"\s*,\s*['\"]([^'\"]+)['\"]", re.S)
postings = []
for app in APPS:
    src = pathlib.Path(app, 'models.py').read_text(encoding='utf-8')
    for m in GL.finditer(src):
        postings.append({'app': app, 'document': m.group(1),
                         'debit': m.group(2), 'credit': m.group(3)})
revenue = []
for app in APPS:
    src = pathlib.Path(app, 'models.py').read_text(encoding='utf-8')
    for m in re.finditer(r"post_source_revenue\(\s*self,\s*['\"]([^'\"]+)['\"]", src):
        revenue.append({'app': app, 'series': m.group(1)})

# ---------------------------------------------------------------------------
# 4. Doctype -> screen, straight from the live index.
# ---------------------------------------------------------------------------
doctypes = []
for module, rows in DOCTYPE_MAP:
    for name, url, note in rows:
        try:
            path = reverse(url)
        except NoReverseMatch:
            path = ''
        doctypes.append({'module': module, 'doctype': name,
                         'path': path, 'note': note})

json.dump({'lifecycle': lifecycle, 'rules': rules, 'postings': postings,
           'revenue': revenue, 'doctypes': doctypes},
          open(OUT / 'spec_source.json', 'w'), indent=1)

print(f'documents with a submit lifecycle : {len(lifecycle)}')
print(f'  with a custom submit()          : {sum(1 for v in lifecycle.values() if v["submit_override"])}')
print(f'  that collect payment            : {sum(1 for v in lifecycle.values() if v["collects_payment"])}')
print(f'  that pay money out              : {sum(1 for v in lifecycle.values() if v["pays_out"])}')
print(f'blocking rules with a message     : {len(rules)}')
print(f'general-ledger postings           : {len(postings)}')
print(f'revenue-recognising documents     : {len(revenue)}')
print(f'doctypes mapped to a screen       : {sum(1 for d in doctypes if d["path"])}/{len(doctypes)}')
