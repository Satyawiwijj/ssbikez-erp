"""Find halves of a flow that were never joined.

Both parity matrices verify that things EXIST -- a field is present, a rule is
enforced. Neither has a column for whether two things that should connect
actually do. Every one of this audit's most serious findings sat in that blind
spot:

  * `Invoice.balance_payment` was read by a submit gate and computed nowhere,
    so the gate passed by default.
  * `JobCardUpdateApproval` recorded an approved phone change and nothing
    applied it.
  * `masters.BunkName` and `masters.Supplier` both model a fuel bunk, with no
    key in common, so a fuel payment cannot be reconciled to a fuel slip.
  * `OutworkSpareItem` and the vehicle-fitting lines move physical parts and
    touch no stock ledger.

Each was found by hand, late, after the audit had marked the area green. This
script looks for the rest of that class mechanically.

FOUR CHECKS
-----------
1. SELF-CERTIFIED    a field that a gate's decision depends on AND that the
   GATES             user can type on a form, with nothing in the application
                     computing it. This is the balance_payment shape exactly:
                     the gate looked enforced, a test proved it fired, and the
                     value it judged was whatever someone entered -- defaulting
                     to the value that passes. A gate is only as good as the
                     provenance of what it reads.
2. DEAD WRITES       a field assigned in code and never read anywhere. Data
                     captured for nothing -- the weaker twin of check 1.
3. MODEL ISLANDS     a model referenced only by its own module's
                     models/forms/admin plus migrations and tests. Nothing in
                     the application does anything with it. The
                     JobCardUpdateApproval shape.
4. STOCK-BLIND       a model with a quantity-ish field and an item FK that
                     never appears near a StockLedger write. The outwork-spares
                     and vehicle-fittings shape.

WHAT THIS IS NOT
----------------
Not a proof. It is a candidate generator with a deliberately high false-positive
rate -- a field read only through `getattr`, a template, or a queryset
annotation will look unwritten. Every hit needs reading before it is believed.
That is the same discipline the rest of this audit runs on, and the reason the
output is a report rather than a verdict.
"""
import ast
import io
import os
import re
import sys
from collections import defaultdict

APP_SKIP = {'venv', 'files_extracted', '.git', 'node_modules', '__pycache__',
            'staticfiles', 'media', 'docs', 'scripts', 'e2e'}
# Where a name appearing does NOT count as the application using it.
NON_APP = re.compile(r'(migrations|tests?|test_[^/\\]*|forms|admin|apps|__init__)\.py$')


def python_files(root='.'):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in APP_SKIP and not d.startswith('.')]
        for fn in filenames:
            if fn.endswith('.py'):
                yield os.path.join(dirpath, fn)


def model_fields():
    """{ModelName: {field: (path, lineno)}} for every concrete model field."""
    out = {}
    where = {}
    for path in python_files():
        if not path.endswith('models.py'):
            continue
        try:
            tree = ast.parse(io.open(path, encoding='utf-8').read())
        except SyntaxError:
            continue
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            fields = {}
            for stmt in node.body:
                if (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call)
                        and 'models' in ast.dump(stmt.value.func)
                        and isinstance(stmt.targets[0], ast.Name)):
                    kind = getattr(stmt.value.func, 'attr', '')
                    if kind in ('ForeignKey', 'OneToOneField', 'ManyToManyField'):
                        kind = 'FK'
                    fields[stmt.targets[0].id] = (kind, stmt.lineno)
            if fields:
                out[node.name] = fields
                where[node.name] = (path, node.lineno)
    return out, where


def scan_usage():
    """Collect, across the application only, every attribute read and written."""
    reads, writes, gate_reads = defaultdict(set), defaultdict(set), defaultdict(set)
    for path in python_files():
        if NON_APP.search(path.replace('\\', '/')):
            continue
        src = io.open(path, encoding='utf-8').read()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        gate_lines = set()
        for m in re.finditer(r'raise (ValidationError|ValueError)', src):
            gate_lines.add(src[:m.start()].count('\n') + 1)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                name = node.attr
                if isinstance(node.ctx, ast.Store):
                    writes[name].add(path)
                else:
                    reads[name].add(path)
                    if any(abs(node.lineno - g) <= 12 for g in gate_lines):
                        gate_reads[name].add(path)
            # kwargs to objects.create(...) / update(...) are writes
            if isinstance(node, ast.Call):
                fn = getattr(node.func, 'attr', '')
                if fn in ('create', 'update', 'get_or_create', 'update_or_create', 'filter'):
                    for kw in node.keywords:
                        if kw.arg:
                            writes[kw.arg.split('__')[0]].add(path)

    # Templates read too. Without this, every field that is stored and then
    # only displayed -- address, remarks, is_active, description -- looks dead,
    # which was most of what this check reported before. A gate that mostly
    # cries wolf gets ignored, so the read set has to include the HTML.
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if d not in
                   {'venv', '.git', 'node_modules', 'staticfiles', 'files_extracted'}]
        for fn in files:
            if not fn.endswith('.html'):
                continue
            path = os.path.join(root, fn)
            try:
                src = io.open(path, encoding='utf-8', errors='ignore').read()
            except OSError:
                continue
            for m in re.finditer(r'\.([a-z_][a-z0-9_]*)', src):
                reads[m.group(1)].add(path)

    return reads, writes, gate_reads


def model_mentions():
    """{ModelName: set(paths)} across the whole repo, application files only."""
    out = defaultdict(set)
    names = set(model_fields()[0])
    for path in python_files():
        src = io.open(path, encoding='utf-8').read()
        for n in names:
            if re.search(rf'\b{re.escape(n)}\b', src):
                out[n].add(path.replace('\\', '/'))
    return out


def main():
    fields, where = model_fields()
    reads, writes, gate_reads = scan_usage()
    mentions = model_mentions()

    SKIP_FIELD = re.compile(r'^(id|created_at|updated_at|deleted_at|created_by|docstatus|'
                            r'cancelled_at|amended_from|.*_ptr)$')

    print('=' * 78)
    print("1. SELF-CERTIFIED GATES -- a gate reads it, a form types it, nothing computes it")
    print('=' * 78)
    form_fields = set()
    for path in python_files():
        if not path.endswith('forms.py'):
            continue
        src = io.open(path, encoding='utf-8').read()
        for m in re.finditer(r"fields\s*=\s*[\(\[]([^\)\]]*)[\)\]]", src, re.S):
            form_fields.update(re.findall(r"'(\w+)'", m.group(1)))
    selfcert = []
    for model, fs in sorted(fields.items()):
        for f, (kind, ln) in sorted(fs.items()):
            if SKIP_FIELD.match(f):
                continue
            key = f + '_id' if kind == 'FK' else f
            gated = bool(gate_reads.get(f) or gate_reads.get(key))
            if gated and f in form_fields and not (f in writes or key in writes):
                selfcert.append((model, f, kind))
    for model, f, kind in selfcert:
        path, ln = where.get(model, ('?', 0))
        print(f'   {model[:32]:34s} {f[:26]:28s} {kind:10s} {path}:{ln}')
    print(f'   ({len(selfcert)} candidates -- each is a gate whose input the user supplies)')

    print()
    print('=' * 78)
    print('2. DEAD WRITES -- assigned in the application, read nowhere in it')
    print('=' * 78)
    dead = []
    for model, fs in sorted(fields.items()):
        for f, (kind, ln) in sorted(fs.items()):
            if SKIP_FIELD.match(f):
                continue
            key = f + '_id' if kind == 'FK' else f
            if (f in writes or key in writes) and not (f in reads or key in reads):
                dead.append((model, f, kind))
    for model, f, kind in dead:
        print(f'   {model[:34]:36s} {f[:28]:30s} {kind}')
    print(f'   ({len(dead)} candidates)')

    print()
    print('=' * 78)
    print('3. MODEL ISLANDS -- nothing in the application does anything with them')
    print('=' * 78)
    # A model other models inherit from is reached through its subclasses, not
    # by name. spares.TaxChargeLine looked like an island for exactly that
    # reason -- PurchaseOrderTax, PurchaseInvoiceTax and SupplierQuoteTax all
    # extend it and all three have forms. Counting it as a finding would put a
    # false positive in a gate whose whole value is that its findings are real.
    base_classes = set()
    for path in python_files():
        try:
            tree = ast.parse(io.open(path, encoding='utf-8').read())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        base_classes.add(base.id)
                    elif isinstance(base, ast.Attribute):
                        base_classes.add(base.attr)

    islands = []
    for model, paths in sorted(mentions.items()):
        if model in base_classes:
            continue
        app_paths = {p for p in paths if not NON_APP.search(p)}
        # its own models.py always mentions it
        app_paths = {p for p in app_paths if not p.endswith('models.py')}
        if not app_paths:
            islands.append((model, len(paths)))
    for model, total in islands:
        path, ln = where.get(model, ('?', 0))
        print(f'   {model[:40]:42s} {path}:{ln}')
    print(f'   ({len(islands)} candidates)')

    print()
    print('=' * 78)
    print('4. STOCK-BLIND -- moves an item quantity, never near a stock write')
    print('=' * 78)
    stock_writers = set()
    for path in python_files():
        src = io.open(path, encoding='utf-8').read()
        if re.search(r'StockLedger|VASStockLedger|_stock_on_hand', src):
            stock_writers.add(path.replace('\\', '/'))
    blind = []
    for model, fs in sorted(fields.items()):
        has_qty = any(f in ('quantity', 'qty', 'total_qty') for f in fs)
        has_item = any(f in ('item', 'item_code', 'spare', 'frame') for f in fs)
        if not (has_qty and has_item):
            continue
        touched = {p for p in mentions.get(model, ()) if p in stock_writers}
        if not touched:
            path, ln = where.get(model, ('?', 0))
            blind.append((model, path, ln))
    for model, path, ln in blind:
        print(f'   {model[:40]:42s} {path}:{ln}')
    print(f'   ({len(blind)} candidates)')


if __name__ == '__main__':
    main()
