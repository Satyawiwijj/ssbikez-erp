"""Screens for the Fuel Slip -> Fuel Voucher Master -> Fuel Supplier Payment chain.

The client's 13-Aug-2026 review scored Fuel Expense Management at 5%. On the
measure they used -- can an operator open it -- that was right: all three
documents carried reference-parity validation gates and the payment carried a
general-ledger posting, and every one of them was registered in admin.py and
nowhere else. No URL, no view, no template.

Our own audit had measured field-and-rule parity per doctype and never asked
whether a route existed, which is why the module read as finished from the
inside while being unusable from the outside.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py.
See accounts/test_fuel_screens.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import require_module_action

from .audit import log_action
from .forms import (FuelSlipForm, FuelSupplierPaymentForm,
                    FuelVoucherDetailFormSet, FuelVoucherItemFormSet,
                    FuelVoucherMasterForm)
from .models import FuelSlip, FuelSupplierPayment, FuelVoucherMaster


# ── Fuel Slip ────────────────────────────────────────────────────────────────

@login_required
@require_module_action('finance', 'view')
def fuel_slip_list(request):
    slips = FuelSlip.objects.select_related('purpose', 'bunk_name', 'order_form')
    return render(request, 'accounts/fuel_slip_list.html', {'slips': slips})


@login_required
@require_module_action('finance', 'view')
def fuel_slip_detail(request, pk):
    slip = get_object_or_404(
        FuelSlip.objects.select_related('purpose', 'bunk_name', 'order_form'), pk=pk)
    return render(request, 'accounts/fuel_slip_detail.html', {'slip': slip})


@login_required
@require_module_action('finance', 'create')
def fuel_slip_create(request):
    form = FuelSlipForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        slip = form.save()
        log_action(request, 'Fuel Slip', 'create', slip.pk)
        messages.success(request, f'Fuel slip FS-{slip.pk} created as Draft.')
        return redirect('accounts:fuel_slip_detail', pk=slip.pk)
    return render(request, 'accounts/fuel_slip_form.html',
                  {'form': form, 'title': 'New Fuel Slip'})


@login_required
@require_module_action('finance', 'edit')
def fuel_slip_update(request, pk):
    slip = get_object_or_404(FuelSlip, pk=pk)
    if not slip.is_draft:
        messages.error(request, 'Only a Draft fuel slip can be edited.')
        return redirect('accounts:fuel_slip_detail', pk=pk)
    form = FuelSlipForm(request.POST or None, instance=slip)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'Fuel Slip', 'update', pk)
        messages.success(request, 'Fuel slip updated.')
        return redirect('accounts:fuel_slip_detail', pk=pk)
    return render(request, 'accounts/fuel_slip_form.html',
                  {'form': form, 'title': 'Edit Fuel Slip', 'object': slip})


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_slip_submit(request, pk):
    slip = get_object_or_404(FuelSlip, pk=pk)
    try:
        slip.submit(request.user)
        messages.success(request, f'Fuel slip FS-{slip.pk} submitted.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_slip_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_slip_cancel(request, pk):
    slip = get_object_or_404(FuelSlip, pk=pk)
    try:
        slip.cancel(request.user)
        messages.success(request, f'Fuel slip FS-{slip.pk} cancelled.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_slip_detail', pk=pk)


# ── Fuel Voucher Master ──────────────────────────────────────────────────────

@login_required
@require_module_action('finance', 'view')
def fuel_voucher_list(request):
    vouchers = FuelVoucherMaster.objects.select_related('bunk_name', 'credit_voucher')
    return render(request, 'accounts/fuel_voucher_list.html', {'vouchers': vouchers})


@login_required
@require_module_action('finance', 'view')
def fuel_voucher_detail(request, pk):
    voucher = get_object_or_404(
        FuelVoucherMaster.objects.select_related('bunk_name', 'credit_voucher'), pk=pk)
    return render(request, 'accounts/fuel_voucher_detail.html', {'voucher': voucher})


@login_required
@require_module_action('finance', 'create')
def fuel_voucher_create(request):
    form = FuelVoucherMasterForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        voucher = form.save()
        log_action(request, 'Fuel Voucher Master', 'create', voucher.pk)
        messages.success(request, f'Fuel voucher FV-{voucher.pk} created as Draft.')
        return redirect('accounts:fuel_voucher_detail', pk=voucher.pk)
    return render(request, 'accounts/fuel_voucher_form.html',
                  {'form': form, 'title': 'New Fuel Voucher'})


@login_required
@require_module_action('finance', 'edit')
def fuel_voucher_update(request, pk):
    voucher = get_object_or_404(FuelVoucherMaster, pk=pk)
    if not voucher.is_draft:
        messages.error(request, 'Only a Draft fuel voucher can be edited.')
        return redirect('accounts:fuel_voucher_detail', pk=pk)
    form = FuelVoucherMasterForm(request.POST or None, instance=voucher)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'Fuel Voucher Master', 'update', pk)
        messages.success(request, 'Fuel voucher updated.')
        return redirect('accounts:fuel_voucher_detail', pk=pk)
    return render(request, 'accounts/fuel_voucher_form.html',
                  {'form': form, 'title': 'Edit Fuel Voucher', 'object': voucher})


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_voucher_submit(request, pk):
    voucher = get_object_or_404(FuelVoucherMaster, pk=pk)
    try:
        voucher.submit(request.user)
        messages.success(request, f'Fuel voucher FV-{voucher.pk} submitted.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_voucher_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_voucher_cancel(request, pk):
    voucher = get_object_or_404(FuelVoucherMaster, pk=pk)
    try:
        voucher.cancel(request.user)
        messages.success(request, f'Fuel voucher FV-{voucher.pk} cancelled.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_voucher_detail', pk=pk)


# ── Fuel Supplier Payment ────────────────────────────────────────────────────

@login_required
@require_module_action('finance', 'view')
def fuel_supplier_payment_list(request):
    payments = FuelSupplierPayment.objects.select_related('supplier', 'pay_mode')
    return render(request, 'accounts/fuel_supplier_payment_list.html',
                  {'payments': payments})


@login_required
@require_module_action('finance', 'view')
def fuel_supplier_payment_detail(request, pk):
    payment = get_object_or_404(
        FuelSupplierPayment.objects
        .select_related('supplier', 'pay_mode', 'from_account', 'to_account')
        .prefetch_related('voucher_details__voucher', 'voucher_items__voucher'),
        pk=pk)
    return render(request, 'accounts/fuel_supplier_payment_detail.html',
                  {'payment': payment})


@login_required
@require_module_action('finance', 'create')
def fuel_supplier_payment_create(request):
    form = FuelSupplierPaymentForm(request.POST or None)
    details = FuelVoucherDetailFormSet(request.POST or None, prefix='details')
    items = FuelVoucherItemFormSet(request.POST or None, prefix='items')
    if (request.method == 'POST' and form.is_valid()
            and details.is_valid() and items.is_valid()):
        # Three tables in one operation. A partial write leaves a payment whose
        # own clean() rejects it as empty, and ATOMIC_REQUESTS is not set, so
        # nothing wraps this for us.
        with transaction.atomic():
            payment = form.save()
            details.instance = payment
            details.save()
            items.instance = payment
            items.save()
        log_action(request, 'Fuel Supplier Payment', 'create', payment.pk)
        messages.success(
            request, f'Fuel supplier payment FSP-{payment.pk} created as Draft.')
        return redirect('accounts:fuel_supplier_payment_detail', pk=payment.pk)
    return render(request, 'accounts/fuel_supplier_payment_form.html', {
        'form': form, 'details': details, 'items': items,
        'title': 'New Fuel Supplier Payment',
    })


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_supplier_payment_submit(request, pk):
    payment = get_object_or_404(FuelSupplierPayment, pk=pk)
    try:
        payment.submit(request.user)
        messages.success(
            request,
            f'Fuel supplier payment FSP-{payment.pk} submitted and posted to the ledger.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_supplier_payment_detail', pk=pk)


@login_required
@require_POST
@require_module_action('finance', 'edit')
def fuel_supplier_payment_cancel(request, pk):
    payment = get_object_or_404(FuelSupplierPayment, pk=pk)
    try:
        payment.cancel(request.user)
        messages.success(request, f'Fuel supplier payment FSP-{payment.pk} cancelled.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('accounts:fuel_supplier_payment_detail', pk=pk)
