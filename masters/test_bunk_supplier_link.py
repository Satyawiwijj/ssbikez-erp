"""A fuel bunk must be billable.

Reference: Bunk Name.before_save calls `bunk_supplier_create` / `add_new_supplier`,
which give a fuel bunk its Supplier record so it can be paid.

masters.BunkName and masters.Supplier were separate tables with nothing joining
them: FuelSlip.bunk_name points at one, FuelSupplierPayment.supplier at the
other. Both halves worked and neither met the other, so nothing could reconcile
what was drawn from a bunk against what was paid to it -- which is the entire
question the fuel module exists to answer.

Recorded as a DEVIATION row (Bunk Name :: before_save) and in DEVIATIONS.md as
"Fuel bunks and suppliers are separate, unlinked tables".
"""
from django.test import TestCase

from masters.models import BunkName, Supplier


class BunkSupplierLinkTests(TestCase):
    def test_creating_a_bunk_gives_it_a_supplier(self):
        bunk = BunkName.objects.create(name='Link Highway Bunk')
        self.assertIsNotNone(bunk.supplier)
        self.assertEqual(bunk.supplier.supplier_name, 'Link Highway Bunk')

    def test_an_existing_supplier_of_the_same_name_is_reused(self):
        """A bunk that is already set up as a supplier must not become a second
        one -- two supplier records for one bunk splits its payment history."""
        existing = Supplier.objects.create(supplier_name='Reuse Bunk')
        bunk = BunkName.objects.create(name='Reuse Bunk')
        self.assertEqual(bunk.supplier, existing)
        self.assertEqual(Supplier.objects.filter(supplier_name='Reuse Bunk').count(), 1)

    def test_an_explicitly_chosen_supplier_is_left_alone(self):
        """A bunk billed through a parent company is a real arrangement."""
        parent = Supplier.objects.create(supplier_name='Parent Fuels Ltd')
        bunk = BunkName.objects.create(name='Franchise Bunk', supplier=parent)
        self.assertEqual(bunk.supplier, parent)
        self.assertFalse(Supplier.objects.filter(supplier_name='Franchise Bunk').exists())

    def test_renaming_a_bunk_does_not_rename_or_relink_its_supplier(self):
        """The supplier carries payment history and possibly a GSTIN. Renaming
        the bunk must not silently move that to a different party."""
        bunk = BunkName.objects.create(name='Original Bunk')
        supplier = bunk.supplier
        bunk.name = 'Renamed Bunk'
        bunk.save()
        bunk.refresh_from_db()
        self.assertEqual(bunk.supplier, supplier)
        self.assertEqual(supplier.supplier_name, 'Original Bunk')

    def test_the_two_halves_of_the_fuel_module_now_meet(self):
        """The point of the link: a slip drawn from a bunk and a payment made to
        a supplier can be reconciled, because they name the same party."""
        bunk = BunkName.objects.create(name='Reconcile Bunk')
        self.assertEqual(bunk.supplier.bunks.get(), bunk)

    def test_duplicate_supplier_names_do_not_crash_the_bunk_form(self):
        """Supplier.supplier_name is not unique. get_or_create raised
        MultipleObjectsReturned -- a 500 on the create form -- as soon as two
        suppliers shared a name, which the form-submit smoke test caught."""
        first = Supplier.objects.create(supplier_name='Twice Named Fuels')
        Supplier.objects.create(supplier_name='Twice Named Fuels')
        bunk = BunkName.objects.create(name='Twice Named Fuels')
        self.assertEqual(bunk.supplier, first, 'the oldest match should be reused')
