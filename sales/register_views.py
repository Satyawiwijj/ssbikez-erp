"""Register (list) screens for doctypes that previously had only a child form.

Vehicle Allotment and Vehicle Fittings are standalone doctypes in the reference,
each with its own list. Here they existed only as screens hung off a sales order
-- `orders/<int:order_pk>/allot/` and `orders/<int:order_pk>/fittings/add/` --
so there was no URL that showed allotments or fittings across orders, and none
that reverse() could even build without a parent id.

The child-creation screens are unchanged: an allotment is still made from its
order, which is the correct place to make one. This is the register that was
missing beside them.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py.
See sales/test_standalone_lists.py.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render

from accounts.permissions import require_module_action

from .models import AdditionalVehicleFitting, VehicleAllotment


@login_required
@require_module_action('sales', 'view')
def allotment_list(request):
    q = request.GET.get('q', '').strip()
    allotments = VehicleAllotment.objects.select_related(
        'sales_order', 'vehicle__bike_model', 'customer', 'order_form'
    ).order_by('-id')
    if q:
        allotments = allotments.filter(
            Q(vehicle__chassis_no__icontains=q)
            | Q(customer__full_name__icontains=q)
            | Q(sales_order__order_number__icontains=q))
    return render(request, 'sales/allotment_list.html',
                  {'allotments': allotments, 'q': q})


@login_required
@require_module_action('sales', 'view')
def fitting_list(request):
    q = request.GET.get('q', '').strip()
    # Withdrawn fittings are kept, not deleted, so that a fitting quoted to a
    # customer and then dropped can still be explained. Excluding them here
    # would hide exactly the history that decision preserved -- they are shown
    # and marked instead.
    fittings = AdditionalVehicleFitting.objects.select_related(
        'sales_order__customer', 'sales_order__vehicle'
    ).order_by('-id')
    if q:
        fittings = fittings.filter(
            Q(item_name__icontains=q) | Q(item_code__icontains=q)
            | Q(sales_order__customer__full_name__icontains=q))
    return render(request, 'sales/fitting_list.html', {'fittings': fittings, 'q': q})
