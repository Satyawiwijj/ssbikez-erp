from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/',              views.login_view,   name='login'),
    path('logout/',             views.logout_view,  name='logout'),
    path('verify-otp/',         views.verify_otp,   name='verify_otp'),
    path('dashboard/',          views.dashboard,    name='dashboard'),

    path('users/',               views.user_list,    name='user_list'),
    path('users/create/',        views.user_create,  name='user_create'),
    path('users/<int:pk>/edit/', views.user_update,  name='user_update'),

    path('branches/',                    views.branch_list,   name='branch_list'),
    path('branches/create/',             views.branch_create, name='branch_create'),
    path('branches/<int:pk>/edit/',      views.branch_update, name='branch_update'),

    path('home/',                views.home,         name='home'),
    path('roles/',               views.role_list,   name='role_list'),
    path('roles/create/',        views.role_create, name='role_create'),
    path('roles/<int:pk>/edit/', views.role_update, name='role_update'),

    path('module-access/',               views.module_access_list, name='module_access_list'),
    path('module-access/<int:role_pk>/', views.module_access_edit, name='module_access_edit'),

    path('fuel-expenses/',               views.fuel_expense_list,   name='fuel_expense_list'),
    path('fuel-expenses/create/',        views.fuel_expense_create, name='fuel_expense_create'),
    path('fuel-expenses/<int:pk>/edit/', views.fuel_expense_update, name='fuel_expense_update'),

    # Profile
    path('profile/',      views.profile_view,   name='profile'),
    path('profile/edit/', views.profile_update, name='profile_update'),

    # Global search
    path('search/', views.global_search, name='search'),

    # Password change (requires login)
    path('password/change/', views.password_change, name='password_change'),
    path('password-change/', views.password_change),  # alias

    # Password reset (no login required)
    path('password-reset/', views.RateLimitedPasswordResetView.as_view(
        template_name='accounts/password_reset.html',
        email_template_name='accounts/password_reset_email.html',
        subject_template_name='accounts/password_reset_subject.txt',
        success_url='/accounts/password/reset/done/',
    )),  # alias
    path('password/reset/', views.RateLimitedPasswordResetView.as_view(
        template_name='accounts/password_reset.html',
        email_template_name='accounts/password_reset_email.html',
        subject_template_name='accounts/password_reset_subject.txt',
        success_url='/accounts/password/reset/done/',
    ), name='password_reset'),
    path('password/reset/done/', auth_views.PasswordResetDoneView.as_view(
        template_name='accounts/password_reset_done.html',
    ), name='password_reset_done'),
    path('password/reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(
        template_name='accounts/password_reset_confirm.html',
        success_url='/accounts/password/reset/complete/',
    ), name='password_reset_confirm'),
    path('password/reset/complete/', auth_views.PasswordResetCompleteView.as_view(
        template_name='accounts/password_reset_complete.html',
    ), name='password_reset_complete'),

    # Reports
    path('reports/sales/',   views.sales_report,   name='sales_report'),
    path('reports/spares/',  views.spares_report,  name='spares_report'),
    path('reports/service/', views.service_report, name='service_report'),

    # Insurance Expiry
    path('insurance-expiry/', views.insurance_expiry_list, name='insurance_expiry_list'),

    # Company Settings
    path('settings/', views.company_settings, name='company_settings'),

    # Phase 8d — Discount Percentage Master & Ledger Creation Date Master
    path('admin-settings/', views.admin_settings, name='admin_settings'),

    # Notifications
    path('notifications/',       views.notification_list,  name='notification_list'),
    path('notifications/count/', views.notification_count, name='notification_count'),

    # FEATURE 6 — GST Report
    path('gst-report/',          views.gst_report,         name='gst_report'),

    # Fuel Slip -> Fuel Voucher Master -> Fuel Supplier Payment
    path('fuel-slips/', views.fuel_slip_list, name='fuel_slip_list'),
    path('fuel-slips/create/', views.fuel_slip_create, name='fuel_slip_create'),
    path('fuel-slips/<int:pk>/', views.fuel_slip_detail, name='fuel_slip_detail'),
    path('fuel-slips/<int:pk>/edit/', views.fuel_slip_update, name='fuel_slip_update'),
    path('fuel-slips/<int:pk>/submit/', views.fuel_slip_submit, name='fuel_slip_submit'),
    path('fuel-slips/<int:pk>/cancel/', views.fuel_slip_cancel, name='fuel_slip_cancel'),

    path('fuel-vouchers/', views.fuel_voucher_list, name='fuel_voucher_list'),
    path('fuel-vouchers/create/', views.fuel_voucher_create, name='fuel_voucher_create'),
    path('fuel-vouchers/<int:pk>/', views.fuel_voucher_detail, name='fuel_voucher_detail'),
    path('fuel-vouchers/<int:pk>/edit/', views.fuel_voucher_update, name='fuel_voucher_update'),
    path('fuel-vouchers/<int:pk>/submit/', views.fuel_voucher_submit, name='fuel_voucher_submit'),
    path('fuel-vouchers/<int:pk>/cancel/', views.fuel_voucher_cancel, name='fuel_voucher_cancel'),

    path('fuel-supplier-payments/', views.fuel_supplier_payment_list, name='fuel_supplier_payment_list'),
    path('fuel-supplier-payments/create/', views.fuel_supplier_payment_create, name='fuel_supplier_payment_create'),
    path('fuel-supplier-payments/<int:pk>/', views.fuel_supplier_payment_detail, name='fuel_supplier_payment_detail'),
    path('fuel-supplier-payments/<int:pk>/submit/', views.fuel_supplier_payment_submit, name='fuel_supplier_payment_submit'),
    path('fuel-supplier-payments/<int:pk>/cancel/', views.fuel_supplier_payment_cancel, name='fuel_supplier_payment_cancel'),

    # The seven reports docs/audit/DOCTYPE_SCORECARD.csv scored ABSENT
    path('reports/vehicle-stock-room/',       views.vehicle_stock_room_report,       name='vehicle_stock_room_report'),
    path('reports/atoz-sales/',               views.atoz_sales_report,               name='atoz_sales_report'),
    path('reports/protection-plus-purchase/', views.protection_plus_purchase_report, name='protection_plus_purchase_report'),
    path('reports/amc-purchase/',             views.amc_purchase_report,             name='amc_purchase_report'),
    path('reports/number-plate-issue/',       views.number_plate_issue_report,       name='number_plate_issue_report'),
    path('reports/rto-income/',               views.rto_income_report,               name='rto_income_report'),
    path('reports/dealer-stock/',             views.dealer_stock_report,             name='dealer_stock_report'),
]
