from django.db import models, transaction
from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import DocStatusMixin


class Customer(models.Model):
    class GSTCategory(models.TextChoices):
        REGISTERED_REGULAR     = 'Registered Regular',     'Registered Regular'
        REGISTERED_COMPOSITION = 'Registered Composition', 'Registered Composition'
        UNREGISTERED           = 'Unregistered',            'Unregistered'
        SEZ                    = 'SEZ',                     'SEZ'
        OVERSEAS               = 'Overseas',                'Overseas'
        DEEMED_EXPORT          = 'Deemed Export',            'Deemed Export'
        UIN_HOLDERS            = 'UIN Holders',              'UIN Holders'
        TAX_DEDUCTOR           = 'Tax Deductor',              'Tax Deductor'
        TAX_COLLECTOR          = 'Tax Collector',             'Tax Collector'
        INPUT_SERVICE_DIST     = 'Input Service Distributor', 'Input Service Distributor'

    full_name    = models.CharField(max_length=200)
    phone        = models.CharField(max_length=15)
    email        = models.EmailField(blank=True, null=True)
    address      = models.TextField(blank=True, null=True)
    # Free-text like the other address fields on this model (and on
    # accounts.CompanySettings.state) -- no State master model in this
    # codebase, so no FK/choices here either. Blank means "unknown" and is
    # treated as intrastate (same state as the company) by billing.split_gst,
    # which keeps every pre-existing Customer row backward compatible.
    state        = models.CharField(max_length=100, blank=True)
    aadhaar_no   = models.CharField(max_length=20, blank=True, null=True)
    pan_no       = models.CharField(max_length=20, blank=True, null=True)
    gst_category = models.CharField(
        max_length=30, choices=GSTCategory.choices, default=GSTCategory.UNREGISTERED
    )
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['full_name']
        verbose_name_plural = 'Customers'

    def __str__(self):
        return f"{self.full_name} ({self.phone})"


class BikeModel(models.Model):
    class FuelType(models.TextChoices):
        PETROL   = 'petrol',   'Petrol'
        ELECTRIC = 'electric', 'Electric'
        HYBRID   = 'hybrid',   'Hybrid'

    brand             = models.CharField(max_length=100)
    model_name        = models.CharField(max_length=100)
    variant           = models.CharField(max_length=100, blank=True, null=True)
    fuel_type         = models.CharField(
        max_length=50,
        choices=FuelType.choices,
        default=FuelType.PETROL
    )
    # Informational only e.g. "Red, Blue, Black"
    # Actual per-unit color lives on VehicleStock
    available_colors  = models.TextField(blank=True, null=True)
    ex_showroom_price  = models.DecimalField(max_digits=10, decimal_places=2)
    dealer_cost_price  = models.DecimalField(
        max_digits=10, decimal_places=2,
        null=True, blank=True,
        help_text='Dealer purchase price from manufacturer (used for profit calculations)'
    )
    # Tier 9b main-nav findings (docs/audit/TIER9B_MAIN_NAV_FINDINGS.md):
    # reference's 'Add New Vehicle' is the vehicle-item master this model
    # already backs; these are its catalog-identity fields.
    item_code          = models.CharField(max_length=50, blank=True, verbose_name='Item Code')
    item_group         = models.CharField(max_length=100, blank=True)
    item_subgroup      = models.CharField(max_length=100, blank=True)
    vehicle_category   = models.ForeignKey(
        'masters.VehicleType', on_delete=models.SET_NULL, null=True, blank=True, related_name='bike_models',
    )
    hsn_sac            = models.CharField(max_length=20, blank=True, verbose_name='HSN/SAC')
    created_at         = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['brand', 'model_name']
        verbose_name_plural = 'Bike Models'

    def clean(self):
        # Reference (Add New Vehicle.before_save): "Please Give One Normal
        # Helmet Name Against Given Vehicle" / "..Only One..". Only bites once
        # the model bundles helmets at all -- not every model does.
        from django.core.exceptions import ValidationError
        if not self.pk:
            return
        normals = self.special_helmets.filter(helmet_type='normal').count()
        if not self.special_helmets.exists():
            return
        if normals == 0:
            raise ValidationError(
                'Give one normal helmet against this vehicle.'
            )
        if normals > 1:
            raise ValidationError(
                'Give only one normal helmet against this vehicle.'
            )

    def __str__(self):
        return f"{self.brand} {self.model_name} {self.variant or ''}".strip()


class BikeModelColor(models.Model):
    """Reference's 'vehicle_color' child table on Add New Vehicle -- the
    per-model color catalog. Distinct from VehicleStock.color, which is the
    actual color of one physical unit."""
    bike_model = models.ForeignKey(BikeModel, on_delete=models.CASCADE, related_name='colors')
    color_name = models.CharField(max_length=100)
    color_code = models.CharField(max_length=50, blank=True)

    def __str__(self):
        return f"{self.bike_model} — {self.color_name}"

    class Meta:
        verbose_name_plural = 'Bike Model Colors'


class BikeModelSpecialHelmet(models.Model):
    """Reference's 'special_helmet' child table on Add New Vehicle -- helmets
    bundled with a specific vehicle model."""
    bike_model  = models.ForeignKey(BikeModel, on_delete=models.CASCADE, related_name='special_helmets')
    helmet_name = models.CharField(max_length=200)
    helmet_code = models.CharField(max_length=50, blank=True)
    # Reference's `helmet_type` on the same child table. Exactly one row per
    # model must be `normal` -- that is the helmet included with the vehicle,
    # and VehicleSalesOrder.default_helmet has to resolve to something.
    helmet_type = models.CharField(
        max_length=20, default='normal',
        choices=[('normal', 'Normal Helmet'), ('special', 'Special Helmet')],
    )
    price       = models.DecimalField(max_digits=10, decimal_places=2, default=0, blank=True)

    def __str__(self):
        return f"{self.bike_model} — {self.helmet_name}"

    class Meta:
        verbose_name_plural = 'Bike Model Special Helmets'


class VehicleStock(models.Model):
    class StockStatus(models.TextChoices):
        AVAILABLE = 'available', 'Available'
        RESERVED  = 'reserved',  'Reserved'
        SOLD      = 'sold',      'Sold'

    bike_model         = models.ForeignKey(
        BikeModel,
        on_delete=models.PROTECT,
        related_name='stock'
    )
    branch             = models.ForeignKey(
        'accounts.Branch',
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='vehicle_stock'
    )
    engine_no          = models.CharField(max_length=100, unique=True, blank=True, null=True)
    chassis_no         = models.CharField(max_length=100, unique=True, blank=True, null=True)
    color              = models.CharField(max_length=50, blank=True, null=True)
    sub_group          = models.CharField(max_length=100, blank=True,
                                           help_text='Matches masters.CustomerPrice.sub_group\'s free-text convention.')
    stock_status       = models.CharField(
        max_length=20,
        choices=StockStatus.choices,
        default=StockStatus.AVAILABLE
    , db_index=True)
    warehouse_location = models.CharField(max_length=100, blank=True, null=True)
    purchase_date      = models.DateField(blank=True, null=True, db_index=True)
    created_at         = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Vehicle Stock'

    def __str__(self):
        return f"{self.bike_model} — {self.chassis_no or 'No Chassis'}"

    def save(self, *args, **kwargs):
        is_new = not self.pk
        old_status = None
        if not is_new:
            old_status = (
                VehicleStock.objects
                .filter(pk=self.pk)
                .values_list('stock_status', flat=True)
                .first()
            )
        super().save(*args, **kwargs)
        # Auto-create CustomerVehicle when status becomes 'sold'
        if not is_new and old_status != self.StockStatus.SOLD and self.stock_status == self.StockStatus.SOLD:
            try:
                from django.apps import apps
                SalesOrder   = apps.get_model('sales',            'VehicleSalesOrder')
                CustomerVehicle = apps.get_model('customer_vehicles', 'CustomerVehicle')
                order = SalesOrder.objects.filter(vehicle=self).select_related('customer').first()
                if order:
                    CustomerVehicle.objects.get_or_create(
                        customer=order.customer,
                        vehicle=self,
                    )
            except Exception:
                pass  # Never crash a save() due to auto-create failure


# ---------------------------------------------------------------------------
# Phase 8c — Vehicle Master Settings: the batch chassis/engine/color/book-no
# intake generator. Submit creates real VehicleStock rows -- the confirmed
# Django gap this reference doctype exists to fill (no bulk VehicleStock
# creation flow existed before this phase).
# ---------------------------------------------------------------------------

class VehicleMasterSettings(DocStatusMixin, models.Model):
    master_no            = models.CharField(max_length=50, unique=True, blank=True, editable=False)
    vehicle               = models.ForeignKey(BikeModel, on_delete=models.PROTECT, related_name='master_settings')
    has_exchange_vehicle  = models.BooleanField(default=False)
    service_settings      = models.ForeignKey(
        'service.VehicleServiceMaster', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text='Reuses the existing service.VehicleServiceMaster (built in an earlier round) rather '
                   'than duplicating it under masters -- same OneToOneField(BikeModel) shape the '
                   'reference doctype implies'
    )
    exchange_vehicle_id   = models.ForeignKey(
        'sales.ExchangeVehicle', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        help_text='Reference Link target is a standalone Exchange Vehicle Master; Django has no such '
                   'freestanding master -- this points directly at sales.ExchangeVehicle, which is '
                   'normally reached via its owning VehicleSalesOrder'
    )
    created_at            = models.DateTimeField(auto_now_add=True)
    created_by            = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.master_no:
            with transaction.atomic():
                last = VehicleMasterSettings.objects.select_for_update().order_by('-id').values_list('master_no', flat=True).first()
                next_seq = 1
                if last:
                    try:
                        next_seq = int(last.rsplit('-', 1)[-1]) + 1
                    except ValueError:
                        pass
                self.master_no = f'VEH-MAS-{next_seq:05d}'
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return self.master_no

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Vehicle Master Settings'


class VehicleMasterSettingsItem(models.Model):
    master       = models.ForeignKey(VehicleMasterSettings, on_delete=models.CASCADE, related_name='items')
    vehicle_name = models.ForeignKey(BikeModel, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    model        = models.CharField(max_length=200)
    chasis_no    = models.CharField(max_length=100, verbose_name='Chasis No')
    code         = models.CharField(max_length=100)
    engine       = models.CharField(max_length=100)
    color        = models.CharField(max_length=50, help_text='No Product Color master exists in Django -- free text, matching the existing VehicleStock.color precedent')
    book_no      = models.CharField(max_length=100, verbose_name='Book No')
    color_code   = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return f"{self.master.master_no} | {self.chasis_no}"

    class Meta:
        verbose_name_plural = 'Vehicle Master Settings Items'


# ---------------------------------------------------------------------------
# Tier 9 deep parity walk -- Customer history/log child tables, each a simple
# append-only record keyed to a Customer (reference_erp_spec/27_not_in_main_nav.md).
# ---------------------------------------------------------------------------

class CustomerAddressHistory(models.Model):
    """Reference: 'Customer Address History' -- a log of previous addresses,
    kept separate from Customer.address (the current one)."""
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='address_history')
    changed_on = models.DateField(null=True, blank=True, verbose_name='Date')
    address = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer} — {self.changed_on}"

    class Meta:
        ordering = ['-changed_on']
        verbose_name_plural = 'Customer Address Histories'


class CustomerCallLog(models.Model):
    """Reference: 'Customer Call Logs' -- click-to-dial telephony integration
    call record. `audio_file`/`audio` (a play-audio button) are stored as a
    plain URL field -- no telephony vendor integration in this app to
    generate or serve the recording itself."""
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='call_logs')
    unique_id = models.CharField(max_length=100, blank=True, verbose_name='Unique ID')
    call_from = models.CharField(max_length=20, blank=True)
    bill_sec = models.CharField(max_length=20, blank=True, verbose_name='Bill Sec')
    start_time = models.DateTimeField(null=True, blank=True)
    audio_file_url = models.URLField(blank=True, verbose_name='Audio File')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer} — {self.start_time or self.unique_id}"

    class Meta:
        ordering = ['-start_time']


class CustomerMobileNumber(models.Model):
    """Reference: 'Customer Mobile Numbers' -- a log of additional/previous
    mobile numbers for a customer, kept separate from Customer.phone
    (the current primary one)."""
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name='mobile_numbers')
    changed_on = models.DateField(null=True, blank=True, verbose_name='Date')
    mobile_no = models.CharField(max_length=20, blank=True, verbose_name='Mobile No')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.customer} — {self.mobile_no}"

    class Meta:
        ordering = ['-changed_on']


@receiver(post_save, sender=VehicleMasterSettings)
def on_vehicle_master_settings_submitted(sender, instance, **kwargs):
    if instance.docstatus != VehicleMasterSettings.DocStatus.SUBMITTED:
        return
    for row in instance.items.all():
        if VehicleStock.objects.filter(chassis_no=row.chasis_no).exists():
            continue  # Duplicate chassis number -- skip, don't crash on the unique constraint
        VehicleStock.objects.create(
            bike_model=instance.vehicle,
            engine_no=row.engine,
            chassis_no=row.chasis_no,
            color=row.color,
            stock_status=VehicleStock.StockStatus.AVAILABLE,
        )
