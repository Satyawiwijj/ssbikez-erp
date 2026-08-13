"""Screens for Sales Invoice Return and Sales Finance Entry.

Both models were complete and unreachable. SalesFinanceEntry has carried its
full submit behaviour -- each loan learns what the financier actually disbursed,
and the money is recognised as received -- since it was written, and no URL ever
reached it. SalesInvoiceReturn is the credit note the client's "Sales & Returns"
module asks for; the module scored 5% in the 13-Aug-2026 review and was in truth
0%, because nothing existed at all.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py.
See billing/test_sales_invoice_return.py and billing/test_sales_finance_screens.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import require_module_action

from .forms import (SalesFinanceEntryForm, SalesFinanceEntryItemFormSet,
                    SalesInvoiceReturnForm, SalesInvoiceReturnItemFormSet)
from .models import SalesFinanceEntry, SalesInvoiceReturn


# ── Sales Invoice Return ─────────────────────────────────────────────────────

@login_required
@require_module_action('finance', 'view')
def sales_return_list(request):
    q = request.GET.get('q', '').strip()
    returns = SalesInvoiceReturn.objects.select_related(
        'invoice', 'invoice__customer').prefetch_related('items')
    if q:
        returns = returns.filter(
            Q(return_number__icontains=q)
            | Q(invoice__invoice_number__icontains=q)
            | Q(invoice__customer__full_name__icontains=q))
    return render(request, 'billing/sales_return_list.html',
                  {'returns': returns, 'q': q})


@login_required
@require_module_action('finance', 'view')
def sales_return_detail(request, pk):
    sales_return = get_object_or_404(
        SalesInvoiceReturn.objects.select_related('invoice', 'invoice__customer')
        .prefetch_related('items__invoice_item'), pk=pk)
    return render(request, 'billing/sales_return_detail.html',
                  {'sales_return': sales_return})


@login_required
@require_module_action('finance', 'create')
def sales_return_create(request):
    # The Return button on an invoice passes ?invoice=<pk>. Honouring it is what
    # makes that button mean anything -- without it the operator lands on a blank
    # form and has to find the invoice again.
    initial = {}
    invoice_pk = request.GET.get('invoice')
    if invoice_pk and invoice_pk.isdigit():
        initial['invoice'] = invoice_pk
    form = SalesInvoiceReturnForm(request.POST or None, initial=initial)
    formset = SalesInvoiceReturnItemFormSet(request.POST or None, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        # Header plus child rows plus the derived totals: three writes that must
        # not half-land. ATOMIC_REQUESTS is not set, so nothing wraps this.
        with transaction.atomic():
            sales_return = form.save(commit=False)
            sales_return.created_by = request.user
            sales_return.save()
            formset.instance = sales_return
            formset.save()
            sales_return.recompute_totals()
        messages.success(request, f'{sales_return.return_number} created as Draft.')
        return redirect('billing:sales_return_detail', pk=sales_return.pk)
    return render(request, 'billing/sales_return_form.html', {
        'form': form, 'formset': formset, 'title': 'New Sales Invoice Return',
    })


@login_required
@require_module_action('finance', 'edit')
def sales_return_update(request, pk):
    sales_return = get_object_or_404(SalesInvoiceReturn, pk=pk)
    if not sales_return.is_draft:
        messages.error(request, 'Only a Draft return can be edited.')
        return redirect('billing:sales_return_detail', pk=pk)
    form = SalesInvoiceReturnForm(request.POST or None, instance=sales_return)
    formset = SalesInvoiceReturnItemFormSet(
        request.POST or None, instance=sales_return, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            form.save()
            formset.save()
            sales_return.recompute_totals()
        messages.success(request, f'{sales_return.return_number} updated.')
        return redirect('billing:sales_return_detail', pk=pk)
    return render(request, 'billing/sales_return_form.html', {
        'form': form, 'formset': formset, 'object': sales_return,
        'title': f'Edit {sales_return.return_number}',
    })


@login_required
@require_POST
@require_module_action('finance', 'edit')
def sales_return_submit(request, pk):
    sales_return = get_object_or_404(SalesInvoiceReturn, pk=pk)
    try:
        sales_return.submit(request.user)
        messages.success(
            request,
            f'{sales_return.return_number} submitted; credit posted against '
            f'{sales_return.invoice.invoice_number}.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('billing:sales_return_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def sales_return_cancel(request, pk):
    sales_return = get_object_or_404(SalesInvoiceReturn, pk=pk)
    try:
        sales_return.cancel(request.user)
        messages.success(request, f'{sales_return.return_number} cancelled and reversed.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('billing:sales_return_detail', pk=pk)


# ── Sales Finance Entry ──────────────────────────────────────────────────────

@login_required
@require_module_action('finance', 'view')
def sales_finance_entry_list(request):
    q = request.GET.get('q', '').strip()
    entries = SalesFinanceEntry.objects.select_related('finance', 'bank_name')
    if q:
        entries = entries.filter(
            Q(reference_no__icontains=q) | Q(finance__name__icontains=q))
    return render(request, 'billing/sales_finance_entry_list.html',
                  {'entries': entries, 'q': q})


@login_required
@require_module_action('finance', 'view')
def sales_finance_entry_detail(request, pk):
    entry = get_object_or_404(
        SalesFinanceEntry.objects.select_related('finance', 'bank_name')
        .prefetch_related('items__finance_loan', 'items__customer'), pk=pk)
    return render(request, 'billing/sales_finance_entry_detail.html', {'entry': entry})


@login_required
@require_module_action('finance', 'create')
def sales_finance_entry_create(request):
    form = SalesFinanceEntryForm(request.POST or None)
    formset = SalesFinanceEntryItemFormSet(request.POST or None, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            entry = form.save()
            formset.instance = entry
            formset.save()
        messages.success(request, f'Finance entry #{entry.pk} created as Draft.')
        return redirect('billing:sales_finance_entry_detail', pk=entry.pk)
    return render(request, 'billing/sales_finance_entry_form.html', {
        'form': form, 'formset': formset, 'title': 'New Sales Finance Entry',
    })


@login_required
@require_module_action('finance', 'edit')
def sales_finance_entry_update(request, pk):
    entry = get_object_or_404(SalesFinanceEntry, pk=pk)
    if not entry.is_draft:
        messages.error(request, 'Only a Draft finance entry can be edited.')
        return redirect('billing:sales_finance_entry_detail', pk=pk)
    form = SalesFinanceEntryForm(request.POST or None, instance=entry)
    formset = SalesFinanceEntryItemFormSet(
        request.POST or None, instance=entry, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            form.save()
            formset.save()
        messages.success(request, f'Finance entry #{entry.pk} updated.')
        return redirect('billing:sales_finance_entry_detail', pk=pk)
    return render(request, 'billing/sales_finance_entry_form.html', {
        'form': form, 'formset': formset, 'object': entry,
        'title': f'Edit Finance Entry #{entry.pk}',
    })


@login_required
@require_POST
@require_module_action('finance', 'edit')
def sales_finance_entry_submit(request, pk):
    entry = get_object_or_404(SalesFinanceEntry, pk=pk)
    try:
        entry.submit(request.user)
        messages.success(
            request,
            f'Finance entry #{entry.pk} submitted; loans updated and receipt recognised.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('billing:sales_finance_entry_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def sales_finance_entry_cancel(request, pk):
    entry = get_object_or_404(SalesFinanceEntry, pk=pk)
    try:
        entry.cancel(request.user)
        messages.success(request, f'Finance entry #{entry.pk} cancelled.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('billing:sales_finance_entry_detail', pk=pk)
