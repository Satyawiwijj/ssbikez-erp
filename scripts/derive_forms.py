"""Map every form in the application to the database tables it writes.

Read from Django's own metadata rather than by parsing source: each ModelForm
knows its model, and each model knows its db_table. Formsets are included --
they are the child tables an operator fills in on the same screen, and leaving
them out would understate what a form touches.
"""
import importlib
import inspect
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ssbikez.settings')
import django                                            # noqa: E402
django.setup()

from django import forms                                 # noqa: E402
from django.forms.models import BaseModelFormSet         # noqa: E402

MODULE_LABEL = {
    'sales': 'Sales', 'billing': 'Finance & Billing', 'rto': 'RTO & Registration',
    'service': 'Service Workshop', 'spares': 'Spares & Inventory',
    'used_vehicles': 'Used Vehicles', 'vas': 'Value-Added Services',
    'masters': 'Master Records', 'accounts': 'Company, Users & Fuel',
    'customers': 'Customers & Vehicle Stock',
    'customer_vehicles': 'Customers & Vehicle Stock',
}
APPS = list(MODULE_LABEL)


def friendly(name):
    """SalesInvoiceReturnForm -> Sales Invoice Return."""
    n = re.sub(r'(FormSet|Form)$', '', name)
    n = re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', ' ', n)
    return n.strip() or name


rows = []
for app in APPS:
    for modname in (f'{app}.forms',):
        try:
            mod = importlib.import_module(modname)
        except ModuleNotFoundError:
            continue
        for name, obj in vars(mod).items():
            if not inspect.isclass(obj):
                continue
            model = None
            kind = None
            # inlineformset_factory builds its class dynamically, so __module__
            # points at Django rather than at this app. Filtering on it dropped
            # every child-table formset -- which is exactly the part of a screen
            # that writes the line items.
            if issubclass(obj, BaseModelFormSet) and getattr(obj, 'model', None):
                model, kind = obj.model, 'Line items'
            elif (obj.__module__ == modname and issubclass(obj, forms.ModelForm)
                    and getattr(obj, '_meta', None) and obj._meta.model):
                model, kind = obj._meta.model, 'Form'
            if model is None:
                continue
            m = model._meta
            rows.append({
                'module': MODULE_LABEL[app],
                'app': app,
                'form': friendly(name),
                'form_class': name,
                'kind': kind,
                'record': m.verbose_name.title(),
                'table': m.db_table,
            })

# A screen is a form plus the line-item tables under it, so group them together
# and show the parent's tables first.
rows.sort(key=lambda r: (r['module'], r['form'], r['kind'] != 'Form'))

by_module = {}
for r in rows:
    by_module.setdefault(r['module'], []).append(r)

out = pathlib.Path(sys.argv[1]) / 'spec'
out.mkdir(parents=True, exist_ok=True)
json.dump(rows, open(out / 'forms_tables.json', 'w'), indent=1)

print(f'FORMS MAPPED: {len(rows)}   across {len(by_module)} modules')
print(f'{"MODULE":28s} {"forms":>7s} {"line-item sets":>15s} {"tables":>8s}')
print('-' * 62)
for mod, items in sorted(by_module.items(), key=lambda kv: -len(kv[1])):
    f = sum(1 for i in items if i['kind'] == 'Form')
    s = len(items) - f
    print(f'{mod:28s} {f:7d} {s:15d} {len({i["table"] for i in items}):8d}')
print('-' * 62)
print(f'{"TOTAL":28s} {sum(1 for r in rows if r["kind"] == "Form"):7d} '
      f'{sum(1 for r in rows if r["kind"] != "Form"):15d} '
      f'{len({r["table"] for r in rows}):8d}')
