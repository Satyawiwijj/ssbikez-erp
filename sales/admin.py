from django.contrib import admin

from .models import (ExchangeVehicle, SalesAppointment, SalesFeedback,
                     SalesEnquiry, VehicleDelivery, VehicleSalesOrder, FittingOutWork, FittingOutWorkItem, ExchangeSales,
                     VehicleFittings, VehicleFittingsItem)

class VehicleFittingsItemInline(admin.TabularInline):
    """Admin is this document's only entry surface. `item` is the FK that makes
    a fitting line move stock -- without the inline it could never be set, and
    the stock movement would be unreachable code."""
    model = VehicleFittingsItem
    extra = 1
    fields = ('item_code', 'item', 'item_name', 'quantity', 'rack', 'bin', 'rate', 'amount', 'uom')
    readonly_fields = ('amount',)


@admin.register(VehicleFittings)
class VehicleFittingsAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'date', 'customer', 'warehouse', 'total_amount',
                    'docstatus', 'stock_posted')
    list_filter = ('docstatus', 'stock_posted')
    inlines = [VehicleFittingsItemInline]


@admin.register(SalesEnquiry)
class SalesEnquiryAdmin(admin.ModelAdmin):
    list_display  = ('customer', 'bike_model', 'sales_executive',
                     'enquiry_source', 'status', 'created_at')
    search_fields = ('customer__full_name', 'customer__phone')
    list_filter   = ('status', 'enquiry_source', 'branch')
    readonly_fields = ('created_at',)


@admin.register(SalesAppointment)
class SalesAppointmentAdmin(admin.ModelAdmin):
    list_display  = ('enquiry', 'appointment_date', 'purpose', 'status')
    list_filter   = ('status', 'purpose')
    readonly_fields = ('created_at',)


@admin.register(SalesFeedback)
class SalesFeedbackAdmin(admin.ModelAdmin):
    list_display  = ('enquiry', 'next_followup_date', 'created_by', 'created_at')
    readonly_fields = ('created_at',)


@admin.register(VehicleSalesOrder)
class VehicleSalesOrderAdmin(admin.ModelAdmin):
    list_display  = ('customer', 'vehicle', 'sales_executive',
                     'total_amount', 'sales_status', 'created_at')
    search_fields = ('customer__full_name', 'customer__phone')
    list_filter   = ('sales_status', 'branch')
    readonly_fields = ('created_at',)


@admin.register(VehicleDelivery)
class VehicleDeliveryAdmin(admin.ModelAdmin):
    list_display  = ('sales_order', 'delivery_date', 'delivered_by')
    list_filter   = ('delivery_date',)
    search_fields = ('sales_order__customer__full_name',)
    readonly_fields = ('created_at',)


@admin.register(ExchangeVehicle)
class ExchangeVehicleAdmin(admin.ModelAdmin):
    list_display  = ('sales_order', 'old_vehicle_model', 'registration_no', 'valuation_amount')
    readonly_fields = ('created_at',)


class FittingOutWorkItemInline(admin.TabularInline):
    """Admin is this document's only entry surface. Without the inline the
    priced line items are unreachable -- the fields would exist and nothing
    could put a value in them."""
    model = FittingOutWorkItem
    extra = 1
    fields = ('item_code', 'item_name', 'qty', 'uom', 'rate', 'amount')
    readonly_fields = ('amount',)


@admin.register(FittingOutWork)
class FittingOutWorkAdmin(admin.ModelAdmin):
    list_display  = ('__str__', 'sales_order', 'outwork_to', 'posting_date', 'expected_in', 'docstatus', 'total_amount')
    list_filter   = ('docstatus',)
    readonly_fields = ('created_at',)
    inlines = [FittingOutWorkItemInline]


@admin.register(ExchangeSales)
class ExchangeSalesAdmin(admin.ModelAdmin):
    list_display  = ('__str__', 'party_name', 'date', 'registration_no')
    readonly_fields = ('created_at',)
