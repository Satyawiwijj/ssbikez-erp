from e2e.base import PlaywrightTestCase
from accounts.models import Role
from customers.models import Customer


class SearchBarClickTests(PlaywrightTestCase):

    def setUp(self):
        super().setUp()
        role = Role.objects.create(role_name='Managing Director')
        self.user = self.make_user('search_e2e_admin', role=role, is_superuser=True)
        Customer.objects.create(full_name='Findable Customer Search', phone='9998887770')

    def test_clicking_the_search_icon_submits_the_search(self):
        self.login_as(self.user)
        self.goto('/accounts/dashboard/')
        # Wait for the dashboard to finish rendering before asking Playwright to
        # click. It refuses to click until an element's bounding box is identical
        # across two consecutive animation frames, so a click issued while the
        # page is still laying out times out even though the button is perfectly
        # usable. That is what happened when the dashboard gained its shortcuts
        # card: measured afterwards, the icon's box was stable, nothing was
        # animating, elementFromPoint at its centre returned the icon itself, and
        # a real click navigated correctly -- the page simply took longer to
        # settle than the click was willing to wait.
        self.page.wait_for_load_state('networkidle')
        self.page.fill('#topbar-search-input', 'Findable Customer Search')
        # Click the magnifying-glass control, not press Enter — this is the exact
        # interaction the client's report says doesn't work. Targets the <button>
        # rather than the decorative <i> inside it: the button is what a user
        # actually activates, and it is the element with the submit behaviour.
        self.page.click('.topbar form button[type="submit"]')
        self.page.wait_for_url('**/accounts/search/**')
        assert 'Findable Customer Search' in self.page.content()
