from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = 'accounts'

    def ready(self):
        # Admin branding — applied once Django is fully loaded
        from django.contrib import admin
        admin.site.site_header  = 'SSBikez ERP Administration'
        admin.site.site_title   = 'SSBikez ERP'
        admin.site.index_title  = 'Welcome to SSBikez ERP Admin'

        # Route a successful /admin/login/ through the app's own OTP flow —
        # see accounts/admin_otp.py for why. Patched onto the existing
        # global admin.site singleton (not a new AdminSite instance) so
        # every already-registered ModelAdmin keeps working unchanged.
        import types
        from accounts.admin_otp import otp_enforced_admin_login
        admin.site.login = types.MethodType(otp_enforced_admin_login, admin.site)
