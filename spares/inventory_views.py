"""Serial No, Batch and the Stock Ledger screen.

The client's 13-Aug-2026 review names all three under Inventory Management.
Serial No and Batch did not exist; `spares.StockLedger` existed but was read only
by accounts/context_processors.py, so stock balances were computed for the
dashboard and never shown as a ledger anyone could open.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py.
See spares/test_inventory_primitives.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.audit import log_action
from accounts.permissions import require_module_action

from .forms import BatchForm, SerialNoForm
from .models import Batch, SerialNo, StockLedger


# ── Serial No ────────────────────────────────────────────────────────────────

@login_required
@require_module_action('spares', 'view')
def serial_no_list(request):
    q = request.GET.get('q', '').strip()
    serials = SerialNo.objects.select_related('item', 'warehouse')
    if q:
        serials = serials.filter(
            Q(serial_no__icontains=q) | Q(item__item_name__icontains=q)
            | Q(item__item_code__icontains=q))
    return render(request, 'spares/serial_no_list.html', {'serials': serials, 'q': q})


@login_required
@require_module_action('spares', 'view')
def serial_no_detail(request, pk):
    serial = get_object_or_404(
        SerialNo.objects.select_related('item', 'warehouse'), pk=pk)
    return render(request, 'spares/serial_no_detail.html', {'serial': serial})


@login_required
@require_module_action('spares', 'create')
def serial_no_create(request):
    form = SerialNoForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        serial = form.save()
        log_action(request, 'Serial No', 'create', serial.pk)
        messages.success(request, f'Serial number {serial.serial_no} created.')
        return redirect('spares:serial_no_list')
    return render(request, 'spares/serial_no_form.html',
                  {'form': form, 'title': 'New Serial No'})


@login_required
@require_module_action('spares', 'edit')
def serial_no_update(request, pk):
    serial = get_object_or_404(SerialNo, pk=pk)
    form = SerialNoForm(request.POST or None, instance=serial)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'Serial No', 'update', pk)
        messages.success(request, 'Serial number updated.')
        return redirect('spares:serial_no_list')
    return render(request, 'spares/serial_no_form.html',
                  {'form': form, 'title': 'Edit Serial No', 'object': serial})


# ── Batch ────────────────────────────────────────────────────────────────────

@login_required
@require_module_action('spares', 'view')
def batch_list(request):
    q = request.GET.get('q', '').strip()
    batches = Batch.objects.select_related('item', 'supplier')
    if q:
        batches = batches.filter(
            Q(batch_id__icontains=q) | Q(item__item_name__icontains=q))
    return render(request, 'spares/batch_list.html', {'batches': batches, 'q': q})


@login_required
@require_module_action('spares', 'view')
def batch_detail(request, pk):
    batch = get_object_or_404(Batch.objects.select_related('item', 'supplier'), pk=pk)
    return render(request, 'spares/batch_detail.html', {'batch': batch})


@login_required
@require_module_action('spares', 'create')
def batch_create(request):
    form = BatchForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        batch = form.save()
        log_action(request, 'Batch', 'create', batch.pk)
        messages.success(request, f'Batch {batch.batch_id} created.')
        return redirect('spares:batch_list')
    return render(request, 'spares/batch_form.html',
                  {'form': form, 'title': 'New Batch'})


@login_required
@require_module_action('spares', 'edit')
def batch_update(request, pk):
    batch = get_object_or_404(Batch, pk=pk)
    form = BatchForm(request.POST or None, instance=batch)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'Batch', 'update', pk)
        messages.success(request, 'Batch updated.')
        return redirect('spares:batch_list')
    return render(request, 'spares/batch_form.html',
                  {'form': form, 'title': 'Edit Batch', 'object': batch})


# ── Stock Ledger ─────────────────────────────────────────────────────────────

@login_required
@require_module_action('spares', 'view')
def stock_ledger(request):
    q = request.GET.get('q', '').strip()
    rows = StockLedger.objects.select_related(
        'item', 'warehouse', 'rack', 'bin').order_by('item__item_name', 'warehouse__name')
    if q:
        rows = rows.filter(
            Q(item__item_name__icontains=q) | Q(item__item_code__icontains=q)
            | Q(warehouse__name__icontains=q))
    total = rows.aggregate(total=Sum('quantity'))['total'] or 0
    return render(request, 'spares/stock_ledger.html',
                  {'rows': rows, 'q': q, 'total_quantity': total})


# ── Supplier Quote -> Purchase Order ─────────────────────────────────────────

@login_required
@require_POST
@require_module_action('spares', 'create')
def quote_to_order(request, pk):
    """The screen half of SupplierQuote.convert_to_purchase_order.

    The model method without a button would be the same defect this whole round
    has been closing: capability that exists and nobody can reach.
    """
    from .models import SupplierQuote

    quote = get_object_or_404(SupplierQuote, pk=pk)
    try:
        order = quote.convert_to_purchase_order()
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect('spares:quote_detail', pk=pk)
    log_action(request, 'Supplier Quote', 'update', pk)
    messages.success(request, f'Purchase order {order.po_no} raised from this quote.')
    return redirect('spares:order_detail', pk=order.pk)
