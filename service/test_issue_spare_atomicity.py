"""Two rule violations in the spares quick-actions, both able to corrupt data.

Found by an improvement sweep, not by the parity audit -- these are Django-side
defects with no reference counterpart, so no matrix row would ever have caught
them.

1. NOT ATOMIC. `jobcard_issue_spare` writes SparesIssueAlteration, then
   SparesIssueAlterationItem, then updates the alteration totals, then
   decrements StockLedger -- four writes across three models with no
   transaction. A failure partway leaves a spares line that is recorded and
   billed with stock never decremented: the same halves-that-don't-meet shape
   this audit has been chasing, arrived at through a partial write instead of a
   missing link. `service_feedback_create` has the milder version -- a feedback
   header plus N answer rows, where a failure mid-loop leaves a half-answered
   record.

   The project's own rule (rules/database/TRANSACTIONS.md): any operation
   touching 2+ tables MUST be wrapped in a transaction.

2. READ-MODIFY-WRITE ON BALANCES. The same view did:

       sia.spares_total = (sia.spares_total or 0) + item_total
       ledger.quantity  = max(0, ledger.quantity - quantity)

   Both read a value into Python and write it back. Two users issuing spares at
   the same moment both read the same starting figure and one update is lost --
   on the running total, and on stock itself, which is the number the whole
   application is judged by. TRANSACTIONS.md section 10 requires atomic SQL
   (F() expressions) for exactly this.
"""
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from customer_vehicles.models import CustomerVehicle
from customers.models import BikeModel, Customer, VehicleStock
from masters.models import Warehouse
from service.models import JobCard
from spares.models import (SparesCategory, SparesItem, SparesIssueAlteration,
                           SparesIssueAlterationItem, StockLedger)


class IssueSpareAtomicityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='issuespare', email='issue@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        self.warehouse = Warehouse.objects.create(name='Issue Godown')
        bike = BikeModel.objects.create(
            brand='ISB', model_name='ISB Model', ex_showroom_price=Decimal('70000'))
        customer = Customer.objects.create(full_name='Issue Cust', phone='9876511111')
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='ISBCH0001')
        cv = CustomerVehicle.objects.create(customer=customer, vehicle=stock)
        self.jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=self.user)
        self.item = SparesItem.objects.create(
            item_name='Brake Pad', category=SparesCategory.objects.create(name='Issue Cat'),
            uom='Nos', standard_selling_rate=Decimal('500'))
        StockLedger.objects.create(
            item=self.item, warehouse=self.warehouse, quantity=Decimal('20'))

    def _post(self, quantity='2'):
        return self.client.post(
            reverse('service:jobcard_issue_spare', kwargs={'pk': self.jc.pk}),
            {'item': self.item.pk, 'quantity': quantity})

    def _on_hand(self):
        return StockLedger.objects.get(item=self.item, warehouse=self.warehouse).quantity

    def test_issuing_a_spare_decrements_stock(self):
        self._post()
        self.assertEqual(self._on_hand(), Decimal('18.000'))

    def test_a_failure_partway_leaves_nothing_behind(self):
        """Without a transaction the alteration header survives a failure in the
        line write, leaving a spares issue with no spares on it."""
        with patch.object(SparesIssueAlterationItem.objects, 'get_or_create',
                          side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self._post()
        self.assertEqual(SparesIssueAlteration.objects.count(), 0)
        self.assertEqual(SparesIssueAlterationItem.objects.count(), 0)
        self.assertEqual(self._on_hand(), Decimal('20.000'))

    def test_issuing_the_same_part_twice_accumulates_instead_of_crashing(self):
        """(alteration, item) is unique. A second issue of the same part -- a
        normal thing to do -- used to raise IntegrityError and 500."""
        self._post(quantity='2')
        self._post(quantity='3')
        self.assertEqual(self._on_hand(), Decimal('15.000'))
        sia = SparesIssueAlteration.objects.get(job_card=self.jc)
        self.assertEqual(sia.items.count(), 1)
        line = sia.items.get()
        self.assertEqual(line.quantity, Decimal('5.000'))
        # `total` is whatever the model's own save() makes it (discount + GST
        # applied); the point of this assertion is that it reflects the merged
        # quantity of 5, not a stale 2 or 3.
        self.assertEqual(line.total, Decimal('5') * line.rate * Decimal('1.18'))
        self.assertEqual(sia.spares_total, Decimal('2500.00'))

    def test_two_different_parts_each_get_a_line(self):
        other = SparesItem.objects.create(
            item_name='Clutch Cable', category=self.item.category, uom='Nos',
            standard_selling_rate=Decimal('300'))
        StockLedger.objects.create(
            item=other, warehouse=self.warehouse, quantity=Decimal('7'))
        self._post(quantity='2')
        self.client.post(
            reverse('service:jobcard_issue_spare', kwargs={'pk': self.jc.pk}),
            {'item': other.pk, 'quantity': '1'})
        sia = SparesIssueAlteration.objects.get(job_card=self.jc)
        self.assertEqual(sia.items.count(), 2)
        self.assertEqual(sia.spares_total, Decimal('1300.00'))


class ServiceFeedbackAtomicityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='fbatomic', email='fbatomic@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        bike = BikeModel.objects.create(
            brand='FBA', model_name='FBA Model', ex_showroom_price=Decimal('70000'))
        customer = Customer.objects.create(full_name='FBA Cust', phone='9876522222')
        stock = VehicleStock.objects.create(bike_model=bike, chassis_no='FBACH0001')
        cv = CustomerVehicle.objects.create(customer=customer, vehicle=stock)
        self.jc = JobCard.objects.create(customer_vehicle=cv, service_advisor=self.user)

    def test_a_failure_mid_answers_leaves_no_half_recorded_feedback(self):
        from masters.models import ServiceFeedbackQuestion
        from service.models import ServiceFeedback, ServiceFeedbackResponse
        q = ServiceFeedbackQuestion.objects.create(
            question_text='Was the work explained?',
            question_type=ServiceFeedbackQuestion.QuestionType.YES_NO, is_active=True)
        payload = {'remarks': 'fine', f'question_{q.pk}': 'yes'}
        with patch.object(ServiceFeedbackResponse.objects, 'create',
                          side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse('service:service_feedback_create', kwargs={'jc_pk': self.jc.pk}),
                    payload)
        self.assertEqual(ServiceFeedback.objects.count(), 0)
