"""Derive the document chains from the actual foreign keys.

A flow diagram drawn from memory is the sort of thing that produces another
review round. Each arrow below is a real ForeignKey/OneToOne between two
lifecycle documents, read out of the models.
"""
import ast
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())

APPS = ['accounts', 'billing', 'customers', 'customer_vehicles', 'masters',
        'rto', 'sales', 'service', 'spares', 'used_vehicles', 'vas']

# The documents worth showing in a flow: anything the client's list names, plus
# the lifecycle documents they hang off.
INTEREST = {
    'SalesEnquiry', 'SalesAppointment', 'VehicleSalesOrder', 'VehicleAllotment',
    'VehicleFittings', 'AdditionalVehicleFitting', 'VehicleDelivery', 'Invoice',
    'Payment', 'FinanceLoan', 'SalesFinanceEntry', 'SalesInvoiceReturn',
    'ExchangeVehicle', 'ExchangeVehicleDealer', 'DealerRCHandOver',
    'RTORegistration', 'Form20Creation', 'RegistrationNoCreation',
    'RegpayCreation', 'RTOIncome', 'RTOPayment', 'NumberOrderEntryCreation',
    'NumberReceiptEntryCreation', 'NumberPlateIssue', 'RCBookCreation',
    'RCBookIssue', 'RCHandOver',
    'ServiceEnquiry', 'ServiceAppointment', 'JobCard', 'ServiceInvoice',
    'OutworkEntryIssue', 'OutworkEntryReturn', 'WarrantyClaim',
    'InsuranceEstimation', 'InsuranceClaim', 'InspayCreation', 'ServiceFeedback',
    'JobCardRevisit',
    'RequestSupplierQuote', 'SupplierQuote', 'PurchaseOrder', 'PurchaseInvoice',
    'CounterSale', 'CounterSaleReturn', 'SparesIssueAlteration', 'StockLedger',
    'ServiceSparesIssueReturn', 'SparesMRPPriceRevision',
    'FuelSlip', 'FuelVoucherMaster', 'FuelSupplierPayment',
    'UsedVehiclePurchaseOrder', 'UsedVehiclePurchaseReceipt',
    'UsedVehiclePurchaseInvoice', 'UsedVehicleSale', 'UsedVehicleDelivery',
    'UsedVehicleInvoice', 'UsedVehicleRegisterNo', 'UsedVehicleFinanceLoan',
    'RSACreation', 'AMC', 'ProtectionPlusPackage', 'VASSupplierInvoice',
}

edges = []
for app in APPS:
    src = pathlib.Path(app, 'models.py').read_text(encoding='utf-8')
    tree = ast.parse(src)
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name not in INTEREST:
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign):
                continue
            code = ast.unparse(stmt)
            if 'ForeignKey' not in code and 'OneToOneField' not in code:
                continue
            field = ast.unparse(stmt.targets[0])
            # target is the first positional arg
            try:
                call = stmt.value
                target = ast.unparse(call.args[0]).strip("'\"")
            except Exception:                              # noqa: BLE001
                continue
            target_cls = target.split('.')[-1]
            if target_cls in INTEREST and target_cls != node.name:
                edges.append((target_cls, node.name, field))

seen = set()
print('DOCUMENT CHAIN  (source -> document that references it, via field)')
for a, b, f in edges:
    key = (a, b)
    if key in seen:
        continue
    seen.add(key)
    print(f'   {a:32s} -> {b:32s} ({f})')
print(f'\n{len(seen)} distinct links between lifecycle documents')
