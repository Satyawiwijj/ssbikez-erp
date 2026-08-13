"""Screens for Inspay Creation, the insurance-payment batch document.

The document was complete and unreachable: a DocStatusMixin lifecycle, a
PaymentCollectionMixin derived balance, a both-payment-fields gate and a Sales
Invoice raised on submit -- registered in admin.py and nowhere else. No URL, no
view, no template. billing/payment_collection_views.py names it in a comment as
the one mixin-carrying document left out of the Collect Payment whitelist
precisely because there was no detail page to collect against or return to.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py
and accounts/fuel_views.py. See service/test_inspay_screens.py.
"""
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.audit import log_action
from accounts.permissions import require_module_action

from .forms import InspayCreationForm, InspayCreationItemFormSet
from .models import InspayCreation


def _roll_up_batch(obj):
    """Header totals are the sum of the child rows, never typed.

    The reference's client script does this in the browser as rows change; here
    it runs after the formset saves, so a batch total can never disagree with the
    rows it is a total of. pending_amount is then DERIVED from the total less
    what has actually been collected, which is the whole point of
    PaymentCollectionMixin.
    """
    rows = list(obj.items.all())
    obj.total_amount = sum((r.amount or Decimal('0') for r in rows), Decimal('0'))
    obj.total_party = len(rows)
    obj.save(update_fields=['total_amount', 'total_party'])
    obj.recalculate_pending()


@login_required
@require_module_action('service', 'view')
def inspay_creation_list(request):
    creations = (InspayCreation.objects
                 .select_related('supplier', 'pay_mode', 'branch')
                 .prefetch_related('items'))
    return render(request, 'service/inspay_creation_list.html',
                  {'creations': creations})


@login_required
@require_module_action('service', 'view')
def inspay_creation_detail(request, pk):
    obj = get_object_or_404(
        InspayCreation.objects.select_related(
            'supplier', 'pay_mode', 'branch', 'pay_from_account', 'pay_to_account',
            'invoice'),
        pk=pk)
    items = obj.items.select_related('sales_order__customer')
    return render(request, 'service/inspay_creation_detail.html', {
        'obj': obj, 'items': items,
        # Shown on the page so an operator can see the headroom before pressing
        # Submit, rather than discovering the ceiling by being refused at it.
        'postpaid_limit': obj.postpaid_limit(),
        'postpaid_exposure': obj.postpaid_exposure(),
    })


@login_required
@require_module_action('service', 'create')
def inspay_creation_create(request):
    form = InspayCreationForm(request.POST or None)
    formset = InspayCreationItemFormSet(request.POST or None, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        # Header plus child rows plus the rolled-up totals, and ATOMIC_REQUESTS
        # is not set: a partial write would leave a batch whose total disagrees
        # with the rows behind it, which is exactly the figure the credit gate
        # then reads.
        with transaction.atomic():
            obj = form.save()
            formset.instance = obj
            formset.save()
            _roll_up_batch(obj)
        log_action(request, 'Inspay Creation', 'create', obj.pk)
        messages.success(request, f'INSPAY-{obj.pk} created as Draft.')
        return redirect('service:inspay_creation_detail', pk=obj.pk)
    if request.method == 'POST':
        messages.error(request, 'Please correct the errors below.')
    return render(request, 'service/inspay_creation_form.html', {
        'form': form, 'formset': formset, 'title': 'New Inspay Creation',
    })


@login_required
@require_module_action('service', 'edit')
def inspay_creation_update(request, pk):
    obj = get_object_or_404(InspayCreation, pk=pk)
    if not obj.is_draft:
        messages.error(request, 'Only a Draft Inspay Creation can be edited.')
        return redirect('service:inspay_creation_detail', pk=pk)
    form = InspayCreationForm(request.POST or None, instance=obj)
    formset = InspayCreationItemFormSet(request.POST or None, instance=obj, prefix='items')
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            obj = form.save()
            formset.instance = obj
            formset.save()
            _roll_up_batch(obj)
        log_action(request, 'Inspay Creation', 'update', obj.pk)
        messages.success(request, f'INSPAY-{obj.pk} updated.')
        return redirect('service:inspay_creation_detail', pk=obj.pk)
    if request.method == 'POST':
        messages.error(request, 'Please correct the errors below.')
    return render(request, 'service/inspay_creation_form.html', {
        'form': form, 'formset': formset, 'object': obj,
        'title': f'Edit INSPAY-{obj.pk}',
    })


@login_required
@require_POST
@require_module_action('service', 'edit')
def inspay_creation_submit(request, pk):
    obj = get_object_or_404(InspayCreation, pk=pk)
    try:
        # Both the lifecycle refusal ("Only a Draft document can be submitted")
        # and the post-paid credit refusal arrive as ValueError from the model,
        # so the operator sees the reason instead of a 500.
        obj.submit(request.user)
        log_action(request, 'Inspay Creation', 'update', pk)
        messages.success(
            request, f'INSPAY-{obj.pk} submitted and the sales invoice raised.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('service:inspay_creation_detail', pk=pk)


@login_required
@require_POST
@require_module_action('service', 'edit')
def inspay_creation_cancel(request, pk):
    obj = get_object_or_404(InspayCreation, pk=pk)
    try:
        obj.cancel(request.user)
        log_action(request, 'Inspay Creation', 'update', pk)
        messages.success(request, f'INSPAY-{obj.pk} cancelled.')
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect('service:inspay_creation_detail', pk=pk)
