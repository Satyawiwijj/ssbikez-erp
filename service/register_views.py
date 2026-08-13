"""Registers for Service Feed Back and Revisit List.

Both existed only as forms hung off a job card, so nothing showed either across
job cards. See service/test_service_registers.py.

Separate module star-imported by views.py, matching billing/_gap14_31_views.py.
"""
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from accounts.permissions import require_module_action

from .models import JobCardRevisit, ServiceFeedback


@login_required
@require_module_action('service', 'view')
def service_feedback_list(request):
    q = request.GET.get('q', '').strip()
    feedbacks = ServiceFeedback.objects.select_related(
        'job_card__customer_vehicle__customer', 'submitted_by'
    ).prefetch_related('responses')
    if q:
        feedbacks = feedbacks.filter(
            Q(remarks__icontains=q)
            | Q(job_card__customer_vehicle__customer__full_name__icontains=q)
            | Q(job_card__customer_vehicle__registration_no__icontains=q))
    return render(request, 'service/service_feedback_list.html',
                  {'feedbacks': feedbacks, 'q': q})


@login_required
@require_module_action('service', 'view')
def revisit_list(request):
    q = request.GET.get('q', '').strip()
    due_only = request.GET.get('due') == '1'
    revisits = JobCardRevisit.objects.select_related(
        'job_card__customer_vehicle__customer').order_by('next_service_date')
    if q:
        revisits = revisits.filter(
            Q(job_card__customer_vehicle__customer__full_name__icontains=q)
            | Q(job_card__customer_vehicle__registration_no__icontains=q)
            | Q(notes__icontains=q))
    if due_only:
        # A revisit with no computed date cannot be shown as due or not due, so
        # it is excluded here rather than guessed at in either direction.
        revisits = revisits.filter(next_service_date__lte=timezone.localdate())
    return render(request, 'service/revisit_list.html',
                  {'revisits': revisits, 'q': q, 'due_only': due_only})
