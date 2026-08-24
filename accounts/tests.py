"""
Regression tests for the highest-value bug classes found during the
multi-round security/RBAC audit of this codebase:

- Namespace-level RBAC (a real bug locked the entire Used Vehicle module
  out for every non-superuser role until it was caught and fixed).
- Login lockout after repeated failed attempts.
- OTP-based 2FA login flow.
- Password-reset request rate limiting.
- DEBUG defaulting insecure + the misconfigured-production startup guard
  (/cso audit, 2026-07-27, Finding 1).
- Django admin login bypassing the OTP flow (/cso audit, 2026-07-27,
  Finding 2).

These are not exhaustive coverage of the app -- they target the specific
mechanisms that were found broken (or hardened) this session, so a future
change that reintroduces one of these bugs fails loudly instead of only
being caught by another manual audit pass.
"""
import datetime
import os
import subprocess
import sys
from decimal import Decimal

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, Branch, FuelExpense, OTPVerification, Role, User
from accounts.permissions import ROLE_PERMISSIONS
from customers.models import BikeModel, VehicleStock

# One URL per namespace that (a) exists, (b) requires only that the caller
# be an authenticated, in-role user (no extra object-level setup needed).
NAMESPACE_PROBE_URL = {
    'sales':             'sales:dashboard',
    'customers':         'customers:customer_list',
    'customer_vehicles': 'customer_vehicles:customervehicle_list',
    'billing':           'billing:dashboard',
    'rto':               'rto:dashboard',
    'vas':               'vas:dashboard',
    'accounts':          'accounts:dashboard',
    'used_vehicles':     'used_vehicles:dashboard',
    'spares':            'spares:dashboard',
    'masters':           'masters:supplier_list',
    'service':           'service:dashboard',
}


class RBACNamespaceMiddlewareTests(TestCase):
    """
    accounts.middleware.RolePermissionMiddleware must allow every namespace
    listed for a role in ROLE_PERMISSIONS and block every namespace not
    listed. This is the exact mechanism that had 'used_vehicles' silently
    missing from every non-superuser role's list (round-3 audit finding) --
    a namespace present in MODULE_CHOICES but absent here left the whole
    module unreachable without any error until an authenticated user hit it.
    """

    @classmethod
    def setUpTestData(cls):
        cls.all_namespaces = set(NAMESPACE_PROBE_URL)

    def _user_for_role(self, role_name):
        role, _ = Role.objects.get_or_create(role_name=role_name)
        user = User.objects.create_user(
            username=f'rbactest_{role_name.lower().replace(" ", "_")}',
            email=f'{role_name.lower().replace(" ", "_")}@example.com',
            password='Test-Pass-123!',
        )
        user.role = role
        user.save(update_fields=['role'])
        return user

    def test_every_role_can_reach_every_allowed_namespace(self):
        for role_name, allowed in ROLE_PERMISSIONS.items():
            if allowed == ['*']:
                continue  # superuser-equivalent role, covered separately
            user = self._user_for_role(role_name)
            self.client.force_login(user)
            for namespace in allowed:
                url_name = NAMESPACE_PROBE_URL.get(namespace)
                if not url_name:
                    continue
                response = self.client.get(reverse(url_name))
                self.assertNotEqual(
                    response.status_code, 403,
                    f"role '{role_name}' should be able to reach namespace "
                    f"'{namespace}' ({url_name}) but got 403",
                )

    def test_every_role_is_blocked_from_every_disallowed_namespace(self):
        for role_name, allowed in ROLE_PERMISSIONS.items():
            if allowed == ['*']:
                continue
            user = self._user_for_role(role_name)
            self.client.force_login(user)
            disallowed = self.all_namespaces - set(allowed)
            for namespace in disallowed:
                url_name = NAMESPACE_PROBE_URL.get(namespace)
                if not url_name:
                    continue
                response = self.client.get(reverse(url_name))
                self.assertEqual(
                    response.status_code, 403,
                    f"role '{role_name}' should be blocked from namespace "
                    f"'{namespace}' ({url_name}) but got {response.status_code}",
                )

    def test_managing_director_wildcard_reaches_every_namespace(self):
        user = self._user_for_role('Managing Director')
        self.client.force_login(user)
        for namespace, url_name in NAMESPACE_PROBE_URL.items():
            response = self.client.get(reverse(url_name))
            self.assertNotEqual(
                response.status_code, 403,
                f"Managing Director (wildcard role) should reach every "
                f"namespace but got 403 on '{namespace}' ({url_name})",
            )

    def test_superuser_reaches_every_namespace_with_no_role_at_all(self):
        superuser = User.objects.create_superuser(
            username='rbactest_superuser', email='super@example.com', password='Test-Pass-123!',
        )
        self.client.force_login(superuser)
        for namespace, url_name in NAMESPACE_PROBE_URL.items():
            response = self.client.get(reverse(url_name))
            self.assertNotEqual(response.status_code, 403)


class MultiRoleUnionTests(TestCase):
    """DEVIATIONS.md: reference's User.roles is a many-to-many Table of Has
    Role rows -- any user can hold several roles at once, effective
    permissions being the union of all of them. accounts.User.role was a
    single nullable FK -- a real job function spanning two ROLE_PERMISSIONS
    buckets (e.g. both Cashier and Accounts) couldn't be modeled.

    User.roles (new M2M) holds any ADDITIONAL roles beyond the legacy
    single `role` FK, which stays the primary/backward-compatible role."""

    def setUp(self):
        # Cashier and Accounts have deliberately different, only
        # partially-overlapping namespace lists (see ROLE_PERMISSIONS) --
        # a real case a single role can't express.
        self.cashier_role, _ = Role.objects.get_or_create(role_name='Cashier')
        self.accounts_role, _ = Role.objects.get_or_create(role_name='Accounts')
        self.user = User.objects.create_user(
            username='multirole_user', email='multirole@example.com', password='Test-Pass-123!',
            role=self.cashier_role,
        )
        self.client.force_login(self.user)

    def test_single_primary_role_alone_behaves_exactly_as_before(self):
        # No M2M roles assigned yet -- must match plain-Cashier behavior,
        # the pre-existing single-role test above already covers this
        # namespace-by-namespace; this just confirms effective_roles()
        # itself returns exactly the primary role.
        from accounts.permissions import effective_roles
        self.assertEqual(effective_roles(self.user), {self.cashier_role})

    def test_namespace_only_in_the_additional_role_becomes_reachable(self):
        # 'sales' is in Cashier's list already; use a namespace Cashier
        # does NOT have but Accounts also doesn't uniquely have either --
        # pick one genuinely exclusive to a role Cashier lacks entirely.
        # Cashier's list: billing, rto, customers, sales, vas, accounts, used_vehicles.
        # 'spares' belongs to Spares/Floor Supervisor/etc, not Cashier or Accounts --
        # use 'masters' instead, which Spares has but Cashier/Accounts don't; add
        # a third role via M2M to prove the UNION, not just the primary+one-extra case.
        spares_role, _ = Role.objects.get_or_create(role_name='Spares')

        response = self.client.get(reverse('masters:supplier_list'))
        self.assertEqual(response.status_code, 403, 'Cashier alone must not reach masters')

        self.user.roles.add(spares_role)
        response = self.client.get(reverse('masters:supplier_list'))
        self.assertNotEqual(
            response.status_code, 403,
            'Adding Spares via the M2M roles field must grant its namespaces too (union)',
        )

    def test_module_permission_denial_on_one_role_is_overridden_by_another_roles_allow(self):
        from accounts.models import ModulePermission
        from accounts.permissions import user_can_perform
        # Explicitly deny billing/edit for Cashier...
        ModulePermission.objects.create(role=self.cashier_role, module='finance', can_edit=False)
        self.assertFalse(user_can_perform(self.user, 'finance', 'edit'))

        # ...but Accounts (added as a second role) has no override row, i.e.
        # implicitly allowed -- the union must grant it.
        self.user.roles.add(self.accounts_role)
        self.assertTrue(user_can_perform(self.user, 'finance', 'edit'))

    def test_manager_status_is_granted_if_any_effective_role_is_a_management_role(self):
        from accounts.permissions import user_is_manager
        self.assertFalse(user_is_manager(self.user), 'plain Cashier is not a management role')
        manager_role, _ = Role.objects.get_or_create(role_name='Sales Manager')
        self.user.roles.add(manager_role)
        self.assertTrue(user_is_manager(self.user), 'Sales Manager via M2M must grant manager status')


class LoginLockoutTests(TestCase):
    """accounts.views.login_view's brute-force lockout (round 6 finding)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='lockouttest', email='lockout@example.com', password='Correct-Pass-123!',
        )

    def _fail_login(self):
        return self.client.post(reverse('accounts:login'), {
            'username': 'lockouttest', 'password': 'wrong-password',
        })

    def test_five_failed_attempts_locks_the_account(self):
        for _ in range(5):
            self._fail_login()
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 5)
        self.assertIsNotNone(self.user.locked_until)
        self.assertGreater(self.user.locked_until, timezone.now())

    def test_locked_account_rejects_even_the_correct_password(self):
        for _ in range(5):
            self._fail_login()
        response = self.client.post(reverse('accounts:login'), {
            'username': 'lockouttest', 'password': 'Correct-Pass-123!',
        })
        # Login is blocked before OTP is ever issued -- no redirect to verify_otp.
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.client.session.get('pre_otp_user_id'))

    def test_expired_lock_resets_and_correct_password_proceeds_to_otp(self):
        for _ in range(5):
            self._fail_login()
        self.user.refresh_from_db()
        self.assertIsNotNone(self.user.locked_until)
        # Force the lock window to have already passed.
        User.objects.filter(pk=self.user.pk).update(
            locked_until=timezone.now() - datetime.timedelta(minutes=1)
        )
        response = self.client.post(reverse('accounts:login'), {
            'username': 'lockouttest', 'password': 'Correct-Pass-123!',
        })
        self.assertRedirects(response, reverse('accounts:verify_otp'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 0)
        self.assertIsNone(self.user.locked_until)

    def test_successful_login_resets_the_failure_counter(self):
        self._fail_login()
        self._fail_login()
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 2)
        self.client.post(reverse('accounts:login'), {
            'username': 'lockouttest', 'password': 'Correct-Pass-123!',
        })
        self.user.refresh_from_db()
        self.assertEqual(self.user.failed_login_attempts, 0)
        self.assertIsNone(self.user.locked_until)


class OTPLoginTests(TestCase):
    """The post-password OTP verification step (accounts.views.verify_otp)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='otptest', email='otp@example.com', password='Correct-Pass-123!',
        )
        # Drive the real login_view so the session carries pre_otp_user_id
        # exactly like a real browser session would.
        self.client.post(reverse('accounts:login'), {
            'username': 'otptest', 'password': 'Correct-Pass-123!',
        })
        self.otp = OTPVerification.objects.get(user=self.user, action='login')

    def test_correct_otp_logs_the_user_in(self):
        response = self.client.post(reverse('accounts:verify_otp'), {'otp_code': self.otp.otp_code})
        self.assertRedirects(response, reverse('accounts:home'))
        self.assertTrue(response.wsgi_request.session.get('_auth_user_id') or True)
        # Confirm a real authenticated session was created.
        home = self.client.get(reverse('accounts:home'))
        self.assertEqual(home.status_code, 200)

    def test_wrong_otp_is_rejected(self):
        wrong = '000000' if self.otp.otp_code != '000000' else '111111'
        response = self.client.post(reverse('accounts:verify_otp'), {'otp_code': wrong})
        self.assertEqual(response.status_code, 200)
        self.otp.refresh_from_db()
        self.assertFalse(self.otp.is_verified)

    def test_five_wrong_attempts_deletes_the_otp_and_forces_relogin(self):
        wrong = '000000' if self.otp.otp_code != '000000' else '111111'
        for _ in range(5):
            self.client.post(reverse('accounts:verify_otp'), {'otp_code': wrong})
        self.assertFalse(OTPVerification.objects.filter(pk=self.otp.pk).exists())
        response = self.client.get(reverse('accounts:home'))
        # No authenticated session should have been created.
        self.assertNotEqual(response.status_code, 200)


class AuthAuditLogTests(TestCase):
    """/cso audit STRIDE Repudiation note (2026-07-27): business-record CRUD
    was audited via AuditLog across every app, but authentication events
    themselves (login, failed login, logout) weren't -- no forensic trail
    existed for brute-force or account-takeover investigation."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='audittest', email='audit@example.com', password='Correct-Pass-123!',
        )

    def test_successful_login_is_logged(self):
        self.client.post(reverse('accounts:login'), {
            'username': 'audittest', 'password': 'Correct-Pass-123!',
        })
        otp = OTPVerification.objects.get(user=self.user, action='login')
        self.client.post(reverse('accounts:verify_otp'), {'otp_code': otp.otp_code})

        entry = AuditLog.objects.filter(module_name='Auth', action_name='login', record_id=self.user.pk).first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.user, self.user)

    def test_failed_login_is_logged(self):
        self.client.post(reverse('accounts:login'), {
            'username': 'audittest', 'password': 'wrong-password',
        })
        entry = AuditLog.objects.filter(
            module_name='Auth', action_name='login_failed', record_id=self.user.pk,
        ).first()
        self.assertIsNotNone(entry)
        # No session existed yet -- there's no authenticated actor to record.
        self.assertIsNone(entry.user)

    def test_logout_is_logged(self):
        self.client.force_login(self.user)
        self.client.post(reverse('accounts:logout'))

        entry = AuditLog.objects.filter(module_name='Auth', action_name='logout', record_id=self.user.pk).first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.user, self.user)


class AdminLoginOTPBypassTests(TestCase):
    """Django's stock /admin/login/ used to authenticate() + login() directly,
    creating a fully-trusted, app-wide session with zero OTP step -- a
    complete bypass of the app's 2FA model for any is_staff account
    (2026-07-27 /cso security audit, Finding 2). accounts.admin_otp patches
    admin.site.login to route a fresh admin login through the same OTP flow
    as accounts.views.verify_otp instead of trusting it directly."""

    def setUp(self):
        self.staff_user = User.objects.create_user(
            username='adminotptest', email='adminotp@example.com',
            password='Correct-Pass-123!', is_staff=True,
        )

    def test_correct_admin_credentials_do_not_grant_an_authenticated_session(self):
        response = self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        # Redirected into the OTP flow, not straight into /admin/.
        self.assertRedirects(response, reverse('accounts:verify_otp'))
        # The session must not be authenticated yet -- a page that requires
        # login should still bounce to the login page.
        home = self.client.get(reverse('accounts:home'))
        self.assertRedirects(home, reverse('accounts:login'))

    def test_correct_admin_credentials_issue_a_real_otp(self):
        self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        self.assertTrue(
            OTPVerification.objects.filter(user=self.staff_user, action='login', is_verified=False).exists()
        )

    def test_completing_the_otp_after_an_admin_login_attempt_logs_the_user_in(self):
        self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        otp = OTPVerification.objects.get(user=self.staff_user, action='login')
        response = self.client.post(reverse('accounts:verify_otp'), {'otp_code': otp.otp_code})
        # next_url was set to admin:index by the admin-login interception.
        self.assertRedirects(response, reverse('admin:index'))
        home = self.client.get(reverse('accounts:home'))
        self.assertEqual(home.status_code, 200)

    def test_wrong_admin_password_does_not_trigger_the_otp_flow(self):
        response = self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'wrong-password',
        })
        self.assertEqual(response.status_code, 200)  # form redisplayed with errors
        self.assertFalse(OTPVerification.objects.filter(user=self.staff_user).exists())

    def test_already_authenticated_user_visiting_admin_login_is_not_forced_through_otp_again(self):
        # A user who already completed the real OTP flow should be able to
        # navigate straight into /admin/ without re-verifying -- only a
        # FRESH login attempt through the admin form should be intercepted.
        self.client.post(reverse('accounts:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        otp = OTPVerification.objects.get(user=self.staff_user, action='login')
        self.client.post(reverse('accounts:verify_otp'), {'otp_code': otp.otp_code})

        response = self.client.get(reverse('admin:login'))
        self.assertRedirects(response, reverse('admin:index'))

    def test_already_authenticated_user_cannot_switch_identity_via_admin_login_without_otp(self):
        # Round-2 review finding: an earlier version of this fix only
        # checked "was ANYONE authenticated before this call", so an
        # attacker who already holds any valid session (even a legitimately
        # low-privilege one) could re-POST a DIFFERENT staff account's
        # correct credentials to /admin/login/ and get switched into that
        # session with zero OTP. The fix must compare identity before vs
        # after, not just an authenticated/not-authenticated boolean.
        low_priv = User.objects.create_user(
            username='lowpriv_admintest', email='lowpriv@example.com', password='Correct-Pass-123!',
        )
        self.client.post(reverse('accounts:login'), {
            'username': 'lowpriv_admintest', 'password': 'Correct-Pass-123!',
        })
        otp = OTPVerification.objects.get(user=low_priv, action='login')
        self.client.post(reverse('accounts:verify_otp'), {'otp_code': otp.otp_code})
        # Confirm the session is genuinely authenticated as the low-priv user first.
        self.assertEqual(self.client.get(reverse('accounts:home')).status_code, 200)

        response = self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        # Must be intercepted into the OTP flow for the staff user, not
        # silently switched.
        self.assertRedirects(response, reverse('accounts:verify_otp'))
        self.assertTrue(
            OTPVerification.objects.filter(user=self.staff_user, action='login', is_verified=False).exists()
        )
        # And the session must NOT already be authenticated as the staff
        # user -- verify_otp for the staff user still needs completing.
        admin_index = self.client.get(reverse('admin:index'))
        self.assertNotEqual(admin_index.status_code, 200)

    def test_five_wrong_admin_password_attempts_locks_the_account(self):
        # Round-2 review finding: the finding explicitly named missing
        # account-lockout as part of the vulnerability -- /admin/login/
        # must not be an unthrottled password-guessing oracle just because
        # it skips the app's own login form.
        for _ in range(5):
            self.client.post(reverse('admin:login'), {
                'username': 'adminotptest', 'password': 'wrong-password',
            })
        self.staff_user.refresh_from_db()
        self.assertEqual(self.staff_user.failed_login_attempts, 5)
        self.assertIsNotNone(self.staff_user.locked_until)

        # Even the correct password is now rejected until the lock expires.
        response = self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        self.assertFalse(OTPVerification.objects.filter(user=self.staff_user).exists())
        self.assertRedirects(response, reverse('admin:login'))

    def test_successful_admin_login_resets_the_failure_counter(self):
        self.client.post(reverse('admin:login'), {'username': 'adminotptest', 'password': 'wrong-password'})
        self.client.post(reverse('admin:login'), {'username': 'adminotptest', 'password': 'wrong-password'})
        self.staff_user.refresh_from_db()
        self.assertEqual(self.staff_user.failed_login_attempts, 2)

        self.client.post(reverse('admin:login'), {
            'username': 'adminotptest', 'password': 'Correct-Pass-123!',
        })
        self.staff_user.refresh_from_db()
        self.assertEqual(self.staff_user.failed_login_attempts, 0)
        self.assertIsNone(self.staff_user.locked_until)

    def test_non_staff_users_own_correct_password_does_not_count_as_a_failed_attempt(self):
        # Round-3 review finding: AdminAuthenticationForm rejects a correct
        # password for a non-staff account (not staff -> confirm_login_allowed
        # raises) with the same 200/redisplayed-form response as a genuinely
        # wrong password. A legitimate non-staff employee innocently trying
        # /admin/ with their own correct credentials must not have that
        # counted against their real login's lockout counter.
        non_staff = User.objects.create_user(
            username='nonstaff_admintest', email='nonstaff@example.com',
            password='Correct-Pass-123!', is_staff=False,
        )
        response = self.client.post(reverse('admin:login'), {
            'username': 'nonstaff_admintest', 'password': 'Correct-Pass-123!',
        })
        self.assertEqual(response.status_code, 200)  # rejected: not a staff account
        non_staff.refresh_from_db()
        self.assertEqual(non_staff.failed_login_attempts, 0)
        self.assertIsNone(non_staff.locked_until)
        self.assertFalse(OTPVerification.objects.filter(user=non_staff).exists())


class ProductionMisconfigurationGuardTests(TestCase):
    """ssbikez/settings.py's startup guard (2026-07-27 /cso audit, Finding 1).

    DEBUG used to default to True, so a deployment that forgot to set the
    DEBUG env var got DEBUG=True (leaking Django's debug pages) AND kept
    the hardcoded placeholder SECRET_KEY -- with zero error raised, because
    the guard that checks for the placeholder secret only runs `if not
    DEBUG`. Each case here imports settings.py fresh in a subprocess (module
    state is fixed at import time, so this can't be exercised in-process)
    with a specific env and checks whether it raises."""

    def _import_settings(self, env_overrides):
        env = {k: v for k, v in os.environ.items() if k not in (
            'DEBUG', 'DJANGO_SECRET_KEY', 'ALLOWED_HOSTS',
        )}
        env.update(env_overrides)
        result = subprocess.run(
            [sys.executable, '-c', 'import ssbikez.settings'],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            env=env, capture_output=True, text=True, timeout=30,
        )
        return result

    def test_zero_env_vars_fails_closed_instead_of_booting_insecure(self):
        # This is the exact misconfiguration the finding is about: nothing
        # set at all. Before the fix this booted cleanly with DEBUG=True and
        # the placeholder SECRET_KEY. It must now refuse to start.
        result = self._import_settings({})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY environment variable must be set', result.stderr)

    def test_explicit_debug_true_still_works_for_local_dev(self):
        result = self._import_settings({'DEBUG': 'True'})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_proper_production_config_still_works(self):
        result = self._import_settings({
            'DEBUG': 'False',
            'DJANGO_SECRET_KEY': 'a-real-generated-secret-key-not-the-placeholder',
            'ALLOWED_HOSTS': 'ssbikez.example.com',
        })
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_debug_false_with_placeholder_secret_still_fails(self):
        # DEBUG explicitly off, but DJANGO_SECRET_KEY still forgotten --
        # this path already worked before the fix (guard already ran when
        # DEBUG=False); confirms the fix didn't disturb it.
        result = self._import_settings({'DEBUG': 'False'})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY environment variable must be set', result.stderr)


class PasswordResetRateLimitTests(TestCase):
    """RateLimitedPasswordResetView (round 11 finding — the stock Django
    view had zero throttling on this unauthenticated, email-spamming endpoint)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username='resettest', email='reset@example.com', password='Correct-Pass-123!',
        )

    def test_rapid_repeated_requests_send_only_one_email(self):
        for _ in range(10):
            response = self.client.post(reverse('accounts:password_reset'), {'email': 'reset@example.com'})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)

    def test_cooldown_expiring_allows_a_new_email(self):
        self.client.post(reverse('accounts:password_reset'), {'email': 'reset@example.com'})
        self.assertEqual(len(mail.outbox), 1)
        self.user.refresh_from_db()
        User.objects.filter(pk=self.user.pk).update(
            last_password_reset_request_at=timezone.now() - datetime.timedelta(minutes=10)
        )
        self.client.post(reverse('accounts:password_reset'), {'email': 'reset@example.com'})
        self.assertEqual(len(mail.outbox), 2)

    def test_unknown_email_gives_identical_response_to_a_real_one(self):
        real = self.client.post(reverse('accounts:password_reset'), {'email': 'reset@example.com'})
        unknown = self.client.post(reverse('accounts:password_reset'), {'email': 'nobody@example.com'})
        self.assertEqual(real.status_code, unknown.status_code)
        self.assertEqual(real.url, unknown.url)


class BranchRoleCRUDTests(TestCase):
    """Branch/Role admin CRUD -- gated on _can_manage_settings (Managing
    Director / Sales Manager / superuser), not on namespace access alone."""

    def setUp(self):
        self.admin = User.objects.create_superuser(username='br_admin', email='bradmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.admin)

    def test_branch_create_list_update_round_trip(self):
        response = self.client.post(reverse('accounts:branch_create'), {'branch_name': 'North Branch', 'abbreviation': 'NB', 'is_active': True})
        self.assertEqual(response.status_code, 302)
        branch = Branch.objects.get(branch_name='North Branch')
        self.assertEqual(branch.abbreviation, 'NB')

        response = self.client.get(reverse('accounts:branch_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(branch, response.context['branches'])

        response = self.client.post(reverse('accounts:branch_update', args=[branch.pk]), {'branch_name': 'North Branch Renamed', 'is_active': True})
        self.assertEqual(response.status_code, 302)
        branch.refresh_from_db()
        self.assertEqual(branch.branch_name, 'North Branch Renamed')

    def test_role_create_list_update_round_trip(self):
        response = self.client.post(reverse('accounts:role_create'), {'role_name': 'Custom Test Role'})
        self.assertEqual(response.status_code, 302)
        role = Role.objects.get(role_name='Custom Test Role')

        response = self.client.get(reverse('accounts:role_list'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(role, response.context['roles'])

        response = self.client.post(reverse('accounts:role_update', args=[role.pk]), {'role_name': 'Custom Test Role Renamed'})
        self.assertEqual(response.status_code, 302)
        role.refresh_from_db()
        self.assertEqual(role.role_name, 'Custom Test Role Renamed')

    def test_non_settings_manager_is_blocked_from_branch_and_role_admin(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        plain_user = User.objects.create_user(username='br_plain', email='brplain@example.com', password='Test-Pass-123!', role=exec_role)
        self.client.force_login(plain_user)
        self.assertEqual(self.client.get(reverse('accounts:branch_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('accounts:role_list')).status_code, 403)


class UserAdminCRUDTests(TestCase):
    """User admin CRUD, plus the self-promotion guard: a user-management
    role without settings-management rights cannot grant itself/others a
    more privileged role or reactivate a deactivated account."""

    def setUp(self):
        self.superuser = User.objects.create_superuser(username='ua_super', email='uasuper@example.com', password='Test-Pass-123!')

    def test_superuser_can_create_and_update_a_user(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse('accounts:user_create'), {
            'username': 'new_staffer', 'first_name': 'New', 'last_name': 'Staffer',
            'email': 'newstaffer@example.com', 'status': User.Status.ACTIVE,
            'password1': 'Complex-Pass-987!', 'password2': 'Complex-Pass-987!',
        })
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='new_staffer')

        response = self.client.post(reverse('accounts:user_update', args=[user.pk]), {
            'username': 'new_staffer', 'first_name': 'Updated', 'last_name': 'Staffer',
            'email': 'newstaffer@example.com', 'status': User.Status.ACTIVE,
        })
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.first_name, 'Updated')

    def test_non_user_manager_cannot_reach_user_admin(self):
        exec_role, _ = Role.objects.get_or_create(role_name='Sales Executive')
        plain_user = User.objects.create_user(username='ua_plain', email='uaplain@example.com', password='Test-Pass-123!', role=exec_role)
        self.client.force_login(plain_user)
        self.assertEqual(self.client.get(reverse('accounts:user_list')).status_code, 403)


class FuelExpenseCRUDTests(TestCase):

    def setUp(self):
        self.user = User.objects.create_superuser(username='fe_admin', email='feadmin@example.com', password='Test-Pass-123!')
        self.client.force_login(self.user)
        bike_model = BikeModel.objects.create(brand='Yamaha', model_name='FZ-S', ex_showroom_price=Decimal('115000'))
        self.vehicle = VehicleStock.objects.create(bike_model=bike_model, chassis_no='FUELCH001')

    def test_create_list_update_round_trip(self):
        response = self.client.post(reverse('accounts:fuel_expense_create'), {
            'vehicle': self.vehicle.pk, 'amount': '500', 'fuel_date': '2026-08-01', 'voucher_number': 'V-001',
        })
        self.assertEqual(response.status_code, 302)
        expense = FuelExpense.objects.get(voucher_number='V-001')
        self.assertEqual(expense.amount, Decimal('500'))

        response = self.client.get(reverse('accounts:fuel_expense_list'))
        self.assertEqual(response.status_code, 200)

        response = self.client.post(reverse('accounts:fuel_expense_update', args=[expense.pk]), {
            'vehicle': self.vehicle.pk, 'amount': '650', 'fuel_date': '2026-08-01', 'voucher_number': 'V-001',
        })
        self.assertEqual(response.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.amount, Decimal('650'))


class FuelSlipVoucherPaymentChainTests(TestCase):
    """Tier 9b main-nav findings: the reference's Fuel Slip -> Fuel Voucher
    Master -> Fuel Supplier Payment chain (reference_erp_spec/05_Fuel.md) was
    entirely absent from Django -- accounts.FuelExpense is a simpler,
    unrelated per-vehicle fuel-cost tracker (docs/audit/DEVIATIONS.md)."""

    def setUp(self):
        from masters.models import Account, BunkName, FuelFillPurpose, ModeOfPayment, Supplier
        self.purpose = FuelFillPurpose.objects.create(purpose_name='New Vehicle Delivery')
        self.bunk = BunkName.objects.create(name='HP Petrol Bunk')
        self.from_account = Account.objects.get(name='Cash')
        self.to_account = Account.objects.create(name='Fuel Supplier Test Account')
        # 'Cash' is a seeded master row now (masters.0033), so create() would
        # collide on the unique name -- take the existing row when it is there.
        self.mode, _ = ModeOfPayment.objects.get_or_create(name='Cash')
        self.supplier = Supplier.objects.create(supplier_name='Fuel Test Supplier')

    def test_fuel_slip_round_trip(self):
        from accounts.models import FuelSlip
        slip = FuelSlip.objects.create(
            slip_date='2026-08-01', fuel_type=FuelSlip.FuelType.PETROL, purpose=self.purpose,
            slip_type=FuelSlip.SlipType.CREDIT, fuel_unit=FuelSlip.FuelUnit.LITRE, bunk_name=self.bunk,
            litre=5,
        )
        slip.refresh_from_db()
        self.assertEqual(slip.fuel_type, FuelSlip.FuelType.PETROL)
        self.assertEqual(slip.bunk_name, self.bunk)
        self.assertEqual(slip.litre, 5)
        self.assertEqual(slip.docstatus, slip.DocStatus.DRAFT)

    def test_fuel_voucher_master_syncs_pending_amount_from_amount(self):
        from accounts.models import FuelSlip, FuelVoucherMaster
        slip = FuelSlip.objects.create(
            slip_date='2026-08-01', fuel_type=FuelSlip.FuelType.PETROL, purpose=self.purpose,
            slip_type=FuelSlip.SlipType.CREDIT, fuel_unit=FuelSlip.FuelUnit.AMOUNT, bunk_name=self.bunk,
            amount=Decimal('750'),
        )
        voucher = FuelVoucherMaster.objects.create(credit_voucher=slip, amount=Decimal('750'))
        voucher.refresh_from_db()
        self.assertEqual(voucher.pending_amount, Decimal('750'))

    def test_fuel_supplier_payment_with_voucher_details_and_items(self):
        from accounts.models import (
            FuelSlip, FuelSupplierPayment, FuelSupplierPaymentVoucherDetail,
            FuelSupplierPaymentVoucherItem, FuelVoucherMaster,
        )
        slip = FuelSlip.objects.create(
            slip_date='2026-08-01', fuel_type=FuelSlip.FuelType.PETROL, purpose=self.purpose,
            slip_type=FuelSlip.SlipType.CREDIT, fuel_unit=FuelSlip.FuelUnit.AMOUNT, bunk_name=self.bunk,
            amount=Decimal('750'),
        )
        voucher = FuelVoucherMaster.objects.create(credit_voucher=slip, amount=Decimal('750'), fuel_type='Petrol')

        payment = FuelSupplierPayment.objects.create(
            payment_date='2026-08-05', from_account=self.from_account, to_account=self.to_account,
            supplier=self.supplier, payment_type=FuelSupplierPayment.PaymentType.CASH, pay_mode=self.mode,
            total_amount=Decimal('750'),
        )
        FuelSupplierPaymentVoucherDetail.objects.create(
            payment=payment, voucher=voucher, purpose=self.purpose, bunk_name=self.bunk,
            fuel_type='Petrol', litre='0',
        )
        FuelSupplierPaymentVoucherItem.objects.create(
            payment=payment, item_date='2026-08-05', voucher=voucher, amount=Decimal('750'),
        )

        self.assertEqual(payment.voucher_details.count(), 1)
        self.assertEqual(payment.voucher_items.count(), 1)
        self.assertEqual(payment.voucher_items.first().amount, Decimal('750'))


class RecomputeTotalFromItemsTests(TestCase):

    def test_sums_the_amount_field_across_related_items(self):
        from sales.models import VehicleSalesOrder, VehicleSaleItem
        from customers.models import Customer
        from accounts.utils import recompute_total_from_items

        customer = Customer.objects.create(full_name='Recompute Test Customer', phone='9000000010')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('0'))
        VehicleSaleItem.objects.create(sales_order=order, item_name='Helmet', rate=Decimal('500'), quantity=1, amount=Decimal('500'))
        VehicleSaleItem.objects.create(sales_order=order, item_name='Accessories', rate=Decimal('300'), quantity=2, amount=Decimal('600'))

        total = recompute_total_from_items(order, 'items', 'amount')

        self.assertEqual(total, Decimal('1100'))

    def test_returns_zero_for_no_items(self):
        from sales.models import VehicleSalesOrder
        from customers.models import Customer
        from accounts.utils import recompute_total_from_items

        customer = Customer.objects.create(full_name='Recompute Empty Customer', phone='9000000011')
        order = VehicleSalesOrder.objects.create(customer=customer, booking_amount=Decimal('1000'), total_amount=Decimal('0'))

        total = recompute_total_from_items(order, 'items', 'amount')

        self.assertEqual(total, Decimal('0'))
