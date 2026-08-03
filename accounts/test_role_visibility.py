"""What does each role actually see in the sidebar?

Corrections report N8 ("too many unnecessary modules in the sidebar") and N11
("role-based permissions are not functioning as expected") are the same
question from two directions: a role should see the modules it can use and no
others. If the sidebar renders every section regardless of role, then N8 is a
symptom of N11 rather than a request to delete features.
"""
import re

from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User

SECTIONS = ['Sales', 'Customers', 'Finance', 'RTO', 'Service', 'Spares', 'VAS',
            'Vehicle Master', 'Used Vehicles', 'Masters', 'Reports', 'Admin']


class SidebarByRoleTests(TestCase):
    def _sections_for(self, role_name):
        role, _ = Role.objects.get_or_create(role_name=role_name)
        user = User.objects.create_user(
            username=f'sb_{role_name.replace(" ", "_").lower()}',
            email=f'{abs(hash(role_name))}@example.com',
            password='Test-Pass-123!', role=role)
        self.client.force_login(user)
        body = self.client.get(reverse('accounts:dashboard')).content.decode()
        nav = body[body.find('sidebar'):]
        return [s for s in SECTIONS
                if re.search(r'sidebar-section["\'][^>]*>\s*' + re.escape(s), nav)]

    def test_report_what_each_role_sees(self):
        for role_name in ['Sales Executive', 'Cashier', 'Spares', 'Service Advisor',
                          'Accounts', 'Managing Director']:
            seen = self._sections_for(role_name)
            print(f'  {role_name:20s} {len(seen):2d} sections: {", ".join(seen)}')
        print()

    def test_a_sales_executive_does_not_see_finance_or_spares(self):
        seen = self._sections_for('Sales Executive')
        self.assertNotIn('Finance', seen)
        self.assertNotIn('Spares', seen)
        self.assertNotIn('Admin', seen)

    def test_a_spares_user_does_not_see_sales_or_service(self):
        seen = self._sections_for('Spares')
        self.assertNotIn('Sales', seen)
        self.assertNotIn('Service', seen)
