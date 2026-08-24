from django.db import migrations


# The General Ledger's party and voucher-type filters read
# JournalEntry.customer / .supplier / .voucher_type. Auto-posting never
# populated any of them, so both filters returned an empty report against
# real data -- the two filters added for the corrections report looked
# present but matched nothing.
#
# The posting code now sets all three going forward. This backfills the
# entries already on file so the ledger is filterable over its whole
# history rather than only from today.
VOUCHER_TYPES = [
    'Sales Invoice',
    'Purchase Invoice',
    'Payment Entry',
    'Supplier Payment',
    'Journal Entry',
    'Receipt',
    'Credit Note',
    'Debit Note',
]


def backfill(apps, schema_editor):
    JournalEntry = apps.get_model('billing', 'JournalEntry')
    VoucherTypeMaster = apps.get_model('masters', 'VoucherTypeMaster')

    types = {}
    for name in VOUCHER_TYPES:
        types[name], _ = VoucherTypeMaster.objects.get_or_create(type_name=name)

    for entry in JournalEntry.objects.select_related(
        'source_invoice', 'source_payment', 'source_supplier_payment'
    ):
        changed = []

        invoice = entry.source_invoice
        payment = entry.source_payment
        sup_pay = entry.source_supplier_payment

        # Invoice.effective_customer falls back to the sales order's customer
        # when the invoice carries none; historical models are frozen here, so
        # the same fallback is spelled out rather than called.
        customer = None
        if invoice is not None:
            customer = invoice.customer or (
                invoice.sales_order.customer if invoice.sales_order_id else None
            )
        elif payment is not None and payment.invoice_id:
            inv = payment.invoice
            customer = inv.customer or (
                inv.sales_order.customer if inv.sales_order_id else None
            )

        if customer is not None and entry.customer_id is None:
            entry.customer = customer
            changed.append('customer')

        if sup_pay is not None and entry.supplier_id is None:
            entry.supplier = sup_pay.supplier
            changed.append('supplier')

        if entry.voucher_type_id is None:
            if invoice is not None:
                entry.voucher_type = types['Sales Invoice']
            elif payment is not None:
                entry.voucher_type = types['Payment Entry']
            elif sup_pay is not None:
                entry.voucher_type = types['Supplier Payment']
            else:
                entry.voucher_type = types['Journal Entry']
            changed.append('voucher_type')

        if changed:
            entry.save(update_fields=changed)


def noop(apps, schema_editor):
    # Deliberately not reversed: clearing these would put the ledger back to
    # a state where its filters silently match nothing.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0042_invoiceitem_quantity_salesinvoicereturn_and_more'),
        ('masters', '0033_seed_mode_of_payment'),
    ]

    operations = [
        migrations.RunPython(backfill, noop),
    ]
