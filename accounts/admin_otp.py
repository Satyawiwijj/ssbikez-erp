"""
Wraps django.contrib.admin.sites.AdminSite.login so a successful admin login
is routed into the app's own OTP flow (accounts.views.verify_otp) instead of
creating a fully-trusted session directly, and so repeated wrong-password
attempts lock the account the same way accounts.views.login_view does.

Without this, Django's stock /admin/login/ lets anyone with valid
credentials for an is_staff account get a fully-authenticated, app-wide
session (the session cookie isn't scoped to /admin/) with zero OTP step and
no account-lockout throttling -- a complete bypass of the app's stated 2FA
model ("Every user -- including superusers -- must verify an emailed OTP
before a session is created", accounts/views.py) and an unthrottled
password-guessing oracle. Found in the 2026-07-27 /cso security audit
(Finding 2). Attached to the live admin.site singleton in
AccountsConfig.ready(), not registered as a separate AdminSite instance, so
every existing ModelAdmin registration keeps working unchanged.

INVARIANT: OTP is required whenever the authenticated identity CHANGES
during this call -- comparing the user pk before and after, not just
checking "was anyone logged in before". An earlier version of this fix only
checked the latter and had a live bypass: an attacker who already holds any
authenticated session (even a low-privilege one obtained legitimately) could
re-POST a *different*, staff account's correct credentials to /admin/login/
and get switched into that session with zero OTP, because "someone was
already authenticated" was true before the call started even though the
identity itself hadn't been verified. Comparing pk-before vs pk-after closes
that: re-authenticating as the SAME already-verified user (e.g. the stock
GET-while-already-authenticated redirect, or an unusual repeat self-login)
is a no-op and must not force OTP again; authenticating as ANY different pk
always must.

INVARIANT: a failed login attempt is only ever recorded when the submitted
username+password were actually WRONG (checked directly via authenticate()),
never merely because Django's admin form rejected the submission for some
other reason (e.g. correct password but not is_staff, which also
re-renders the form with a 200 -- indistinguishable from a wrong password
by HTTP status alone). Recording that as a failure would let a legitimate
non-staff employee accidentally lock themselves out of the real app just by
trying /admin/ with their own correct credentials.
"""
from django.contrib import messages
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import authenticate
from django.contrib.auth import logout as django_logout
from django.shortcuts import redirect
from django.utils import timezone

from accounts.models import OTPVerification, User


def otp_enforced_admin_login(self, request, extra_context=None):
    pre_user_id = request.user.pk if request.user.is_authenticated else None

    submitted_username = ''
    credentials_were_valid = None
    if request.method == 'POST':
        submitted_username = (request.POST.get('username') or '').strip()
        target_user = User.objects.filter(username=submitted_username).first() if submitted_username else None
        if target_user and target_user.locked_until and target_user.locked_until > timezone.now():
            messages.error(request, 'Too many failed login attempts. Please try again in a few minutes.')
            return redirect('admin:login')
        if submitted_username:
            # Checked independently of whatever AdminSite.login() /
            # AdminAuthenticationForm decides, and BEFORE it runs: that form
            # also rejects a correct password for a non-staff account (its
            # confirm_login_allowed() raises after authenticate() already
            # succeeded), which looks identical to a wrong password from the
            # outside (form redisplayed, 200) but must never count as a
            # failed login attempt -- a legitimate non-staff employee could
            # otherwise lock themselves out of the real app by innocently
            # trying /admin/ with their own correct credentials. Read-only,
            # no session side effects; Django's own form re-checks
            # credentials itself when it runs next.
            credentials_were_valid = authenticate(
                request, username=submitted_username, password=request.POST.get('password', '')
            ) is not None

    response = AdminSite.login(self, request, extra_context)

    if request.method == 'POST' and submitted_username and credentials_were_valid is False:
        from accounts.views import record_failed_login_and_maybe_lock
        record_failed_login_and_maybe_lock(submitted_username)

    post_user_id = request.user.pk if request.user.is_authenticated else None
    if post_user_id is None or post_user_id == pre_user_id:
        return response

    # A NEW identity was authenticated during this exact call -- whether the
    # session was previously anonymous or belonged to a different user --
    # route it through the app's OTP flow instead of trusting it directly.
    user = request.user
    from accounts.views import reset_login_lockout
    reset_login_lockout(user)
    django_logout(request)

    OTPVerification.objects.filter(user=user, action='login').delete()
    otp = OTPVerification(user=user, action='login')
    email_sent = otp.generate_otp()
    if not email_sent:
        # Fail closed, matching accounts.views.login_view's own behaviour.
        otp.delete()
        messages.error(
            request,
            'Could not send the OTP email. Please contact the system '
            'administrator to fix email delivery before logging in.'
        )
        return redirect('accounts:login')

    request.session['pre_otp_user_id'] = user.pk
    request.session['next_url'] = 'admin:index'
    request.session.pop('otp_attempts', None)
    return redirect('accounts:verify_otp')
