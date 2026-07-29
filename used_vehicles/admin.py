from django.contrib import admin

from .models import VehicleTransferMaster


@admin.register(VehicleTransferMaster)
class VehicleTransferMasterAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'registration_number', 'transfer_to', 'date', 'docstatus')
    list_filter = ('transfer_to', 'docstatus')
