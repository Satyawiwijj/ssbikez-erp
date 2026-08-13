"""`{% form_body form %}` — render whatever the template forgot.

Most form templates in this project write their inputs out by hand, field by
field. That reads well and gives each screen its own layout, but it has one
failure mode that keeps recurring: someone adds a field to the ModelForm, the
form validates and saves it, and nobody adds it to the template. The field is
real everywhere except on screen, so the operator can never set it.

It has bitten this codebase twice that we know of -- `supplier_group`, which
prompted the SUPPLIER_FIELDS_RENDERED_EXPLICITLY list in masters/views.py, and
`has_serial_no`/`has_batch_no`, which made the Serial No and Batch masters
unusable because no item could be flagged for tracking.

Both previous fixes were lists of field names kept alongside the template. A list
is one more thing to update, so it drifts for exactly the same reason the
template did.

This tag needs no list. It renders the block, looks at the HTML that came out,
and appends any bound field whose input never appeared. Add a field to the form
and it shows up on the page by itself; move it into the hand-written layout and
it stops being appended, because it is already there.

Usage -- wrap the body of the form:

    {% load form_tags %}
    <form method="post">{% csrf_token %}
    {% form_body form %}
      ... hand-written fields ...
    {% endform_body %}
    </form>

accounts/test_form_field_completeness.py sweeps every page and fails if any
declared field still never reaches the HTML.
"""
import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

register = template.Library()

# Formset plumbing and the CSRF token are not operator input.
NEVER_APPEND = {'DELETE', 'id'}


class FormBodyNode(template.Node):
    def __init__(self, nodelist, form_expr):
        self.nodelist = nodelist
        self.form_expr = form_expr

    def render(self, context):
        rendered = self.nodelist.render(context)
        try:
            form = self.form_expr.resolve(context)
        except template.VariableDoesNotExist:
            return rendered
        if form is None or not hasattr(form, '__iter__'):
            return rendered

        missing = []
        for bound in form:
            if bound.name in NEVER_APPEND:
                continue
            # An InlineForeignKeyField is assigned from formset.instance and is
            # never typed by anyone, so its absence is correct.
            if bound.field.__class__.__name__ == 'InlineForeignKeyField':
                continue
            if re.search(rf'name=["\']{re.escape(bound.name)}["\']', rendered):
                continue
            missing.append(bound)

        if not missing:
            return rendered

        parts = [
            '<div class="row g-3 mt-1" data-appended-fields>',
        ]
        for bound in missing:
            required = ('<span class="text-danger">*</span>'
                        if bound.field.required else '')
            errors = ''
            if bound.errors:
                errors = (f'<div class="text-danger small mt-1">'
                          f'{conditional_escape(bound.errors[0])}</div>')
            help_text = ''
            if bound.help_text:
                help_text = (f'<small class="text-muted">'
                             f'{conditional_escape(bound.help_text)}</small>')
            parts.append(
                f'<div class="col-md-6">'
                f'<label class="form-label fw-semibold" for="{bound.id_for_label}">'
                f'{conditional_escape(bound.label)}{required}</label>'
                f'{bound}{errors}{help_text}</div>')
        parts.append('</div>')
        return mark_safe(rendered + ''.join(parts))


@register.tag('form_body')
def form_body(parser, token):
    try:
        _tag, form_expr = token.split_contents()
    except ValueError:
        raise template.TemplateSyntaxError(
            '{% form_body %} takes exactly one argument: the form')
    nodelist = parser.parse(('endform_body',))
    parser.delete_first_token()
    return FormBodyNode(nodelist, parser.compile_filter(form_expr))
