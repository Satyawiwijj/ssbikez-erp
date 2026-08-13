"""The seven reports docs/audit/DOCTYPE_SCORECARD.csv scored ABSENT.

Vehicle Stock Room, ATOZ - Sales, Protection Plus Purchase Report, AMC Purchase
Report, Number Plate Issue Report, RTO Income Creation Report and Dealer Stock
Report. In every case the data was already modelled, already written by a real
screen, and already covered by tests -- there was simply nothing that read it
back. Same defect class as accounts/fuel_views.py: parity measured per doctype
never asked whether a route existed.

Cross-module reports live in accounts/ (precedent: sales_report, spares_report,
service_report, gst_report in accounts/views.py), which is why these are here
rather than in the app that owns each source model.

They are the first users of the 'reports' entry in MODULE_CHOICES -- it has
existed in the permission matrix since migration 0006 with nothing behind it.

Separate module star-imported by views.py, matching accounts/fuel_views.py.
See accounts/test_missing_reports.py.
"""
import datetime
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import DateField, Q
from django.db.models.functions import Coalesce, TruncDate
from django.shortcuts import render

from accounts.permissions import require_module_action

ZERO = Decimal('0')


def _parse_date(raw):
    """An ISO date, or None for "no bound".

    A date arrives here as raw query-string text. Handing an unparseable one
    straight to a queryset raises ValidationError -- a 500 on a report the user
    reached by editing the address bar or following a stale bookmark -- so
    anything that is not an ISO date drops the bound instead.
    """
    if not raw:
        return None
    try:
        return datetime.date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _filters(request):
    """The from_date / to_date / q trio every report on this page shares.

    The raw strings go back into the form so a typo stays visible to the user
    instead of silently vanishing; the parsed dates do the filtering.
    """
    raw_from = (request.GET.get('from_date') or '').strip()
    raw_to = (request.GET.get('to_date') or '').strip()
    return {
        'from_date': raw_from,
        'to_date': raw_to,
        'q': (request.GET.get('q') or '').strip(),
        'parsed_from': _parse_date(raw_from),
        'parsed_to': _parse_date(raw_to),
    }


def _apply_range(queryset, field, flt):
    if flt['parsed_from']:
        queryset = queryset.filter(**{f'{field}__gte': flt['parsed_from']})
    if flt['parsed_to']:
        queryset = queryset.filter(**{f'{field}__lte': flt['parsed_to']})
    return queryset


def _context(flt, **extra):
    context = {'from_date': flt['from_date'], 'to_date': flt['to_date'], 'q': flt['q']}
    context.update(extra)
    return context


# ── 1. Vehicle Stock Room ────────────────────────────────────────────────────

# 'in_stock' is the default because the report answers "what is physically on
# the floor" -- a sold unit is still a VehicleStock row but it is not stock.
STOCK_ROOM_STATUSES = (
    ('in_stock', 'In stock (available + reserved)'),
    ('available', 'Available only'),
    ('reserved', 'Reserved only'),
    ('sold', 'Sold'),
    ('all', 'All'),
)


@login_required
@require_module_action('reports', 'view')
def vehicle_stock_room_report(request):
    from customers.models import VehicleStock

    flt = _filters(request)
    status = (request.GET.get('status') or 'in_stock').strip()

    # purchase_date is optional on the stock form, so a unit booked in without
    # one would fall out of every dated report. created_at is the only other
    # date the row carries and it is when the unit was entered, which is the
    # honest stand-in for an intake date.
    rows = (
        VehicleStock.objects
        .select_related('bike_model', 'branch')
        .annotate(intake_date=Coalesce(
            'purchase_date', TruncDate('created_at'), output_field=DateField()))
    )

    if status == 'in_stock':
        rows = rows.filter(stock_status__in=[
            VehicleStock.StockStatus.AVAILABLE, VehicleStock.StockStatus.RESERVED])
    elif status in dict(STOCK_ROOM_STATUSES) and status != 'all':
        rows = rows.filter(stock_status=status)

    rows = _apply_range(rows, 'intake_date', flt)

    if flt['q']:
        rows = rows.filter(
            Q(warehouse_location__icontains=flt['q'])
            | Q(chassis_no__icontains=flt['q'])
            | Q(engine_no__icontains=flt['q'])
            | Q(color__icontains=flt['q'])
            | Q(sub_group__icontains=flt['q'])
            | Q(bike_model__brand__icontains=flt['q'])
            | Q(bike_model__model_name__icontains=flt['q'])
            | Q(branch__branch_name__icontains=flt['q'])
        )

    rows = rows.order_by('warehouse_location', 'bike_model__brand', 'bike_model__model_name')

    grouped = {}
    total_value = ZERO
    for row in rows:
        # A unit with no room recorded still has to appear somewhere, or the
        # report quietly under-counts the floor.
        room = (row.warehouse_location or '').strip() or 'Unassigned'
        grouped.setdefault(room, []).append(row)
        total_value += row.bike_model.ex_showroom_price or ZERO

    rooms = [
        {'name': name, 'rows': room_rows, 'count': len(room_rows)}
        for name, room_rows in sorted(grouped.items())
    ]

    return render(request, 'accounts/vehicle_stock_room_report.html', _context(
        flt,
        rooms=rooms,
        statuses=STOCK_ROOM_STATUSES,
        selected_status=status,
        total_vehicles=sum(r['count'] for r in rooms),
        total_rooms=len(rooms),
        total_value=total_value,
    ))


# ── 2. ATOZ - Sales ──────────────────────────────────────────────────────────

@login_required
@require_module_action('reports', 'view')
def atoz_sales_report(request):
    from billing.models import Invoice
    from sales.models import VehicleSalesOrder

    flt = _filters(request)
    status = (request.GET.get('status') or '').strip()

    # VehicleSalesOrder has no order-date field of its own (checked: enquiry,
    # delivery_date and created_at are the only dates on it), so the register is
    # dated by the day the order was raised. The invoice's own date rides along
    # in its own column -- an accountant reading this needs both, and pretending
    # one is the other is how a month-end total ends up in the wrong month.
    orders = (
        VehicleSalesOrder.objects
        .select_related('customer', 'vehicle__bike_model', 'branch', 'sales_executive')
        .annotate(order_date=TruncDate('created_at'))
    )

    if status:
        orders = orders.filter(sales_status=status)

    orders = _apply_range(orders, 'order_date', flt)

    if flt['q']:
        orders = orders.filter(
            Q(order_number__icontains=flt['q'])
            | Q(customer__full_name__icontains=flt['q'])
            | Q(customer__phone__icontains=flt['q'])
            | Q(vehicle__chassis_no__icontains=flt['q'])
            | Q(vehicle__engine_no__icontains=flt['q'])
            | Q(invoices__invoice_number__icontains=flt['q'])
        ).distinct()

    orders = list(orders.order_by('order_date', 'order_number'))

    # One query for every invoice on the page instead of per-row
    # VehicleSalesOrder.current_invoice, which is a fresh query each time.
    # Cancelled invoices are excluded for the same reason current_invoice
    # excludes them: an amended order keeps its cancelled original forever.
    invoice_by_order = {}
    for invoice in (Invoice.objects
                    .filter(sales_order__in=orders)
                    .exclude(docstatus=Invoice.DocStatus.CANCELLED)
                    .order_by('sales_order_id', '-created_at')):
        invoice_by_order.setdefault(invoice.sales_order_id, invoice)

    lines, total_order_amount, total_invoiced_amount, total_discount = [], ZERO, ZERO, ZERO
    for order in orders:
        invoice = invoice_by_order.get(order.pk)
        lines.append({'order': order, 'invoice': invoice})
        total_order_amount += order.total_amount or ZERO
        total_discount += order.discount_amount or ZERO
        if invoice:
            total_invoiced_amount += invoice.final_amount or ZERO

    return render(request, 'accounts/atoz_sales_report.html', _context(
        flt,
        lines=lines,
        statuses=VehicleSalesOrder.SalesStatus.choices,
        selected_status=status,
        total_lines=len(lines),
        total_order_amount=total_order_amount,
        total_discount=total_discount,
        total_invoiced_amount=total_invoiced_amount,
    ))


# ── 3 & 4. Protection Plus / AMC Purchase Reports ────────────────────────────
#
# The reference names these two after doctypes 'Warranty Stock' and 'AMC Stock'
# (reference_erp_spec/21_Reports.md) -- a per-type stock balance plus a stock
# history child table of date / branch / supplier / quantity / balance. This
# codebase folded all three VAS stock doctypes into VASStockLedger +
# VASStockMovement, so the movement rows ARE that history: purchases come from
# VASSupplierInvoice on submit, sales from an AMC/Protection Plus package on
# submit. Same report, one shared implementation, two ledger discriminators.

def _vas_stock_report(request, *, ledger_field, template, empty_message, heading, subtitle):
    from vas.models import VASStockLedger, VASStockMovement

    flt = _filters(request)

    movements = (
        VASStockMovement.objects
        .select_related('ledger__amc_type', 'ledger__rsa_type', 'ledger__warranty_type',
                        'branch', 'supplier', 'source_invoice_item__invoice')
        .filter(**{f'ledger__{ledger_field}__isnull': False})
    )
    movements = _apply_range(movements, 'date', flt)

    if flt['q']:
        movements = movements.filter(
            Q(**{f'ledger__{ledger_field}__name__icontains': flt['q']})
            | Q(**{f'ledger__{ledger_field}__code__icontains': flt['q']})
            | Q(supplier__supplier_name__icontains=flt['q'])
            | Q(branch__branch_name__icontains=flt['q'])
        )

    rows, total_purchased, total_sold = [], 0, 0
    for movement in movements.order_by('date', 'pk'):
        quantity = movement.quantity or 0
        if quantity >= 0:
            total_purchased += quantity
        else:
            total_sold += -quantity
        rows.append({'movement': movement, 'source': _movement_source(movement)})

    balances = (VASStockLedger.objects
                .filter(**{f'{ledger_field}__isnull': False})
                .select_related(ledger_field)
                .order_by(f'{ledger_field}__name'))

    return render(request, template, _context(
        flt,
        rows=rows,
        balances=balances,
        heading=heading,
        subtitle=subtitle,
        empty_message=empty_message,
        total_movements=len(rows),
        total_purchased=total_purchased,
        total_sold=total_sold,
        net_movement=total_purchased - total_sold,
    ))


def _movement_source(movement):
    """Which document put this row in the ledger.

    Without it the register is a column of anonymous +10/-1 rows and nobody can
    reconcile a disputed balance back to a supplier bill or a customer's policy.
    """
    if movement.source_invoice_item_id:
        return f'Supplier Invoice {movement.source_invoice_item.invoice.invoice_number}'
    if movement.source_pp_package_id:
        return f'PP-{movement.source_pp_package_id}'
    if movement.source_amc_package_id:
        return f'AMC-{movement.source_amc_package_id}'
    if movement.source_rsa_package_id:
        return f'RSA-{movement.source_rsa_package_id}'
    if movement.reverses_id:
        return 'Reversal on cancel'
    return 'Manual stock entry'


@login_required
@require_module_action('reports', 'view')
def protection_plus_purchase_report(request):
    return _vas_stock_report(
        request,
        ledger_field='warranty_type',
        template='accounts/protection_plus_purchase_report.html',
        empty_message='No Protection Plus stock movements in this period.',
        heading='Protection Plus Purchase Report',
        subtitle='Protection Plus stock bought in from suppliers and sold out on packages',
    )


@login_required
@require_module_action('reports', 'view')
def amc_purchase_report(request):
    return _vas_stock_report(
        request,
        ledger_field='amc_type',
        template='accounts/amc_purchase_report.html',
        empty_message='No AMC stock movements in this period.',
        heading='AMC Purchase Report',
        subtitle='AMC stock bought in from suppliers and sold out on contracts',
    )


# ── 5. Number Plate Issue Report ─────────────────────────────────────────────

@login_required
@require_module_action('reports', 'view')
def number_plate_issue_report(request):
    from rto.models import NumberPlateIssue

    flt = _filters(request)

    # NumberPlateIssueForm does not expose issue_date, so every issue an
    # operator creates on screen has it NULL. Keying the report to issue_date
    # alone would report nothing at all while looking perfectly healthy --
    # created_at is the fallback, and the column below says which one it used.
    issues = (
        NumberPlateIssue.objects
        .select_related('receipt_entry', 'branch', 'transfer_to_branch',
                        'sub_dealer_name', 'frame')
        .prefetch_related('items__sales_order__customer')
        .annotate(effective_date=Coalesce(
            'issue_date', TruncDate('created_at'), output_field=DateField()))
    )
    issues = _apply_range(issues, 'effective_date', flt)

    if flt['q']:
        issues = issues.filter(
            Q(items__register_no__icontains=flt['q'])
            | Q(items__party_name__icontains=flt['q'])
            | Q(sub_dealer_name__supplier_name__icontains=flt['q'])
            | Q(transfer_to_branch__branch_name__icontains=flt['q'])
            | Q(branch__branch_name__icontains=flt['q'])
        ).distinct()

    rows = []
    total_declared_plates = total_vehicles = 0
    total_fitting = total_frame = total_collected = ZERO
    for issue in issues.order_by('effective_date', 'pk'):
        items = list(issue.items.all())
        rows.append({
            'issue': issue,
            'items': items,
            'issued_to': _plate_issue_recipient(issue, items),
            'dated_from_issue_date': issue.issue_date is not None,
        })
        total_declared_plates += issue.number_plate_count or 0
        total_vehicles += len(items)
        total_fitting += issue.number_plate_fitting_charges or ZERO
        total_frame += issue.frame_amount or ZERO
        total_collected += issue.collected_amount or ZERO

    return render(request, 'accounts/number_plate_issue_report.html', _context(
        flt,
        rows=rows,
        total_issues=len(rows),
        total_declared_plates=total_declared_plates,
        total_vehicles=total_vehicles,
        total_fitting=total_fitting,
        total_frame=total_frame,
        total_collected=total_collected,
    ))


def _plate_issue_recipient(issue, items):
    from rto.models import NumberPlateIssue

    if issue.issue_type == NumberPlateIssue.IssueType.SUB_DEALER:
        return str(issue.sub_dealer_name) if issue.sub_dealer_name_id else '—'
    if issue.issue_type == NumberPlateIssue.IssueType.BRANCH:
        return str(issue.transfer_to_branch) if issue.transfer_to_branch_id else '—'
    parties = [i.party_name or str(i.sales_order.customer) for i in items]
    return ', '.join(parties) if parties else '—'


# ── 6. RTO Income Creation Report ────────────────────────────────────────────

@login_required
@require_module_action('reports', 'view')
def rto_income_report(request):
    from rto.models import RTOIncome

    flt = _filters(request)

    incomes = (RTOIncome.objects
               .select_related('rto_registration__sales_order__customer'))
    incomes = _apply_range(incomes, 'date', flt)

    if flt['q']:
        incomes = incomes.filter(
            Q(income_type__icontains=flt['q'])
            | Q(collected_from__icontains=flt['q'])
            | Q(rto_registration__registration_number__icontains=flt['q'])
            | Q(rto_registration__sales_order__customer__full_name__icontains=flt['q'])
        )

    rows = list(incomes.order_by('date', 'pk'))
    total_amount = sum((row.amount or ZERO for row in rows), ZERO)

    # income_type is free text on the form, so the breakdown has to be built
    # from what was actually typed rather than from a choices list.
    by_type = {}
    for row in rows:
        label = (row.income_type or '').strip() or 'Unspecified'
        entry = by_type.setdefault(label, {'label': label, 'count': 0, 'amount': ZERO})
        entry['count'] += 1
        entry['amount'] += row.amount or ZERO

    return render(request, 'accounts/rto_income_report.html', _context(
        flt,
        rows=rows,
        by_type=sorted(by_type.values(), key=lambda e: e['label']),
        total_entries=len(rows),
        total_amount=total_amount,
    ))


# ── 7. Dealer Stock Report ───────────────────────────────────────────────────

@login_required
@require_module_action('reports', 'view')
def dealer_stock_report(request):
    from sales.models import ExchangeVehicleDealer, ExchangeVehicleDealerItem

    flt = _filters(request)

    # The only record of a vehicle sitting at a dealer is an Exchange Vehicle
    # Dealer transfer: on submit it flips the used-vehicle register row to Sold
    # and the unit physically leaves our yard for theirs. The masters app's
    # Dealer* models are price lists, not stock, so they are deliberately not a
    # source here. Draft transfers are excluded -- an unsubmitted transfer has
    # moved nothing.
    items = (
        ExchangeVehicleDealerItem.objects
        .select_related('transfer__dealer', 'transfer__to_warehouse',
                        'transfer__branch', 'registration_number__used_vehicle')
        .filter(transfer__docstatus=ExchangeVehicleDealer.DocStatus.SUBMITTED)
    )
    items = _apply_range(items, 'transfer__date', flt)

    if flt['q']:
        items = items.filter(
            Q(transfer__dealer__dealer_name__icontains=flt['q'])
            | Q(transfer__transfer_no__icontains=flt['q'])
            | Q(registration_number__registration_no__icontains=flt['q'])
            | Q(vehicle_code__icontains=flt['q'])
            | Q(vehicle_name__icontains=flt['q'])
        )

    grouped = {}
    total_amount = total_value = ZERO
    total_vehicles = 0
    for item in items.order_by('transfer__dealer__dealer_name', 'transfer__date', 'pk'):
        dealer = item.transfer.dealer
        entry = grouped.setdefault(dealer.pk, {
            'dealer': dealer, 'rows': [], 'amount': ZERO, 'value': ZERO,
        })
        entry['rows'].append(item)
        entry['amount'] += item.vehicle_amount or ZERO
        entry['value'] += item.vehicle_value or ZERO
        total_vehicles += 1
        total_amount += item.vehicle_amount or ZERO
        total_value += item.vehicle_value or ZERO

    dealers = sorted(grouped.values(), key=lambda e: e['dealer'].dealer_name)
    for entry in dealers:
        entry['count'] = len(entry['rows'])

    return render(request, 'accounts/dealer_stock_report.html', _context(
        flt,
        dealers=dealers,
        total_dealers=len(dealers),
        total_vehicles=total_vehicles,
        total_amount=total_amount,
        total_value=total_value,
    ))
