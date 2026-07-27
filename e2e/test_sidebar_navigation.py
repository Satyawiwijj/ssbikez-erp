"""
Real-browser coverage for the sidebar collapse-precedence and nav-highlight
fixes shipped this session (commits f1ed1a4, f927bd9) -- both are pure
browser/JS behavior (localStorage-driven collapse state, client-side
active-link matching) that a Client()-based Django test can't observe at
all, and were only verified with throwaway scratchpad Playwright scripts
until now, never a permanent test.
"""
from e2e.base import PlaywrightTestCase
from accounts.models import Role


class SidebarNavigationTests(PlaywrightTestCase):

    def setUp(self):
        super().setUp()
        role = Role.objects.create(role_name='Managing Director')
        self.user = self.make_user('sidebar_e2e_admin', role=role, is_superuser=True)

    def _sales_section_and_links(self):
        return self.page.evaluate("""
            () => {
              const sections = [...document.querySelectorAll('.sidebar-section')];
              const sales = sections.find(s => s.textContent.trim().toLowerCase().startsWith('sales'));
              if (!sales) return null;
              const links = sales.nextElementSibling;
              const active = [...document.querySelectorAll('.sidebar-link.active')].map(l => l.textContent.trim());
              return {
                collapsed: links.classList.contains('collapsed'),
                display: getComputedStyle(links).display,
                activeLinks: active,
              };
            }
        """)

    def test_manually_collapsed_section_still_expands_when_it_contains_the_active_page(self):
        self.login_as(self.user)

        # Manually collapse "Sales" from an unrelated page -- this is the
        # exact precondition the collapse-precedence bug needed: a user
        # collapses a section while browsing something else, then later
        # navigates into that section directly.
        self.goto('/accounts/home/')
        self.page.evaluate("""
            () => {
              const sections = [...document.querySelectorAll('.sidebar-section')];
              const sales = sections.find(s => s.textContent.trim().toLowerCase().startsWith('sales'));
              const links = sales.nextElementSibling;
              // Click twice unconditionally so the toggle always runs at
              // least once, guaranteeing an explicit manual entry is
              // written to localStorage (not just an incidental default).
              sales.click();
              sales.click();
              if (!links.classList.contains('collapsed')) sales.click();
            }
        """)
        stored = self.page.evaluate("() => localStorage.getItem('sidebarCollapsedSections')")
        assert '"Sales":true' in stored

        self.goto('/sales/enquiries/')
        state = self._sales_section_and_links()
        assert state is not None
        assert state['collapsed'] is False
        assert state['display'] == 'block'

    def test_only_the_most_specific_nav_link_is_highlighted(self):
        self.login_as(self.user)
        self.goto('/sales/enquiries/')
        state = self._sales_section_and_links()
        # Both "SALES Dashboard" (/sales/) and "Sales Enquiries"
        # (/sales/enquiries/) share the /sales/ prefix -- only the longer,
        # more specific match should carry .active.
        assert state['activeLinks'] == ['Sales Enquiries']
