from datetime import date
from decimal import Decimal
from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from masters.models import Supplier
from used_vehicles.models import (UsedVehiclePurchaseOrder, UsedVehiclePurchaseOrderItem,
                                  UsedVehiclePurchaseReceipt)
from used_vehicles.forms import UsedVehiclePurchaseReceiptForm

class ChainAudit(TestCase):
    def test_chain(self):
        User = get_user_model()
        user = User.objects.create_superuser(username='auditor', email='a@e.com', password='X-pass-123!')
        self.client.force_login(user)
        supplier = Supplier.objects.create(supplier_name='Audit Supplier')

        # ---- PROPOSED CHAIN VERBATIM ----
        used_purchase_order = UsedVehiclePurchaseOrder.objects.create(
            supplier=supplier,
            required_date=date(2026, 8, 1),
        )
        UsedVehiclePurchaseOrderItem.objects.create(
            order=used_purchase_order,
            item_code='Smoke UV PO Item',
            quantity=Decimal('10'),
        )
        # ---------------------------------
        print("PO created:", used_purchase_order.po_number, "docstatus=", used_purchase_order.docstatus)

        # Q4: does it appear in the dropdown?
        f = UsedVehiclePurchaseReceiptForm()
        qs = f.fields['purchase_order'].queryset
        print("DROPDOWN contains PO:", used_purchase_order in qs, "| queryset:", qs.query.where or "NO FILTER")
        print("supplier dropdown ok:", supplier in f.fields['supplier'].queryset)

        # Does the real create view accept a receipt against it?
        payload = {
            'purchase_order': used_purchase_order.pk, 'supplier': supplier.pk,
            'required_date': '2026-08-02',
            'items-TOTAL_FORMS': '1', 'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0', 'items-MAX_NUM_FORMS': '1000',
            'items-0-item_code': 'Smoke UV PO Item', 'items-0-quantity': '10',
            'items-0-uom': 'Nos', 'items-0-rate': '0',
        }
        r = self.client.post(reverse('used_vehicles:purchase_receipt_create'), payload)
        print("POST status:", r.status_code)
        print("messages:", [str(m) for m in r.wsgi_request._messages])
        print("Receipt created:", UsedVehiclePurchaseReceipt.objects.filter(purchase_order=used_purchase_order).exists())

        # over-receipt headroom check: what if PO item were missing?
        po2 = UsedVehiclePurchaseOrder.objects.create(supplier=supplier, required_date=date(2026,8,1))
        payload2 = dict(payload, purchase_order=po2.pk)
        r2 = self.client.post(reverse('used_vehicles:purchase_receipt_create'), payload2)
        print("NO-PO-ITEM status:", r2.status_code, [str(m) for m in r2.wsgi_request._messages])
