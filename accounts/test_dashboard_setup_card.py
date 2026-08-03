"""The dashboard's setup-checklist card never rendered.

`accounts.dashboard` computed `setup_steps` and `setup_incomplete` and passed
neither into the template context. The template guards the whole "Your
Shortcuts" card with {% if setup_steps %}, and Django resolves an unknown
variable to empty rather than raising, so the card silently never appeared --
a built feature, invisible, with nothing to notice it.

Found by pyflakes ("local variable 'setup_incomplete' is assigned to but never
used"), which is now a CI step for this reason.

These tests assert the connection, not the wording: the context carries the
steps, and the incomplete flag tracks whether any master is still empty.
"""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class DashboardSetupCardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='setupcard', email='setupcard@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)

    def test_setup_steps_reach_the_template(self):
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('setup_steps', response.context)
        self.assertTrue(response.context['setup_steps'],
                        'the checklist should list the master-data steps')

    def test_card_renders_on_an_empty_install(self):
        """Nothing has been created, so the card must be visible and flagged."""
        response = self.client.get(reverse('accounts:dashboard'))
        self.assertTrue(response.context['setup_incomplete'])
        self.assertContains(response, 'Your Shortcuts')

    def test_flag_clears_once_every_master_has_a_row(self):
        from decimal import Decimal

        from accounts.models import Branch
        from customers.models import BikeModel, Customer, VehicleStock
        from masters.models import Supplier

        Branch.objects.create(branch_name='SC Branch')
        BikeModel.objects.create(
            brand='SC', model_name='SC Model', ex_showroom_price=Decimal('60000'))
        VehicleStock.objects.create(
            bike_model=BikeModel.objects.first(), chassis_no='SCCH0001')
        Supplier.objects.create(supplier_name='SC Supplier')
        Customer.objects.create(full_name='SC Customer', phone='9876533333')

        response = self.client.get(reverse('accounts:dashboard'))
        steps = response.context['setup_steps']
        self.assertFalse(
            response.context['setup_incomplete'],
            f'every master has a row, so nothing should be flagged: {steps}')
