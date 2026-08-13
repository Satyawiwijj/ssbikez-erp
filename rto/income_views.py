"""Register screen for RTO Income Creation.

The doctype existed only as a child form on an RTO registration
(`<int:rto_pk>/income/`), so income could be entered and never reviewed across
registrations. See rto/test_income_register.py.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Sum
from django.shortcuts import render

from accounts.permissions import require_module_action

from .models import RTOIncome


@login_required
@require_module_action('rto', 'view')
def rto_income_list(request):
    q = request.GET.get('q', '').strip()
    rows = RTOIncome.objects.select_related('rto_registration').order_by('-date', '-id')
    if q:
        rows = rows.filter(
            Q(income_type__icontains=q) | Q(collected_from__icontains=q))
    # Aggregate the FILTERED queryset. Totalling the unfiltered one would show a
    # figure that does not belong to the rows on screen.
    total = rows.aggregate(total=Sum('amount'))['total'] or 0
    return render(request, 'rto/rto_income_list.html',
                  {'rows': rows, 'q': q, 'total_amount': total})
