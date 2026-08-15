"""What does the system have that the documents never mention?

Extracts the text of both Word files and tests it against the real inventory --
every report, every dashboard, every major screen family. A document that omits
a whole capability is the kind of gap that produces another review round.
"""
import collections
import os
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ssbikez.settings')
import django                                            # noqa: E402
django.setup()
from django.urls import get_resolver                     # noqa: E402

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
SP = pathlib.Path(sys.argv[1])


def text_of(docx):
    z = zipfile.ZipFile(docx)
    root = ET.fromstring(z.read('word/document.xml'))
    return ' '.join(t.text or '' for t in root.iter(W + 't')).lower()


md = text_of(SP / 'SSBIKEZ_MD_Report.docx')
spec = text_of(SP / 'SSBIKEZ_Build_Specification.docx')
both = md + ' ' + spec

resolver = get_resolver()
names = collections.defaultdict(list)
for ns, (_p, sub) in resolver.namespace_dict.items():
    if ns == 'admin':
        continue
    for n in sub.reverse_dict.keys():
        if isinstance(n, str):
            names[ns].append(n)

# --- capability families the documents ought to acknowledge -----------------
FAMILIES = {
    'Reports': [n for ns in names for n in names[ns] if 'report' in n],
    'Dashboards': [n for ns in names for n in names[ns] if 'dashboard' in n],
    'Notifications / reminders': [n for ns in names for n in names[ns]
                                  if 'notification' in n or 'reminder' in n],
    'Bulk import': [n for ns in names for n in names[ns] if 'bulk' in n or 'import' in n],
    'PDF / printing': [n for ns in names for n in names[ns] if 'pdf' in n or 'print' in n],
    'Payment reconciliation': [n for ns in names for n in names[ns] if 'reconcil' in n],
    'Audit log': [n for ns in names for n in names[ns] if 'audit' in n],
    'Search': [n for ns in names for n in names[ns] if n == 'search' or n.endswith('_search')],
    'Follow-ups / call lists': [n for ns in names for n in names[ns]
                                if 'follow_up' in n or 'call' in n],
    'Targets': [n for ns in names for n in names[ns] if 'target' in n],
    'Test rides': [n for ns in names for n in names[ns] if 'test_ride' in n],
    'Stock transfer / count': [n for ns in names for n in names[ns]
                               if 'stock_transfer' in n or 'stock_count' in n],
    'Insurance expiry tracking': [n for ns in names for n in names[ns] if 'insurance_expiry' in n],
    'Module access / roles admin': [n for ns in names for n in names[ns]
                                    if 'module_access' in n or 'role' in n],
}

PHRASE = {
    'Reports': ['report'],
    'Dashboards': ['dashboard'],
    'Notifications / reminders': ['reminder', 'notification'],
    'Bulk import': ['bulk import', 'bulk'],
    'PDF / printing': ['pdf', 'print'],
    'Payment reconciliation': ['reconcil'],
    'Audit log': ['audit log'],
    'Search': ['search'],
    'Follow-ups / call lists': ['follow-up', 'call log', 'call list'],
    'Targets': ['sales target', 'target'],
    'Test rides': ['test ride'],
    'Stock transfer / count': ['stock transfer', 'stock count'],
    'Insurance expiry tracking': ['insurance expiry'],
    'Module access / roles admin': ['role', 'access'],
}

print(f'{"CAPABILITY":30s} {"screens":>8s}  MD   SPEC')
print('-' * 58)
missing = []
for fam, urls in FAMILIES.items():
    if not urls:
        continue
    probes = PHRASE[fam]
    in_md = any(p in md for p in probes)
    in_spec = any(p in spec for p in probes)
    print(f'{fam:30s} {len(urls):8d}  {"y" if in_md else "-"}    {"y" if in_spec else "-"}')
    if not in_md and not in_spec:
        missing.append((fam, len(urls), urls[:6]))

print('\n' + '=' * 58)
if missing:
    print('NOT MENTIONED IN EITHER DOCUMENT:')
    for fam, n, sample in missing:
        print(f'  {fam} ({n} screens): {", ".join(sample)}')
else:
    print('every capability family is acknowledged somewhere')

# --- the client's own module names ------------------------------------------
CLIENT_MODULES = [
    'Sales Transaction Processing', 'Fuel Expense Management',
    'Inventory Management', 'Spares Procurement', 'Sales & Returns',
    'Reporting', 'Service Lead Generation', 'Master Settings',
    'Floor Supervisor',
]
print('\nCLIENT MODULE NAMES, as named in their review:')
for m in CLIENT_MODULES:
    key = m.lower().replace(' &', '')
    print(f'  {"named  " if key in both or m.lower() in both else "MISSING"} {m}')
