"""Fill every form the way a user would, submit it, and require no crash.

`accounts/test_post_smoke.py` posts an EMPTY body to every write path. That
catches crashes on the early-exit branch, but it does not reach the branch that
actually runs when a user completes a form -- and that is where the real defects
have been:

    jobcard_issue_spare returned early on an empty post ("Select an item and a
    positive quantity"), so the NameError on its success path -- which fired
    after stock had already moved -- was invisible to an empty-post check.

This harness behaves like a browser instead. For each form page it:

  1. GETs the page and reads the real rendered form controls,
  2. fills each control with a value that control would accept -- for a <select>
     it picks an option that actually exists, which is what makes the success
     path reachable,
  3. POSTs, and requires the response not to be a 500.

Minimal master data is seeded first so that dropdowns have something to select;
without it every select is empty and the success path stays unreachable.

Still not a correctness check -- it asserts "does not crash", not "saved the
right thing". Business-behaviour tests live with their own features.
"""
import re
from decimal import Decimal

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import Branch, User
from accounts.test_page_smoke import _walk

SKIP_FRAGMENTS = ('delete', 'logout', 'remove', 'destroy', 'purge', 'cancel')

CONTROL = re.compile(
    r'<(input|select|textarea)\b([^>]*)>', re.I | re.S)
ATTR = re.compile(r"""(\w[\w:-]*)\s*=\s*["']([^"']*)["']""")
OPTION = re.compile(r'<option\b([^>]*)>', re.I)


def _attrs(blob):
    return {k.lower(): v for k, v in ATTR.findall(blob)}


def _select_options(html, field_name):
    """Values a given <select> actually offers, in document order."""
    m = re.search(r'<select\b[^>]*name=["\']' + re.escape(field_name)
                  + r'["\'][^>]*>(.*?)</select>', html, re.I | re.S)
    if not m:
        return []
    out = []
    for opt in OPTION.findall(m.group(1)):
        a = _attrs(opt)
        v = a.get('value', '')
        if v not in ('', None):
            out.append(v)
    return out


def _value_for(kind, name, attrs, html):
    if kind == 'select':
        opts = _select_options(html, name)
        return opts[0] if opts else None
    itype = (attrs.get('type') or 'text').lower()
    if itype in ('hidden', 'submit', 'button', 'image', 'reset', 'file'):
        return None
    if itype == 'checkbox':
        return 'on'
    if itype == 'radio':
        return attrs.get('value') or 'on'
    if itype == 'number':
        return '1'
    if itype == 'date':
        return '2026-08-03'
    if itype == 'datetime-local':
        return '2026-08-03T10:00'
    if itype == 'time':
        return '10:00'
    if itype == 'email':
        return 'smoke@example.com'
    if itype == 'url':
        return 'https://example.com'
    if 'phone' in name or 'mobile' in name:
        return '9876500000'
    if 'gst' in name:
        return '29ABCDE1234F1Z5'
    if 'pin' in name:
        return '641001'
    if 'qty' in name or 'quantity' in name:
        return '1'
    if any(k in name for k in ('amount', 'rate', 'price', 'total', 'percent')):
        return '1'
    return 'Smoke'


def _build_payload(html):
    payload = {}
    for kind, blob in CONTROL.findall(html):
        attrs = _attrs(blob)
        name = attrs.get('name')
        if not name or name == 'csrfmiddlewaretoken':
            continue
        kind = kind.lower()
        # management-form values must be echoed back exactly or the formset
        # refuses the post before the view is reached
        if 'TOTAL_FORMS' in name or 'INITIAL_FORMS' in name or 'MIN_NUM' in name \
                or 'MAX_NUM' in name:
            payload[name] = attrs.get('value', '0')
            continue
        value = _value_for(kind, name, attrs, html)
        if value is not None:
            payload.setdefault(name, value)
    return payload


class FormSubmitSmokeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        """Enough master data that dropdowns are not empty.

        This fixture is the harness's reach. A page whose select has no options
        cannot be filled, so the view exits early on validation and its success
        path -- where the interesting defects live -- is never entered. Issue
        Spare needs a SparesItem and a JobCard before it will do anything at
        all, which is precisely why an empty-payload check missed the NameError
        on its success branch.
        """
        from customer_vehicles.models import CustomerVehicle
        from customers.models import BikeModel, Customer, VehicleStock
        from masters.models import (Account, ModeOfPayment, Supplier, Warehouse)
        from service.models import JobCard
        from spares.models import SparesCategory, SparesItem, StockLedger

        Branch.objects.create(branch_name='Smoke Branch')
        warehouse = Warehouse.objects.create(name='Smoke Warehouse')
        Supplier.objects.create(supplier_name='Smoke Supplier')
        customer = Customer.objects.create(
            full_name='Smoke Customer', phone='9876500001')
        bike = BikeModel.objects.create(
            brand='Smoke', model_name='Smoke Model',
            ex_showroom_price=Decimal('50000'))
        stock = VehicleStock.objects.create(
            bike_model=bike, chassis_no='SMOKECH0001')
        ModeOfPayment.objects.create(name='Smoke Cash')
        if not Account.objects.exists():
            Account.objects.create(name='Smoke Account')

        # Reaches the service and spares write paths.
        vehicle = CustomerVehicle.objects.create(customer=customer, vehicle=stock)
        JobCard.objects.create(customer_vehicle=vehicle)
        item = SparesItem.objects.create(
            item_name='Smoke Part',
            category=SparesCategory.objects.create(name='Smoke Category'),
            uom='Nos', standard_selling_rate=Decimal('100'))
        StockLedger.objects.create(
            item=item, warehouse=warehouse, quantity=Decimal('50'))

        # Each row below was added because a required dropdown was measured
        # empty, which blocks that page's success path entirely. `sales_order`
        # alone gated 8 pages, `job_card` (the used-vehicle one, a different
        # model from service.JobCard) another 7.
        from masters.models import Rack
        from rto.models import RegistrationArea
        from sales.models import Dealer, SalesEnquiry, VehicleSalesOrder
        from used_vehicles.models import (ManufacturingCompany, UsedVehicleJobCard,
                                          UsedVehicleModel, UsedVehicleRegisterNo,
                                          UsedVehicleSale, UsedVehicleSubGroup)
        from vas.models import AMCType, RSAType, WarrantyType

        VehicleSalesOrder.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('50000'))
        SalesEnquiry.objects.create()
        Dealer.objects.create(
            dealer_name='Smoke Dealer', mobile_number='9876500002',
            warehouse=warehouse, branch=Branch.objects.first())
        Rack.objects.create(name='Smoke Rack', warehouse=warehouse)
        RegistrationArea.objects.create(name='Smoke Area')
        for model, code in ((AMCType, 'SMK-AMC'), (RSAType, 'SMK-RSA'),
                            (WarrantyType, 'SMK-WTY')):
            model.objects.create(code=code, name=f'Smoke {code}')

        from datetime import date

        # --- chained documents -------------------------------------------
        # The remaining blocked dropdowns are not empty because their table is
        # empty in general, but because they offer a PRIOR document in a
        # workflow: a counter sale before its return, a spares issue before its
        # return, a purchase order before its receipt. Each chain below creates
        # that predecessor so the dependent page can actually be filled.
        from spares.models import CounterSale, SparesIssueAlteration
        from used_vehicles.models import (UsedVehiclePurchaseOrder,
                                          UsedVehiclePurchaseOrderItem)

        # sale_no is minted by CounterSale.save(), so it is not passed here.
        CounterSale.objects.create(
            customer='Smoke Counter Customer', mobile='9876500003',
            godown=warehouse, date=date(2026, 8, 1))
        SparesIssueAlteration.objects.create(
            job_card=JobCard.objects.first(), godown=warehouse,
            date=date(2026, 8, 1))
        uv_purchase_order = UsedVehiclePurchaseOrder.objects.create(
            supplier=Supplier.objects.first(), required_date=date(2026, 8, 1))
        UsedVehiclePurchaseOrderItem.objects.create(
            order=uv_purchase_order, item_code='Smoke UV PO Item',
            quantity=Decimal('10'))

        from billing.models import Invoice
        from rto.models import (NumberOrderEntryCreation, NumberReceiptEntryCreation,
                                RTORegistration)
        from sales.models import VehicleSalesOrder as _VSO
        from service.models import OutworkEntryIssue, ServiceBay, ServiceEnquiry

        # VehicleDeliveryForm offers only SUBMITTED orders -- a draft is not a
        # confirmed sale -- so the draft order above never appeared. docstatus is
        # set with .update() rather than .submit() so this fixture does not fire
        # the submit side effects (revenue posting, stock movement) that belong
        # to the tests which actually assert them.
        submitted_order = _VSO.objects.create(
            customer=customer, vehicle=stock, total_amount=Decimal('50000'))
        _VSO.objects.filter(pk=submitted_order.pk).update(
            docstatus=_VSO.DocStatus.SUBMITTED)

        ServiceBay.objects.create(bay_name='Smoke Bay')
        ServiceEnquiry.objects.create(customer_vehicle=vehicle)
        OutworkEntryIssue.objects.create(
            job_card=JobCard.objects.first(), vendor_name=Supplier.objects.first())
        Invoice.objects.create(
            invoice_number='SMOKE-INV-0001', subtotal=Decimal('1000'),
            final_amount=Decimal('1180'), invoice_date=date(2026, 8, 1))

        # RTO chain: registration -> number order entry -> number receipt entry
        RTORegistration.objects.create(sales_order=submitted_order)
        rto_order_entry = NumberOrderEntryCreation.objects.create(
            sales_order=submitted_order, agent=Supplier.objects.first())
        NumberReceiptEntryCreation.objects.create(
            order_entry=rto_order_entry, agent=Supplier.objects.first())

        used_model = UsedVehicleModel.objects.create(
            code='SMK-UV',
            manufacturer=ManufacturingCompany.objects.create(name='Smoke Mfr'),
            used_vehicle_name='Smoke Used Model',
            sub_group=UsedVehicleSubGroup.objects.create(name='Smoke Sub Group'))
        register_no = UsedVehicleRegisterNo.objects.create(
            registration_no='TN01SMOKE1', used_vehicle=used_model)
        uv_job_card = UsedVehicleJobCard.objects.create(register_no=register_no)
        # The last blocked dropdown: an outwork RETURN offers the outwork ISSUE
        # it closes. Distinct from service.OutworkEntryIssue -- the used-vehicle
        # workshop has its own chain.
        from used_vehicles.models import UsedVehicleOutworkEntryIssue
        UsedVehicleOutworkEntryIssue.objects.create(
            job_card=uv_job_card, vendor_name=Supplier.objects.first())
        UsedVehicleSale.objects.create(
            customer=customer, vehicle_number=register_no,
            delivery_date=date(2026, 8, 3), sale_amount=Decimal('40000'))

    def test_completed_forms_do_not_crash(self):
        user = User.objects.create_superuser(
            username='formsmoke', email='formsmoke@example.com',
            password='Test-Pass-123!')
        self.client.force_login(user)

        crashed, submitted, no_form = [], 0, 0
        for name, _pattern in _walk():
            if any(frag in name for frag in SKIP_FRAGMENTS):
                continue
            # Django's own admin is framework code, not ours. Its changelists
            # carry a "select all" checkbox that this filler ticks, which makes
            # the admin action machinery reject a non-numeric pk -- an artifact
            # of the harness, not a defect in this application.
            if name.startswith('admin:'):
                continue
            try:
                url = reverse(name)
            except NoReverseMatch:
                try:
                    url = reverse(name, args=[1])
                except NoReverseMatch:
                    continue
            try:
                page = self.client.get(url)
            except Exception as exc:
                crashed.append((name, url, f'GET {type(exc).__name__}: {exc}'))
                continue
            # A GET that 500s here matters even though test_page_smoke also
            # walks GETs: that test runs against an empty database, while by
            # this point the harness has created real rows. Pages that only
            # break once data exists were invisible until this was counted --
            # which is how a Sales Target saved with year=1 came to 500 its own
            # detail page unnoticed.
            if page.status_code >= 500:
                crashed.append((name, url, f'GET HTTP {page.status_code}'))
                continue
            if page.status_code != 200 or not page.content:
                continue
            html = page.content.decode('utf-8', 'ignore')
            if '<form' not in html.lower():
                continue
            payload = _build_payload(html)
            if not payload:
                no_form += 1
                continue
            try:
                response = self.client.post(url, payload)
            except Exception as exc:
                crashed.append((name, url, f'{type(exc).__name__}: {exc}'))
                continue
            if response.status_code >= 500:
                crashed.append((name, url, f'HTTP {response.status_code}'))
            else:
                submitted += 1

        print(f'\nFORM SUBMIT SMOKE: {submitted} forms completed and submitted, '
              f'{len(crashed)} CRASHED, {no_form} had no fillable controls')
        for name, url, why in crashed:
            print(f'  CRASH  {name:44s} {url:38s} {why[:120]}')

        self.assertEqual(
            crashed, [],
            f'{len(crashed)} form(s) crash when submitted with valid-looking data')
