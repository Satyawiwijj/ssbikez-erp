from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.audit import log_action
from accounts.permissions import require_module_action

from .forms import NumberPlateOrderForm, RTORegistrationForm
from .models import Form20Creation, NumberPlateOrder, RTORegistration


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@login_required
def dashboard(request):
    def safe_count(qs):
        try:
            return qs.count()
        except Exception:
            return 0

    total_reg    = safe_count(RTORegistration.objects.all())
    pending_reg  = safe_count(RTORegistration.objects.filter(registration_status='pending'))
    total_plates = safe_count(NumberPlateOrder.objects.all())
    recent_regs  = RTORegistration.objects.select_related('sales_order__customer').order_by('-created_at')[:10]

    return render(request, 'rto/dashboard.html', {
        'total_reg':    total_reg,
        'pending_reg':  pending_reg,
        'total_plates': total_plates,
        'recent_regs':  recent_regs,
    })


# ---------------------------------------------------------------------------
# NumberPlate list
# ---------------------------------------------------------------------------

@login_required
def plate_list(request):
    q = request.GET.get('q', '').strip()
    qs = NumberPlateOrder.objects.select_related('rto__sales_order__customer').order_by('-created_at')
    if q:
        qs = qs.filter(
            Q(plate_number__icontains=q) |
            Q(vendor_name__icontains=q) |
            Q(rto__sales_order__customer__full_name__icontains=q)
        )
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'rto/plate_list.html', {'plates': page_obj, 'page_obj': page_obj, 'q': q})


@login_required
def registration_list(request):
    q             = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    qs = RTORegistration.objects.select_related(
        'sales_order__customer', 'sales_order__vehicle__bike_model'
    ).all()
    if q:
        qs = qs.filter(
            Q(registration_number__icontains=q) |
            Q(form20_number__icontains=q) |
            Q(sales_order__customer__full_name__icontains=q)
        )
    if status_filter:
        qs = qs.filter(registration_status=status_filter)
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'rto/registration_list.html', {
        'registrations':  page_obj,
        'page_obj':       page_obj,
        'q':              q,
        'status_filter':  status_filter,
        'status_choices': RTORegistration.RegistrationStatus.choices,
    })


@login_required
def registration_detail(request, pk):
    rto   = get_object_or_404(
        RTORegistration.objects.select_related(
            'sales_order__customer', 'sales_order__vehicle__bike_model'
        ),
        pk=pk
    )
    plate = getattr(rto, 'number_plate_order', None)
    order = rto.sales_order
    return render(request, 'rto/registration_detail.html', {
        'rto': rto,
        'plate': plate,
        'rc_hand_overs': order.rc_hand_overs.all(),
        'form20_creations': order.form20_creations.all(),
        'registration_no_creations': order.registration_no_creations.all(),
        # Phase 9a restructured RTOPayment/RegpayCreation into header+item batch documents --
        # sales_order now lives on the item row, not the header. Found live during the
        # end-to-end audit: this view was never updated, 500ing on every RTO Registration
        # detail page since Phase 9a. Fixed by finding the distinct parent documents that have
        # at least one item row for this sales_order.
        'rto_payments': RTOPayment.objects.filter(items__sales_order=order).distinct(),
        'regpay_creations': RegpayCreation.objects.filter(items__sales_order=order).distinct(),
        'number_order_entries': order.number_order_entries.all(),
        'rc_book_creations': rto.rc_book_creations.all(),
    })


@login_required
def form20_print(request, pk):
    """Print-friendly Form 20 (RTO new-registration application)."""
    from accounts.models import CompanySettings
    rto = get_object_or_404(
        RTORegistration.objects.select_related(
            'sales_order__customer', 'sales_order__vehicle__bike_model'
        ),
        pk=pk
    )
    company = CompanySettings.get_instance()
    # Prefer the submitted Form20Creation's own engine_no/frame_no (explicitly entered and
    # saved on that document) over the vehicle master's snapshot -- the print view was
    # silently ignoring them and always showing the original vehicle-master values, even
    # when the submitted Form20Creation recorded different numbers.
    form20_creation = (
        rto.sales_order.form20_creations
        .filter(form20__docstatus=Form20Creation.DocStatus.SUBMITTED)
        .order_by('-id')
        .first()
    )
    engine_no = (form20_creation.engine_no if form20_creation and form20_creation.engine_no
                 else getattr(rto.sales_order.vehicle, 'engine_no', ''))
    frame_no = (form20_creation.frame_no if form20_creation and form20_creation.frame_no
                else getattr(rto.sales_order.vehicle, 'chassis_no', ''))
    return render(request, 'rto/form20_print.html', {
        'rto': rto, 'company': company,
        'engine_no': engine_no, 'frame_no': frame_no,
    })


@login_required
@require_module_action('rto', 'create')
def registration_create(request):
    initial = {}
    if request.GET.get('order'):
        initial['sales_order'] = request.GET['order']
    form = RTORegistrationForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        rto = form.save()
        log_action(request, 'RTO Registration', 'create', rto.pk)
        messages.success(request, 'RTO registration created successfully.')
        return redirect('rto:registration_detail', pk=rto.pk)
    return render(request, 'rto/registration_form.html',
                  {'form': form, 'title': 'New RTO Registration'})


@login_required
@require_module_action('rto', 'edit')
def registration_update(request, pk):
    rto  = get_object_or_404(RTORegistration, pk=pk)
    form = RTORegistrationForm(request.POST or None, instance=rto)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'RTO Registration', 'update', pk)
        messages.success(request, 'RTO registration updated successfully.')
        return redirect('rto:registration_detail', pk=rto.pk)
    return render(request, 'rto/registration_form.html',
                  {'form': form, 'title': 'Edit RTO Registration'})


@login_required
@require_POST
@require_module_action('rto', 'edit')
def registration_status_update(request, pk):
    rto        = get_object_or_404(RTORegistration, pk=pk)
    new_status = request.POST.get('registration_status')
    if new_status in dict(RTORegistration.RegistrationStatus.choices):
        rto.registration_status = new_status
        rto.save(update_fields=['registration_status'])
        log_action(request, 'RTO Registration', 'update', pk)
        messages.success(request, f'RTO status updated to {rto.get_registration_status_display()}.')
    return redirect('rto:registration_detail', pk=rto.pk)


@login_required
@require_module_action('rto', 'create')
def plate_create(request):
    initial = {}
    if request.GET.get('rto'):
        initial['rto'] = request.GET['rto']
    form = NumberPlateOrderForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        plate = form.save()
        log_action(request, 'Number Plate Order', 'create', plate.pk)
        messages.success(request, 'Number plate order created successfully.')
        return redirect('rto:registration_detail', pk=plate.rto_id)
    return render(request, 'rto/plate_form.html',
                  {'form': form, 'title': 'Add Number Plate Order'})


@login_required
@require_module_action('rto', 'edit')
def plate_update(request, pk):
    plate = get_object_or_404(NumberPlateOrder, pk=pk)
    form  = NumberPlateOrderForm(request.POST or None, instance=plate)
    if request.method == 'POST' and form.is_valid():
        form.save()
        log_action(request, 'Number Plate Order', 'update', pk)
        messages.success(request, 'Number plate order updated successfully.')
        return redirect('rto:registration_detail', pk=plate.rto_id)
    return render(request, 'rto/plate_form.html',
                  {'form': form, 'title': 'Edit Number Plate Order'})


# ---------------------------------------------------------------------------
# RC Book
# ---------------------------------------------------------------------------

@login_required
def rc_book_list(request):
    from .models import RCBook
    qs = RCBook.objects.select_related(
        'rto_registration__sales_order__customer'
    ).order_by('-created_at')
    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'rto/rc_book_list.html', {'rc_books': page_obj, 'page_obj': page_obj})


@login_required
@require_module_action('rto', 'create')
def rc_book_create(request, rto_pk):
    from .forms import RCBookForm
    from .models import RCBook
    rto = get_object_or_404(RTORegistration, pk=rto_pk)
    instance = RCBook.objects.filter(rto_registration=rto).first()
    initial = {'rto_registration': rto.pk}
    form = RCBookForm(request.POST or None, instance=instance, initial=initial)
    if request.method == 'POST' and form.is_valid():
        rc = form.save()
        log_action(request, 'RC Book', 'create' if not instance else 'update', rc.pk)
        messages.success(request, 'RC Book saved successfully.')
        return redirect('rto:registration_detail', pk=rto.pk)
    return render(request, 'rto/rc_book_form.html', {
        'form': form, 'rto': rto,
        'title': 'Add RC Book' if not instance else 'Update RC Book',
    })


@login_required
def rc_book_detail(request, pk):
    from .models import RCBook
    rc = get_object_or_404(RCBook.objects.select_related(
        'rto_registration__sales_order__customer'
    ), pk=pk)
    return render(request, 'rto/rc_book_detail.html', {'rc': rc})

# GAP 19, 20
from rto._gap_views import *  # noqa: E402,F401,F403

# Phase 6 — new-vehicle RTO stage documents
from rto._phase6_views import *  # noqa: E402,F401,F403



from rto.income_views import *  # noqa: E402,F401,F403
