"""Screens for Post Paid Insurance Supplier Limit.

The ceiling `service.InspayCreation.submit()` refuses a post-paid insurance
supplier against. The model and the admin registration existed; no URL, no view,
no template -- so the number the gate reads could not be set by the people the
gate is for.

Separate module star-imported at the end of masters/views.py, matching
accounts/fuel_views.py, so nothing in that file's existing content moves.
See service/test_inspay_screens.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from accounts.permissions import require_module_action

from .forms import PostPaidInsuranceSupplierLimitForm
from .models import PostPaidInsuranceSupplierLimit


@login_required
@require_module_action('masters', 'view')
def postpaid_insurance_limit_list(request):
    # Newest first, because that is the row the gate actually reads: the
    # reference keeps this as a Single (one record), and
    # InspayCreation.postpaid_limit() takes the most recent row to match.
    limits = PostPaidInsuranceSupplierLimit.objects.order_by('-created_at', '-pk')
    return render(request, 'masters/postpaid_insurance_limit_list.html',
                  {'limits': limits, 'effective': limits.first()})


@login_required
@require_module_action('masters', 'create')
def postpaid_insurance_limit_create(request):
    form = PostPaidInsuranceSupplierLimitForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Post paid insurance supplier limit saved.')
        return redirect('masters:postpaid_insurance_limit_list')
    return render(request, 'masters/postpaid_insurance_limit_form.html',
                  {'form': form, 'title': 'New Post Paid Insurance Supplier Limit'})


@login_required
@require_module_action('masters', 'edit')
def postpaid_insurance_limit_update(request, pk):
    obj = get_object_or_404(PostPaidInsuranceSupplierLimit, pk=pk)
    form = PostPaidInsuranceSupplierLimitForm(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Post paid insurance supplier limit updated.')
        return redirect('masters:postpaid_insurance_limit_list')
    return render(request, 'masters/postpaid_insurance_limit_form.html',
                  {'form': form, 'title': 'Edit Post Paid Insurance Supplier Limit',
                   'object': obj})
