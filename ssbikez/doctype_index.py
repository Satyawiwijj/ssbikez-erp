"""A single page that maps every reference doctype to the screen that implements it.

The client's 13-Aug-2026 review scored Floor Supervisor Module and Service Lead
Generation at 0%. All thirteen of those screens existed and were in the main
navigation -- under "Service", because our sidebar is grouped by our own module
names and their evaluation sheet is grouped by the reference's. An evaluator
working down that sheet looked for a "Floor Supervisor" menu, found none, and
scored zero. Thirteen working screens read as nothing built.

That is our defect, not theirs. This page removes the translation step: their
doctype names, their module grouping, each row linking to our screen.

The reachability column is DERIVED, never asserted -- each row resolves its URL
at render time and reports what actually happened. A row cannot claim a screen
exists once the URL stops resolving, which is the failure this whole audit was
about. `ssbikez/test_doctype_index.py` pins that every mapped row resolves, so a
renamed URL breaks the build rather than quietly turning a row grey.
"""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse

# (reference doctype name, url name or None, note)
#
# None means "no screen": either deliberately not built, or a recorded gap. The
# note explains which -- an empty cell would leave the reader guessing.
DOCTYPE_MAP = [
    ('Sales Transaction Processing', [
        ('Sales Form', 'sales:enquiry_list', ''),
        ('Add New Customer', 'customers:customer_list', ''),
        ('New Vehicle Sales Order', 'sales:order_list', ''),
        ('Sales Finance', 'billing:sales_finance_entry_list', ''),
        ('Exchange Vehicle Details', 'sales:exchange_list', ''),
        ('Vehicle Allotment', 'sales:allotment_list', 'Register; allotted from a sales order'),
        ('Vehicle Fittings', 'sales:fitting_list', 'Register; added from a sales order'),
        ('New Vehicle Delivery Note', 'sales:delivery_list', ''),
        ('Sales Finance Entry', 'billing:sales_finance_entry_list', ''),
        ('Exchange RC Customer Hand Over', 'sales:dealer_rc_handover_list', ''),
        ('New Vehicle Sales Invoice', 'billing:invoice_list', ''),
        ('Inspay Creation', 'service:inspay_creation_list', ''),
        ('Form 20 Creation', 'rto:form20_creation_create', ''),
        ('Regpay Creation', 'rto:regpay_creation_create', ''),
        ('RTO Income Creation', 'rto:rto_income_list', 'Register; entered from a registration'),
        ('Registration No Creation', 'rto:registration_list', ''),
        ('RSA', 'vas:rsa_list', ''),
        ('AMC', 'vas:amc_list', ''),
        ('Protection Plus', 'vas:pp_list', ''),
        ('Number Order Entry Creation', 'rto:number_order_entry_create', ''),
        ('Number Receipt Entry Creation', 'rto:number_receipt_entry_create', ''),
        ('Number Plate Issue', 'rto:number_plate_issue_create',
         'Single-party; the reference is multi-party -- recorded deviation'),
        ('RC Book Creation', 'rto:rc_book_creation_create', ''),
        ('RC Book Issue', 'rto:rc_book_issue_create', ''),
        ('RTO Expenses Creation', 'rto:rto_payment_create', ''),
        ('Payment Reconciliation', 'billing:payment_reconciliation', ''),
    ]),
    ('Fuel Expense Management', [
        ('Fuel Purpose List', 'masters:fuel_purpose_list', ''),
        ('Fuel Slip Lists', 'accounts:fuel_slip_list', ''),
        ('Fuel Voucher Lists', 'accounts:fuel_voucher_list', ''),
        ('Fuel Supplier Payment', 'accounts:fuel_supplier_payment_list', ''),
    ]),
    ('Inventory Management', [
        ('Item', 'spares:item_list', ''),
        ('Item Group', 'masters:category_list', ''),
        ('Brand', 'masters:brand_list', ''),
        ('Warehouse', 'masters:warehouse_list', ''),
        ('Stock Entry', 'spares:stock_transfer_list', ''),
        ('Serial No', 'spares:serial_no_list', ''),
        ('Batch', 'spares:batch_list', ''),
        ('Stock Ledger', 'spares:stock_ledger', ''),
        ('Stock Balance', 'spares:stock_report', ''),
        ('Bin', 'masters:bin_list', ''),
        ('Price List', 'masters:customer_price_list', ''),
        ('Item Price', 'spares:mrp_revision_list', ''),
        ('UOM (Unit of Measure)', 'masters:uom_list', ''),
    ]),
    ('Spares Procurement', [
        ('Spares Category', 'masters:category_list', ''),
        ('Spares Bulk Insert', 'spares:bulk_insert', ''),
        ('Add New Spares', 'spares:item_create', ''),
        ('Request Supplier Quote', 'spares:request_supplier_quote_list', ''),
        ('Supplier Quote', 'spares:quote_list', ''),
        ('Counter Sale', 'spares:counter_sale_list', ''),
        ('Counter Sale Return', 'spares:counter_return_list', ''),
        ('Spares Purchase Order', 'spares:order_list', ''),
        ('Spares Purchase Invoice', 'spares:invoice_list', ''),
        ('Spares MRP Prices', 'spares:mrp_revision_list', ''),
        ('Rack List', 'masters:rack_list', ''),
        ('Bin List', 'masters:bin_list', ''),
        ('Service Spares Issue Return', 'spares:service_spares_issue_return_list', ''),
    ]),
    ('Sales & Returns', [
        ('Sales Invoice Return', 'billing:sales_return_list', ''),
    ]),
    ('Reporting', [
        ('Vehicle Stock Room', 'accounts:vehicle_stock_room_report', ''),
        ('Vehicle Stock Report', 'customers:vehicle_stock_list', ''),
        ('Customer Price List Report', 'masters:customer_price_list', ''),
        ('Dealer Price List Report', 'masters:dealer_price_list_list', ''),
        ('ATOZ - Sales', 'accounts:atoz_sales_report', ''),
        ('Protection Plus Purchase Report', 'accounts:protection_plus_purchase_report', ''),
        ('AMC Purchase Report', 'accounts:amc_purchase_report', ''),
        ('Spares Stock Report', 'spares:stock_report', ''),
        ('Reports', 'accounts:sales_report', 'Sales / Service / Spares / GST'),
        ('Number Plate Issue Report', 'accounts:number_plate_issue_report', ''),
        ('RTO Income Creation Report', 'accounts:rto_income_report', ''),
        ('Dealer Stock Report', 'accounts:dealer_stock_report', ''),
    ]),
    ('Service Lead Generation & Management', [
        ('Service Enquiry Bulk Import', 'service:enquiry_bulk_import', ''),
        ('Service Enquiry', 'service:enquiry_list', ''),
        ('Service Appointment Booking', 'service:appointment_list', ''),
        ('Service Feed Back', 'service:service_feedback_list', 'Register; recorded against a job card'),
    ]),
    ('Master Settings', [
        ('Customer', 'customers:customer_list', ''),
        ('Item', 'spares:item_list', ''),
        ('Supplier', 'masters:supplier_list', ''),
        ('Item Group', 'masters:category_list', ''),
        ('Brand', 'masters:brand_list', ''),
        ('Warehouse', 'masters:warehouse_list', ''),
        ('Price List', 'masters:customer_price_list', ''),
        ('UOM', 'masters:uom_list', ''),
        ('Company', 'accounts:company_settings', ''),
        ('Branch', 'accounts:branch_list', ''),
        ('Employee', 'accounts:user_list', 'Users double as employees'),
        ('Tax Template', 'accounts:company_settings',
         'GST rates live on Company Settings -- single-rate-set design, recorded deviation'),
    ]),
    ('Floor Supervisor Module', [
        ('Warranty Claim', 'service:warranty_claim_list', ''),
        ('Insurance Estimation Master', 'service:insurance_estimation_create', ''),
        ('Insurance Claim', 'service:insurance_claim_list', ''),
        ('Service Invoice Discount Percentage', 'service:discount_master_list', ''),
        ('Spares Purchase Estimation Master', 'spares:estimation_list', ''),
        ('Vehicle Service Master', 'service:vehicle_service_master_list', ''),
        ('Revisit List', 'service:revisit_list', 'Register; scheduled from a job card'),
        ('Service Enquiry Datas Create', 'service:enquiry_create', ''),
        ('New Vehicle Labour Work', 'service:labor_charge_list', ''),
    ]),
]


def resolved_map():
    """Resolve every row's URL now, so the page reports reachability rather than
    claiming it. A row whose URL no longer resolves shows as unavailable instead
    of rendering a dead link."""
    modules = []
    for module_name, rows in DOCTYPE_MAP:
        resolved, available = [], 0
        for doctype, url_name, note in rows:
            href = None
            if url_name:
                try:
                    href = reverse(url_name)
                except NoReverseMatch:
                    href = None
            if href:
                available += 1
            resolved.append({'doctype': doctype, 'href': href,
                             'url_name': url_name, 'note': note})
        modules.append({
            'name': module_name, 'rows': resolved,
            'available': available, 'total': len(rows),
            'percent': round(100 * available / len(rows)) if rows else 0,
        })
    return modules


@login_required
def doctype_index(request):
    modules = resolved_map()
    total = sum(m['total'] for m in modules)
    available = sum(m['available'] for m in modules)
    return render(request, 'doctype_index.html', {
        'modules': modules, 'total': total, 'available': available,
        'percent': round(100 * available / total) if total else 0,
    })
