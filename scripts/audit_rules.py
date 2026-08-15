"""Re-derive every rule that refuses an operator action, rigorously.

The first pass used a regex over model clean/submit/cancel/save. That can
truncate a message at an f-string boundary, miss a dict with several entries,
and cannot see rules raised in views, forms or signals at all.

This walks the AST of every Python file in the application, finds every raise of
ValidationError / ValueError / PermissionDenied, and reconstructs the full
message including f-string parts. Then it reports:

  * rules the specification lists that no longer exist in the code
  * rules in the code the specification never lists
  * messages that read badly for a client document (fragments, placeholders,
    developer wording)
"""
import ast
import collections
import json
import pathlib
import re
import sys

APPS = ['accounts', 'billing', 'customers', 'customer_vehicles', 'masters',
        'rto', 'sales', 'service', 'spares', 'used_vehicles', 'vas']
RAISERS = {'ValidationError', 'ValueError', 'PermissionDenied'}


def literal(node):
    """Reconstruct a message from a str, f-string, or concatenation."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                out.append(v.value)
            else:
                out.append('{' + (ast.unparse(v.value) if isinstance(v, ast.FormattedValue)
                                  else ast.unparse(v)) + '}')
        return ''.join(out)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = literal(node.left), literal(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def messages_from(call):
    """Every human message inside a raise ...(...) call."""
    out = []
    for arg in call.args:
        m = literal(arg)
        if m:
            out.append((None, m))
            continue
        if isinstance(arg, ast.Dict):
            for k, v in zip(arg.keys, arg.values):
                field = literal(k) if k is not None else None
                if isinstance(v, ast.List):
                    for item in v.elts:
                        m2 = literal(item)
                        if m2:
                            out.append((field, m2))
                else:
                    m2 = literal(v)
                    if m2:
                        out.append((field, m2))
    return out


found = []
for app in APPS:
    for path in sorted(pathlib.Path(app).rglob('*.py')):
        s = str(path).replace('\\', '/')
        if '/migrations/' in s or '/test' in s or s.endswith('tests.py'):
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except SyntaxError:
            continue
        # remember the enclosing class + function for context
        stack = []

        class V(ast.NodeVisitor):
            def visit_ClassDef(self, n):
                stack.append(('class', n.name)); self.generic_visit(n); stack.pop()

            def visit_FunctionDef(self, n):
                stack.append(('def', n.name)); self.generic_visit(n); stack.pop()

            def visit_Raise(self, n):
                exc = n.exc
                if isinstance(exc, ast.Call):
                    fn = exc.func
                    name = getattr(fn, 'id', None) or getattr(fn, 'attr', None)
                    if name in RAISERS:
                        cls = next((v for k, v in reversed(stack) if k == 'class'), '')
                        fun = next((v for k, v in reversed(stack) if k == 'def'), '')
                        for field, msg in messages_from(exc):
                            found.append({
                                'file': s, 'app': app, 'cls': cls, 'fn': fun,
                                'kind': name, 'field': field, 'msg': msg.strip(),
                                'line': n.lineno,
                            })
                self.generic_visit(n)

        V().visit(tree)

# Only messages a person would read: drop internal one-word guards.
human = [f for f in found if len(f['msg']) >= 15 and ' ' in f['msg']]

by_layer = collections.Counter(
    'model' if f['file'].endswith('models.py') else
    'form' if f['file'].endswith('forms.py') else
    'view' if 'view' in f['file'] else 'other' for f in human)

print(f'RAISES WITH A HUMAN MESSAGE: {len(human)}   (all raises found: {len(found)})')
for k, v in by_layer.most_common():
    print(f'   {k:8s} {v}')

# What the specification currently lists
spec = json.load(open(sys.argv[1]))['rules']
spec_msgs = {r['message'].strip() for r in spec}
code_msgs = {f['msg'] for f in human}

# A spec message must appear in the code (allowing for f-string placeholders)
def normalise(m):
    return re.sub(r'\{[^}]*\}', '{}', m).strip().lower()

code_norm = {normalise(m) for m in code_msgs}
stale = [m for m in spec_msgs if normalise(m) not in code_norm]
print(f'\nIN SPEC BUT NOT IN CODE: {len(stale)}')
for m in stale:
    print(f'   {m[:130]}')

spec_norm = {normalise(m) for m in spec_msgs}
missing = [f for f in human if normalise(f['msg']) not in spec_norm]
print(f'\nIN CODE BUT NOT IN SPEC: {len(missing)}')
by_app = collections.Counter(f['app'] for f in missing)
for k, v in by_app.most_common():
    print(f'   {k:16s} {v}')

# Messages that would read badly in a client document
def suspect(m):
    reasons = []
    if m.endswith((',', 'and', 'or', 'the', 'a', 'to', 'of')):
        reasons.append('reads as a fragment')
    if m[:1].islower() and not m.startswith('{'):
        reasons.append('starts lower-case')
    if re.search(r'\b(self|None|True|False|docstatus|pk|_id|queryset)\b', m):
        reasons.append('developer wording')
    if m.count('{') > 2:
        reasons.append('placeholder-heavy')
    return reasons

flagged = [(r['message'], suspect(r['message'])) for r in spec if suspect(r['message'])]
print(f'\nSPEC MESSAGES THAT READ BADLY: {len(flagged)}')
for m, why in flagged:
    print(f'   [{", ".join(why)}] {m[:110]}')

json.dump(human, open(pathlib.Path(sys.argv[1]).parent / 'rules_full.json', 'w'), indent=1)
print(f'\nfull extraction written to rules_full.json')
