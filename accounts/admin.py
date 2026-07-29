from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (AuditLog, Branch, FuelExpense, FuelSlip, FuelSupplierPayment, FuelVoucherMaster,
                      ModulePermission, Role, User, UserModulePermission)


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display  = ('branch_name', 'phone', 'gstin', 'is_active', 'created_at')
    list_filter   = ('is_active',)
    search_fields = ('branch_name', 'gstin', 'phone')


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display  = ('role_name', 'description', 'created_at')
    search_fields = ('role_name',)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display  = ('first_name', 'last_name', 'email', 'role', 'branch', 'status', 'is_active')
    list_filter   = ('status', 'role', 'branch', 'is_staff')
    search_fields = ('first_name', 'last_name', 'email', 'username')
    ordering      = ('first_name', 'last_name')

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Profile', {'fields': ('role', 'roles', 'branch', 'phone', 'status')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Profile', {'fields': ('role', 'branch', 'phone', 'status')}),
    )
    filter_horizontal = BaseUserAdmin.filter_horizontal + ('roles',)


@admin.register(ModulePermission)
class ModulePermissionAdmin(admin.ModelAdmin):
    list_display   = ('role', 'module', 'can_view', 'can_create', 'can_edit', 'can_delete',
                       'can_submit', 'can_cancel', 'if_owner', 'updated_at')
    list_filter    = ('role', 'module')
    list_editable  = ('can_view', 'can_create', 'can_edit', 'can_delete')


@admin.register(UserModulePermission)
class UserModulePermissionAdmin(admin.ModelAdmin):
    """Reference: User.module_profile/block_modules -- per-user overrides,
    independent of role. A row here takes absolute precedence over the
    user's role-based permissions for that module."""
    list_display   = ('user', 'module', 'can_view', 'can_create', 'can_edit', 'can_delete',
                       'can_submit', 'can_cancel', 'updated_at')
    list_filter    = ('module',)
    search_fields  = ('user__username', 'user__email')
    list_editable  = ('can_view', 'can_create', 'can_edit', 'can_delete')


@admin.register(FuelExpense)
class FuelExpenseAdmin(admin.ModelAdmin):
    list_display  = ('vehicle', 'amount', 'fuel_date', 'voucher_number', 'created_by')
    list_filter   = ('fuel_date',)
    search_fields = ('vehicle__chassis_no', 'voucher_number')
    readonly_fields = ('created_at',)


admin.site.register(FuelSlip)
admin.site.register(FuelVoucherMaster)
admin.site.register(FuelSupplierPayment)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display  = ('user', 'module_name', 'action_name', 'record_id', 'ip_address', 'created_at')
    list_filter   = ('action_name', 'module_name')
    search_fields = ('user__first_name', 'user__last_name', 'module_name', 'ip_address')
    readonly_fields = ('user', 'module_name', 'action_name', 'record_id', 'ip_address', 'created_at')
