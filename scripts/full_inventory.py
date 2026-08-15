"""Complete inventory of what the application actually exposes.

The client's review names 94 documents. The system is larger than that -- masters,
reports, dashboards, sub-screens. An MD-facing document should describe the whole
thing, so this counts everything rather than only what was on the review sheet.
"""
import collections
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ssbikez.settings')
import django                                            # noqa: E402
django.setup()

from django.urls import get_resolver                     # noqa: E402

OUT = pathlib.Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

resolver = get_resolver()
by_ns = collections.defaultdict(list)
for ns, (_prefix, sub) in resolver.namespace_dict.items():
    for name in sub.reverse_dict.keys():
        if isinstance(name, str):
            by_ns[ns].append(name)

# Screens an operator opens, as opposed to AJAX endpoints and POST actions.
ACTION = re.compile(r'_(submit|cancel|amend|delete|approve|reject|restore|generate)$')
AJAX = re.compile(r'^(ajax_|api_)|_api$|_count$')

summary = {}
for ns, names in sorted(by_ns.items()):
    screens = [n for n in names if not ACTION.search(n) and not AJAX.search(n)]
    actions = [n for n in names if ACTION.search(n)]
    ajax = [n for n in names if AJAX.search(n)]
    summary[ns] = {'total': len(names), 'screens': len(screens),
                   'actions': len(actions), 'ajax': len(ajax),
                   'reports': len([n for n in names if 'report' in n]),
                   'dashboards': len([n for n in names if 'dashboard' in n])}

models = {}
for app in summary:
    p = pathlib.Path(app, 'models.py')
    if not p.exists():
        continue
    src = p.read_text(encoding='utf-8')
    models[app] = len(re.findall(r'^class \w+\(', src, re.M))

templates = collections.Counter(
    p.parent.name for p in pathlib.Path('templates').rglob('*.html'))

tests = 0
for p in list(pathlib.Path('.').glob('*/test*.py')) + list(pathlib.Path('.').glob('*/tests/*.py')):
    tests += len(re.findall(r'^\s+def test_', p.read_text(encoding='utf-8', errors='replace'), re.M))

json.dump({'urls': summary, 'models': models,
           'templates': dict(templates), 'tests': tests},
          open(OUT / 'inventory.json', 'w'), indent=1)

tot = sum(v['total'] for v in summary.values())
scr = sum(v['screens'] for v in summary.values())
print(f'{"AREA":20s} {"screens":>8s} {"actions":>8s} {"reports":>8s} {"models":>7s} {"templates":>10s}')
print('-' * 68)
for ns in sorted(summary):
    v = summary[ns]
    print(f'{ns:20s} {v["screens"]:8d} {v["actions"]:8d} {v["reports"]:8d} '
          f'{models.get(ns, 0):7d} {templates.get(ns, 0):10d}')
print('-' * 68)
print(f'{"TOTAL":20s} {scr:8d} {sum(v["actions"] for v in summary.values()):8d} '
      f'{sum(v["reports"] for v in summary.values()):8d} '
      f'{sum(models.values()):7d} {sum(templates.values()):10d}')
print(f'\nnamed URL routes: {tot}   test methods: {tests}')
