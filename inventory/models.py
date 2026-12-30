from django.conf import settings
from django.db import models
from django.utils import timezone
import uuid


class UserRole(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    MANAGER = "MANAGER", "Manager"
    WAREHOUSE_STAFF = "WAREHOUSE_STAFF", "Warehouse Staff"


class UserProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="warehouse_profile",
    )
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.WAREHOUSE_STAFF,
    )

    def __str__(self):
        return f"{self.user.get_username()} - {self.get_role_display()}"


class SellingEntity(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True)
    address = models.TextField()
    tax_details = models.CharField(max_length=200, blank=True)
    logo = models.ImageField(upload_to="selling_entities/", blank=True)
    invoice_prefix = models.CharField(max_length=20, unique=True)
    invoice_sequence = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Category(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "Categories"

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=100, unique=True)
    hsn_code = models.CharField(max_length=20)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    reorder_level = models.PositiveIntegerField(default=0)
    barcode = models.CharField(max_length=100, unique=True, blank=True, null=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.sku})"


class Supplier(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True)
    contact_person = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    tax_details = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Customer(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True)
    contact_person = models.CharField(max_length=200, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    tax_details = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Warehouse(models.Model):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=50, unique=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} ({self.code})"


class Location(models.Model):
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.CASCADE,
        related_name="locations",
    )
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("warehouse__name", "code")
        constraints = [
            models.UniqueConstraint(
                fields=("warehouse", "code"),
                name="unique_location_code_per_warehouse",
            )
        ]

    def __str__(self):
        return f"{self.warehouse.code}-{self.code}"


class Shipment(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="shipments",
    )
    reference_number = models.CharField(max_length=100, unique=True)
    shipment_date = models.DateField(default=timezone.localdate)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    class Meta:
        ordering = ("-shipment_date", "-id")

    def __str__(self):
        return f"{self.reference_number} - {self.supplier.name}"


class GoodsReceiptNote(models.Model):
    shipment = models.ForeignKey(
        Shipment,
        on_delete=models.PROTECT,
        related_name="grns",
    )
    grn_number = models.CharField(max_length=100, unique=True)
    received_at = models.DateTimeField(default=timezone.now)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_grns",
    )

    class Meta:
        ordering = ("-received_at", "-id")

    def __str__(self):
        return self.grn_number


class StockBatch(models.Model):
    grn = models.ForeignKey(
        GoodsReceiptNote,
        on_delete=models.PROTECT,
        related_name="batches",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="stock_batches",
    )
    batch_number = models.CharField(max_length=100, unique=True)
    received_quantity = models.PositiveIntegerField()
    damaged_quantity = models.PositiveIntegerField(default=0)
    usable_quantity = models.PositiveIntegerField(default=0)
    received_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_stock_batches",
    )

    class Meta:
        ordering = ("received_at", "id")

    def clean(self):
        super().clean()
        if self.received_quantity < 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Received quantity cannot be negative.")
        if self.damaged_quantity < 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Damaged quantity cannot be negative.")
        if self.damaged_quantity > self.received_quantity:
            from django.core.exceptions import ValidationError
            raise ValidationError("Damaged quantity cannot exceed received quantity.")
        if self.location.warehouse_id != self.warehouse_id:
            from django.core.exceptions import ValidationError
            raise ValidationError("The location must belong to the selected warehouse.")

    def save(self, *args, **kwargs):
        if not self.batch_number:
            self.batch_number = f"BATCH-{timezone.now():%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"
        if self.pk:
            previous = (
                type(self).objects.filter(pk=self.pk)
                .values("received_quantity", "damaged_quantity")
                .first()
            )
            if previous and (
                previous["received_quantity"] != self.received_quantity
                or previous["damaged_quantity"] != self.damaged_quantity
            ):
                from django.core.exceptions import ValidationError
                raise ValidationError(
                    "Received and damaged quantities are immutable; "
                    "use an explicit stock adjustment."
                )
        else:
            if self.received_quantity < 0:
                from django.core.exceptions import ValidationError
                raise ValidationError("Received quantity cannot be negative.")
            if self.damaged_quantity < 0:
                from django.core.exceptions import ValidationError
                raise ValidationError("Damaged quantity cannot be negative.")
            if self.damaged_quantity > self.received_quantity:
                from django.core.exceptions import ValidationError
                raise ValidationError("Damaged quantity cannot exceed received quantity.")
            self.usable_quantity = self.received_quantity - self.damaged_quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.batch_number} - {self.product.sku}"


class StockAdjustment(models.Model):
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.PROTECT,
        related_name="adjustments",
    )
    quantity_change = models.IntegerField()
    reason = models.CharField(max_length=255)
    adjusted_at = models.DateTimeField(default=timezone.now)
    adjusted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="stock_adjustments",
    )
    reversal_of = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        related_name="reversal",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("-adjusted_at", "-id")

    def clean(self):
        super().clean()
        if self.quantity_change == 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Quantity change cannot be zero.")

    def save(self, *args, **kwargs):
        from django.db import transaction
        from django.core.exceptions import ValidationError

        with transaction.atomic():
            if self.pk:
                raise ValidationError(
                    "Posted stock adjustments are immutable; create a reversal instead."
                )
            if self.quantity_change == 0:
                raise ValidationError("Quantity change cannot be zero.")
            if self.reversal_of_id:
                original = type(self).objects.select_for_update().get(pk=self.reversal_of_id)
                if original.batch_id != self.batch_id:
                    raise ValidationError("A reversal must use the original adjustment batch.")
                if self.quantity_change != -original.quantity_change:
                    raise ValidationError(
                        "A reversal quantity must be the opposite of the original adjustment."
                    )

            batch = StockBatch.objects.select_for_update().get(pk=self.batch_id)
            if batch.usable_quantity + self.quantity_change < 0:
                raise ValidationError("Stock adjustment cannot make usable quantity negative.")
            batch.usable_quantity += self.quantity_change
            batch.save(update_fields=["usable_quantity"])
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        from django.core.exceptions import ValidationError

        raise ValidationError(
            "Stock adjustments are audit records; create a reversing adjustment instead."
        )


class CustomerOrder(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"

    order_number = models.CharField(max_length=100, unique=True)
    customer = models.ForeignKey(
        Customer,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    selling_entity = models.ForeignKey(
        SellingEntity,
        on_delete=models.PROTECT,
        related_name="orders",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_orders",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return self.order_number


class OrderCancellation(models.Model):
    order = models.OneToOneField(
        CustomerOrder,
        on_delete=models.PROTECT,
        related_name="cancellation",
    )
    reason = models.CharField(max_length=255)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cancelled_orders",
    )
    cancelled_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.order.order_number} cancelled"


class CustomerOrderItem(models.Model):
    order = models.ForeignKey(
        CustomerOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("order", "product"),
                name="unique_product_per_order",
            )
        ]

    def clean(self):
        super().clean()
        if self.quantity <= 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Order item quantity must be greater than zero.")

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            order = CustomerOrder.objects.select_for_update().get(pk=self.order_id)
            if order.status != CustomerOrder.Status.PENDING:
                raise ValidationError("Items can only be changed on pending orders.")
            if self.quantity <= 0:
                raise ValidationError("Order item quantity must be greater than zero.")
            if not self.pk:
                self.unit_price = self.product.price
                self.tax_rate = self.product.tax_rate
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            order = CustomerOrder.objects.select_for_update().get(pk=self.order_id)
            if order.status != CustomerOrder.Status.PENDING:
                raise ValidationError("Items can only be changed on pending orders.")
            return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.order.order_number} - {self.product.sku}"


class OrderBatchAllocation(models.Model):
    order_item = models.ForeignKey(
        CustomerOrderItem,
        on_delete=models.CASCADE,
        related_name="allocations",
    )
    batch = models.ForeignKey(
        StockBatch,
        on_delete=models.PROTECT,
        related_name="order_allocations",
    )
    quantity = models.PositiveIntegerField()
    allocated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("order_item", "batch"),
                name="unique_batch_per_order_item",
            )
        ]

    def clean(self):
        super().clean()
        if self.quantity <= 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Allocated quantity must be greater than zero.")

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            order = CustomerOrder.objects.select_for_update().get(
                pk=self.order_item.order_id
            )
            if order.status != CustomerOrder.Status.PENDING:
                raise ValidationError("Allocations cannot be changed after order confirmation.")
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            order = CustomerOrder.objects.select_for_update().get(
                pk=self.order_item.order_id
            )
            if order.status != CustomerOrder.Status.PENDING:
                raise ValidationError("Allocations cannot be changed after order confirmation.")
            return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.order_item.order.order_number}: {self.quantity}"


class Dispatch(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.OneToOneField(
        CustomerOrder,
        on_delete=models.PROTECT,
        related_name="dispatch",
    )
    dispatch_date = models.DateField(default=timezone.localdate)
    vehicle_number = models.CharField(max_length=50)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_dispatches",
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-dispatch_date", "-id")

    def __str__(self):
        return f"{self.order.order_number} - {self.vehicle_number}"


class DispatchItem(models.Model):
    dispatch = models.ForeignKey(
        Dispatch,
        on_delete=models.CASCADE,
        related_name="items",
    )
    allocation = models.ForeignKey(
        OrderBatchAllocation,
        on_delete=models.PROTECT,
        related_name="dispatch_items",
    )
    delivered_quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("dispatch", "allocation"),
                name="unique_allocation_per_dispatch",
            )
        ]

    def clean(self):
        super().clean()
        if self.delivered_quantity <= 0:
            from django.core.exceptions import ValidationError
            raise ValidationError("Delivered quantity must be greater than zero.")
        if self.delivered_quantity > self.allocation.quantity:
            from django.core.exceptions import ValidationError
            raise ValidationError(
                "Delivered quantity cannot exceed the allocated quantity."
            )

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            dispatch = Dispatch.objects.select_for_update().get(pk=self.dispatch_id)
            if dispatch.status != Dispatch.Status.PENDING:
                raise ValidationError("Items can only be changed on pending dispatches.")
            super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        from django.core.exceptions import ValidationError
        from django.db import transaction

        with transaction.atomic():
            dispatch = Dispatch.objects.select_for_update().get(pk=self.dispatch_id)
            if dispatch.status != Dispatch.Status.PENDING:
                raise ValidationError("Items can only be changed on pending dispatches.")
            return super().delete(*args, **kwargs)

    def __str__(self):
        return f"{self.dispatch.order.order_number}: {self.delivered_quantity}"


class Invoice(models.Model):
    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Issued"
        CANCELLED = "CANCELLED", "Cancelled"

    order = models.OneToOneField(
        CustomerOrder,
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    selling_entity = models.ForeignKey(
        SellingEntity,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    invoice_number = models.CharField(max_length=100, unique=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED,
    )
    pdf_file = models.FileField(upload_to="invoices/", blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-created_at", "-id")

    def __str__(self):
        return self.invoice_number


class InvoiceCancellation(models.Model):
    invoice = models.OneToOneField(
        Invoice,
        on_delete=models.PROTECT,
        related_name="cancellation",
    )
    reason = models.CharField(max_length=255)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cancelled_invoices",
    )
    cancelled_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.invoice.invoice_number} cancelled"
