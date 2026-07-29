from django.contrib import admin
from .models import (SparesCategory, Supplier, Warehouse, Rack, Bin, VehicleType, NormalHelmetMaster,
                      ServiceTypeMaster, ServiceFeedbackQuestion, Account, ModeOfPayment,
                      BankDraftType, ChargesIndirectIncome, ChasisNoDigitMaster, DateMaster,
                      EnquiryStatusMaster, Form20DigitMaster, FreightTaxPercentage, GroupCreationMaster,
                      InsPayBaseAmount, InsuranceTax, LedgerNameList, ModelType, ModelSeriesGenerateForm,
                      PostPaidInsuranceSupplierLimit, Relation, SalesVehicleChargesSetting,
                      SparesPurchaseOrderQtyDays, StockAgeingMaster, TCSPercentage, VoucherTypeMaster,
                      StockLiquidationPlan, FinanceCompany, DeliveryNoteFeedbackQuestion,
                      AllChasisNoList, DiscountPriceMaster, DiscountItemPrice,
                      DealerPriceMaster, DealerPriceCreation, DealerPriceCreationFieldsStatus,
                      DealerMotorCycleSpares, DealerPremiumScooterSpares, DealerScooterSpares,
                      DealerPriceChildDatas, OutworkEntryIssueMaster,
                      SalesEnquiryFeedbackDays, ServiceEnquiryFormCreateBeforeDays,
                      ServiceEnquiryStatusMaster, SalesFeedbackQuestionMaster, MaterialTransferDetail,
                      OpeningStockVehicleChild, VehicleNumberChild, SupplierNamesChild,
                      WorkshopVoucherCreation, JobCardPreServiceTopic,
                      UsedVehicleJobCardPreServiceTopic, JobCardParentCondition, FuelFillPurpose)

# Tier 9 simple settings/masters -- registered generically, no custom list views needed
for _model in (BankDraftType, ChargesIndirectIncome, ChasisNoDigitMaster, DateMaster,
               EnquiryStatusMaster, Form20DigitMaster, FreightTaxPercentage, GroupCreationMaster,
               InsPayBaseAmount, InsuranceTax, LedgerNameList, ModelType, ModelSeriesGenerateForm,
               PostPaidInsuranceSupplierLimit, Relation, SalesVehicleChargesSetting,
               SparesPurchaseOrderQtyDays, StockAgeingMaster, TCSPercentage, VoucherTypeMaster,
               StockLiquidationPlan, DeliveryNoteFeedbackQuestion, AllChasisNoList,
               DiscountPriceMaster, DiscountItemPrice, DealerPriceMaster, DealerPriceCreation,
               DealerPriceCreationFieldsStatus, DealerMotorCycleSpares, DealerPremiumScooterSpares,
               DealerScooterSpares, DealerPriceChildDatas, OutworkEntryIssueMaster,
               SalesEnquiryFeedbackDays, ServiceEnquiryFormCreateBeforeDays,
               ServiceEnquiryStatusMaster, SalesFeedbackQuestionMaster, MaterialTransferDetail,
               OpeningStockVehicleChild, VehicleNumberChild, SupplierNamesChild,
               WorkshopVoucherCreation, JobCardPreServiceTopic,
               UsedVehicleJobCardPreServiceTopic, JobCardParentCondition, FuelFillPurpose):
    admin.site.register(_model)


@admin.register(FinanceCompany)
class FinanceCompanyAdmin(admin.ModelAdmin):
    list_display = ['name', 'city', 'state', 'phone_number', 'is_active']
    list_filter = ['is_active', 'state']
    search_fields = ['name', 'phone_number']


@admin.register(SparesCategory)
class SparesCategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'created_at']
    search_fields = ['name']


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ['supplier_name', 'contact_person', 'phone', 'city', 'is_active']
    list_filter = ['is_active', 'state']
    search_fields = ['supplier_name', 'phone', 'gstin']


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ['name', 'warehouse_type', 'city', 'is_active']
    list_filter = ['warehouse_type', 'is_active']


@admin.register(Rack)
class RackAdmin(admin.ModelAdmin):
    list_display = ['name', 'warehouse']
    list_filter = ['warehouse']


@admin.register(Bin)
class BinAdmin(admin.ModelAdmin):
    list_display = ['name', 'rack']
    list_filter = ['rack__warehouse']


@admin.register(VehicleType)
class VehicleTypeAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active']
    search_fields = ['name']


@admin.register(NormalHelmetMaster)
class NormalHelmetMasterAdmin(admin.ModelAdmin):
    list_display = ['helmet_code', 'helmet_name', 'vehicle_category', 'part_number', 'gst_percent', 'disabled']
    list_filter = ['disabled', 'vehicle_category']
    search_fields = ['helmet_code', 'helmet_name', 'part_number']


@admin.register(ServiceTypeMaster)
class ServiceTypeMasterAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active']
    search_fields = ['name']


@admin.register(ServiceFeedbackQuestion)
class ServiceFeedbackQuestionAdmin(admin.ModelAdmin):
    list_display = ['question_text', 'question_type', 'display_order', 'is_active']
    list_filter = ['question_type', 'is_active']
    search_fields = ['question_text']


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ['name', 'account_type', 'is_active']
    list_filter = ['account_type', 'is_active']
    search_fields = ['name']


@admin.register(ModeOfPayment)
class ModeOfPaymentAdmin(admin.ModelAdmin):
    list_display = ['name', 'is_active']
    search_fields = ['name']
