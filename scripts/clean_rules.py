"""Turn the raw AST extraction into a rule catalogue fit for a signed document.

The first attempt regex-matched model methods and produced 78 entries, 15 of
which were field names or text truncated at an apostrophe, while missing 61 real
rules including every form-level one. This works from the AST extraction and
does three things to it: renders f-string placeholders readably, drops anything
that is not a sentence an operator would read, and groups by business area.
"""
import collections
import json
import pathlib
import re
import sys

SP = pathlib.Path(sys.argv[1])
raw = json.load(open(SP / 'spec' / 'rules_full.json'))

AREA = {
    'sales': 'New vehicle sales', 'billing': 'Invoicing, payments and finance',
    'rto': 'RTO and registration', 'service': 'Service workshop',
    'spares': 'Spares and inventory', 'used_vehicles': 'Used vehicles',
    'vas': 'Value-added services (RSA, AMC, Protection Plus)',
    'accounts': 'Company settings and fuel', 'masters': 'Master records',
    'customers': 'Customers and vehicle stock',
    'customer_vehicles': 'Customers and vehicle stock',
}

# Field names that appear as a dict key, not as a message.
FIELD_ONLY = re.compile(r'^[a-z_]+$')


def readable(msg):
    """Render {self.warehouse} as [warehouse] -- honest about the fact that the
    real message names the specific record, without printing Python."""
    def token(m):
        expr = m.group(1)
        leaf = re.split(r'[.\[\](]', expr)[-1] or expr
        leaf = re.sub(r'[^A-Za-z0-9_ ]', '', leaf).strip('_')
        leaf = re.sub(r'_+', ' ', leaf).strip()
        if not leaf or leaf in ('self', 'value'):
            leaf = re.split(r'[.\[\](]', expr)[0]
            leaf = re.sub(r'_+', ' ', leaf)
        return '[' + (leaf or 'value') + ']'
    # `{'has' if n == 1 else 'have'}` prints correct grammar at runtime; the
    # renderer would otherwise show the whole expression.
    msg = re.sub(r"\{\s*'([^']+)'\s+if\s+[^}]*?else\s+'([^']+)'\s*\}",
                 lambda m: m.group(2), msg)
    out = re.sub(r'\{([^{}]*)\}', token, msg)
    out = re.sub(r'\s+', ' ', out).strip()
    # tidy the ones written for a developer
    out = out.replace('--', '—')
    return out


rules, dropped = [], []
seen = set()
for r in raw:
    msg = r['msg']
    if FIELD_ONLY.match(msg) or len(msg) < 20:
        dropped.append((msg, 'not a sentence'))
        continue
    if msg.count('\n') and len(msg.split('\n')[0]) < 10:
        dropped.append((msg, 'fragment'))
        continue
    text = readable(msg)
    if not re.search(r'[A-Za-z]{3}\s+[A-Za-z]{2}', text):
        dropped.append((msg, 'no readable sentence'))
        continue
    key = (r['cls'], text.lower())
    if key in seen:
        continue
    seen.add(key)
    layer = ('when saving' if r['file'].endswith('forms.py')
             else {'clean': 'on save', 'save': 'on save', 'submit': 'on submit',
                   'cancel': 'on cancel'}.get(r['fn'], 'on ' + r['fn'].replace('_', ' ')))
    # A few rules live in module-level functions rather than on a document.
    # Naming the function in a signed document would be meaningless, so each is
    # labelled with the document an operator actually has in front of them.
    FUNC_LABEL = {
        'validate_phone_number': ('Any phone number field', 'on save'),
        'check_stage_order': ('Job Card', 'on submit'),
        'on_used_vehicle_purchased': ('Used Vehicle Purchase Invoice', 'on submit'),
        'on_used_vehicle_received': ('Used Vehicle Purchase Receipt', 'on submit'),
    }
    doc = r['cls'] or r['fn']
    if not r['cls'] and r['fn'] in FUNC_LABEL:
        doc, layer = FUNC_LABEL[r['fn']]
    elif r['fn'] in FUNC_LABEL and not r['cls']:
        doc, layer = FUNC_LABEL[r['fn']]
    else:
        doc = re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ', doc).strip()
    if r['fn'] in FUNC_LABEL:
        doc, layer = FUNC_LABEL[r['fn']]
    rules.append({
        'area': AREA.get(r['app'], r['app']),
        'document': doc,
        'when': layer,
        'message': text,
    })

rules.sort(key=lambda x: (x['area'], x['document'], x['message']))
json.dump(rules, open(SP / 'spec' / 'rules_clean.json', 'w'), indent=1)

by_area = collections.Counter(r['area'] for r in rules)
print(f'RULES FOR THE SPECIFICATION: {len(rules)}   (raw extraction {len(raw)}, dropped {len(dropped)})')
for k, v in sorted(by_area.items(), key=lambda kv: -kv[1]):
    print(f'   {k:48s} {v}')

print('\nDROPPED (not operator-facing sentences):')
for m, why in dropped[:12]:
    print(f'   [{why}] {m[:60]!r}')

print('\nSAMPLE OF THE CLEANED CATALOGUE:')
for r in rules[:10]:
    print(f'   {r["document"]:26s} {r["when"]:12s} {r["message"][:80]}')

bad = [r for r in rules if r['message'].endswith(('can', 'doesn', 'isn', 'the', 'a', 'of'))
       or r['message'][:1].islower()]
print(f'\nstill reading badly: {len(bad)}')
for r in bad:
    print(f'   {r["message"][:100]}')
