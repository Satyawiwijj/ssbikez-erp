"""Brand, UOM, Serial No, Batch and the Stock Ledger screen.

The client's 13-Aug-2026 review names all five under Inventory Management /
Master Settings. Four did not exist in any form -- no model, no URL, no template
-- and `spares.StockLedger` existed but was read only by
accounts/context_processors.py, so no operator could see stock balances as a
ledger.

Brand and UOM are stored as free text on ~15 models across this codebase
(SparesItem.brand, SparesItem.uom, and line-item rows in masters/sales/spares).
Converting every one of those to a foreign key would be a wide, risky migration
for no behavioural gain, and `spares.SparesIssueAlteration.brand` is a different
thing entirely -- a tenant tag with its own BRAND_CHOICES, which must not be
caught up in it. The masters are therefore added as the controlled vocabulary
the reference provides, and the item form offers them as a list; the stored
value stays text. Recorded as a deliberate difference in docs/audit/DEVIATIONS.md.
"""
from datetime import date

from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from accounts.models import User
from masters.models import Brand, UOM, Warehouse
from spares.models import Batch, SerialNo, SparesItem, StockLedger


class InventoryScreensReachableTests(TestCase):
    EXPECTED = [
        'masters:brand_list', 'masters:brand_create',
        'masters:uom_list', 'masters:uom_create',
        'spares:serial_no_list', 'spares:serial_no_create',
        'spares:batch_list', 'spares:batch_create',
        'spares:stock_ledger',
    ]

    def test_every_inventory_primitive_has_a_url(self):
        missing = []
        for name in self.EXPECTED:
            try:
                reverse(name)
            except NoReverseMatch:
                missing.append(name)
        self.assertEqual(missing, [], f'unreachable inventory screens: {missing}')


class BrandAndUOMTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inv1', email='i1@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_brand_round_trips(self):
        self.assertEqual(self.client.get(reverse('masters:brand_list')).status_code, 200)
        self.client.post(reverse('masters:brand_create'),
                         {'brand_name': 'Hero', 'is_active': 'on'})
        self.assertTrue(Brand.objects.filter(brand_name='Hero').exists())

    def test_brand_names_are_unique(self):
        Brand.objects.create(brand_name='Honda')
        r = self.client.post(reverse('masters:brand_create'),
                             {'brand_name': 'Honda', 'is_active': 'on'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Brand.objects.filter(brand_name='Honda').count(), 1)

    def test_uom_round_trips(self):
        self.assertEqual(self.client.get(reverse('masters:uom_list')).status_code, 200)
        self.client.post(reverse('masters:uom_create'),
                         {'uom_name': 'Litre', 'is_active': 'on'})
        self.assertTrue(UOM.objects.filter(uom_name='Litre').exists())

    def test_a_whole_number_uom_is_flagged(self):
        """`Nos` cannot be issued as 2.5. The reference carries the same flag,
        and it is the only thing that makes a UOM master more than a label."""
        uom = UOM.objects.create(uom_name='Nos', must_be_whole_number=True)
        self.assertTrue(uom.must_be_whole_number)


class SerialNoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inv2', email='i2@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.item = SparesItem.objects.create(item_name='Brake Pad', has_serial_no=True)
        self.warehouse = Warehouse.objects.create(name='Main WH')

    def test_list_and_create_render(self):
        self.assertEqual(self.client.get(reverse('spares:serial_no_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('spares:serial_no_create')).status_code, 200)

    def test_create_posts_a_serial(self):
        self.client.post(reverse('spares:serial_no_create'), {
            'serial_no': 'SN-0001', 'item': self.item.pk,
            'warehouse': self.warehouse.pk, 'status': SerialNo.Status.ACTIVE,
            'purchase_date': '2026-08-01',
        })
        self.assertTrue(SerialNo.objects.filter(serial_no='SN-0001').exists())

    def test_a_serial_number_cannot_be_reused(self):
        """Two units sharing a serial makes the whole point of tracking them
        individually meaningless."""
        SerialNo.objects.create(serial_no='SN-DUP', item=self.item)
        r = self.client.post(reverse('spares:serial_no_create'), {
            'serial_no': 'SN-DUP', 'item': self.item.pk,
            'status': SerialNo.Status.ACTIVE,
        })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(SerialNo.objects.filter(serial_no='SN-DUP').count(), 1)

    def test_only_serialised_items_are_offered(self):
        from spares.forms import SerialNoForm
        plain = SparesItem.objects.create(item_name='Grease', has_serial_no=False)
        offered = list(SerialNoForm().fields['item'].queryset)
        self.assertIn(self.item, offered)
        self.assertNotIn(plain, offered)

    def test_the_tracking_flags_can_actually_be_set_from_the_item_screen(self):
        """The flags gate which items this whole feature offers, and they were
        added to the model and the form but never rendered on the item template
        -- so nothing could be flagged, the Serial No and Batch screens offered
        an empty list, and the feature was unusable while every test passed.

        Caught by accounts/test_form_field_completeness.py. Pinned here as well
        because the sweep proves the input exists, and this proves it works.
        """
        from spares.forms import SparesItemForm
        self.assertIn('has_serial_no', SparesItemForm().fields)
        r = self.client.get(reverse('spares:item_create'))
        self.assertContains(r, 'name="has_serial_no"')
        self.assertContains(r, 'name="has_batch_no"')

        self.client.post(reverse('spares:item_create'), {
            'item_name': 'Tracked Part', 'uom': 'Nos', 'has_serial_no': 'on',
            'has_batch_no': 'on', 'opening_stock': '0', 'valuation_rate': '0',
            'standard_selling_rate': '0', 'mrp': '0', 'max_discount': '0',
            'sgst': '9', 'cgst': '9', 'reorder_level': '0', 'reorder_qty': '0',
            'warranty_period_days': '0', 'helmet_rate': '0',
        })
        created = SparesItem.objects.filter(item_name='Tracked Part').first()
        self.assertIsNotNone(created, 'the item form rejected a valid submission')
        self.assertTrue(created.has_serial_no)
        self.assertTrue(created.has_batch_no)
        # The point of the flag: the Serial No screen must now offer this item.
        from spares.forms import SerialNoForm
        self.assertIn(created, list(SerialNoForm().fields['item'].queryset))


class BatchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inv3', email='i3@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.item = SparesItem.objects.create(item_name='Engine Oil', has_batch_no=True)

    def test_list_and_create_render(self):
        self.assertEqual(self.client.get(reverse('spares:batch_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('spares:batch_create')).status_code, 200)

    def test_create_posts_a_batch(self):
        self.client.post(reverse('spares:batch_create'), {
            'batch_id': 'B-001', 'item': self.item.pk,
            'manufacturing_date': '2026-01-01', 'expiry_date': '2027-01-01',
            'batch_qty': '100',
        })
        self.assertTrue(Batch.objects.filter(batch_id='B-001').exists())

    def test_expiry_cannot_precede_manufacture(self):
        r = self.client.post(reverse('spares:batch_create'), {
            'batch_id': 'B-BAD', 'item': self.item.pk,
            'manufacturing_date': '2026-06-01', 'expiry_date': '2026-01-01',
            'batch_qty': '10',
        })
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Batch.objects.filter(batch_id='B-BAD').exists())

    def test_is_expired_reads_the_date(self):
        past = Batch.objects.create(
            batch_id='B-OLD', item=self.item, expiry_date=date(2020, 1, 1))
        future = Batch.objects.create(
            batch_id='B-NEW', item=self.item, expiry_date=date(2099, 1, 1))
        none_set = Batch.objects.create(batch_id='B-NONE', item=self.item)
        self.assertTrue(past.is_expired)
        self.assertFalse(future.is_expired)
        self.assertFalse(none_set.is_expired, 'a batch with no expiry is not expired')


class StockLedgerScreenTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='inv4', email='i4@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.item = SparesItem.objects.create(item_name='Chain')
        self.warehouse = Warehouse.objects.create(name='Ledger WH')
        StockLedger.objects.create(
            item=self.item, warehouse=self.warehouse, quantity=7)

    def test_the_ledger_renders_its_rows(self):
        r = self.client.get(reverse('spares:stock_ledger'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Chain')

    def test_it_filters_by_item(self):
        other = SparesItem.objects.create(item_name='Sprocket')
        StockLedger.objects.create(item=other, warehouse=self.warehouse, quantity=3)
        r = self.client.get(reverse('spares:stock_ledger'), {'q': 'Sprocket'})
        self.assertContains(r, 'Sprocket')
        self.assertNotContains(r, 'Chain')
