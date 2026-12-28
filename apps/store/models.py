import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from apps.members.models import Member
from apps.dashboard.media_urls import image_url_with_fallback
from apps.dashboard.validators import validate_safe_media_url


def generate_order_number() -> str:
    today = timezone.localdate()
    return f"ORD-{today:%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    description = models.CharField(max_length=255, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name_plural = "Categories"
        ordering = ["display_order", "name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=150, db_index=True)
    slug = models.SlugField(max_length=170, unique=True, blank=True)
    sku = models.CharField(max_length=40, unique=True, db_index=True)
    brand = models.CharField(max_length=80, blank=True)
    description = models.TextField(blank=True)

    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock_quantity = models.PositiveIntegerField(default=0, db_index=True)
    low_stock_threshold = models.PositiveIntegerField(default=5)

    # Images are stored via file storage path/URL, never as database blobs
    image = models.ImageField(upload_to="products/%Y/%m/", blank=True, null=True)
    image_url = models.CharField(
        max_length=500,
        blank=True,
        validators=[validate_safe_media_url],
        help_text="Optional HTTPS image URL or path under /static/.",
    )

    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category__display_order", "name"]
        indexes = [
            models.Index(fields=["is_active", "category"]),
            models.Index(fields=["is_active", "stock_quantity"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(price__gte=0), name="product_price_gte_0"),
        ]

    @property
    def display_image_url(self) -> str:
        return image_url_with_fallback(self.image, self.image_url)

    @property
    def has_variants(self) -> bool:
        return self.variants.filter(is_active=True).exists()

    @property
    def effective_stock(self) -> int:
        active_variants = list(self.variants.filter(is_active=True))
        if active_variants:
            return sum(v.stock_quantity for v in active_variants)
        return self.stock_quantity

    @property
    def is_low_stock(self) -> bool:
        active_variants = list(self.variants.filter(is_active=True))
        if active_variants:
            return any(v.stock_quantity <= v.low_stock_threshold for v in active_variants)
        return self.stock_quantity <= self.low_stock_threshold

    @property
    def is_out_of_stock(self) -> bool:
        return self.effective_stock == 0

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.name}-{self.sku}")[:165]
            self.slug = base
        if self.sku:
            self.sku = self.sku.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.name} ({self.sku})"


class ProductVariant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    name = models.CharField(max_length=100, help_text="e.g. Chocolate / 2kg")
    sku = models.CharField(max_length=50, unique=True, db_index=True)
    price_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    stock_quantity = models.PositiveIntegerField(default=0, db_index=True)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(price_override__isnull=True) | Q(price_override__gte=0),
                name="variant_price_gte_0",
            ),
        ]

    @property
    def unit_price(self):
        return self.price_override if self.price_override is not None else self.product.price

    @property
    def is_low_stock(self) -> bool:
        return self.stock_quantity <= self.low_stock_threshold

    def save(self, *args, **kwargs):
        if self.sku:
            self.sku = self.sku.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.product.name} — {self.name}"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved / Packed"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Pay at Desk (Cash)"
        UPI_QR = "UPI_QR", "UPI / QR"
        CARD = "CARD", "Card"

    order_number = models.CharField(max_length=32, unique=True, blank=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="store_orders")
    member = models.ForeignKey(
        Member,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="store_orders",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=16, choices=PaymentMethod.choices, default=PaymentMethod.UPI_QR)
    utr_reference = models.CharField(max_length=80, blank=True)
    notes = models.TextField(blank=True)

    stock_restored = models.BooleanField(default=False, help_text="Prevents double stock restoration on cancellation")
    status_updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="updated_store_orders",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = generate_order_number()
        if self.utr_reference:
            self.utr_reference = self.utr_reference.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.order_number} ({self.get_status_display()})"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="order_items")
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_items",
    )
    product_name = models.CharField(max_length=150)
    variant_name = models.CharField(max_length=100, blank=True)
    sku = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="order_item_qty_gt_0"),
        ]

    def __str__(self) -> str:
        label = f"{self.product_name} ({self.variant_name})" if self.variant_name else self.product_name
        return f"{self.quantity}x {label}"


class StockMovement(models.Model):
    class Reason(models.TextChoices):
        INITIAL = "INITIAL", "Initial Stock"
        RESTOCK = "RESTOCK", "Restock"
        SALE = "SALE", "Order Deduction"
        ORDER_CANCELLED = "ORDER_CANCELLED", "Order Cancelled (Restored)"
        DAMAGE = "DAMAGE", "Damaged / Expired"
        ADJUSTMENT = "ADJUSTMENT", "Manual Adjustment"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_movements")
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    delta = models.IntegerField(help_text="Positive adds stock; negative deducts stock")
    balance_after = models.PositiveIntegerField()
    reason = models.CharField(max_length=24, choices=Reason.choices, db_index=True)
    note = models.CharField(max_length=255, blank=True)
    reference_order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["product", "-created_at"]),
            models.Index(fields=["reason", "-created_at"]),
        ]

    def __str__(self) -> str:
        sign = "+" if self.delta >= 0 else ""
        return f"{self.product.sku}: {sign}{self.delta} -> {self.balance_after} ({self.reason})"


class CartItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, null=True, blank=True)
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["added_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product", "variant"],
                name="unique_cart_item_with_variant",
                condition=Q(variant__isnull=False),
            ),
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_cart_item_no_variant",
                condition=Q(variant__isnull=True),
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="cart_item_qty_gt_0"),
        ]

    @property
    def unit_price(self):
        return self.variant.unit_price if self.variant else self.product.price

    @property
    def available_stock(self) -> int:
        return self.variant.stock_quantity if self.variant else self.product.stock_quantity

    @property
    def line_total(self):
        return self.unit_price * self.quantity

    def __str__(self) -> str:
        return f"{self.user.username}: {self.quantity}x {self.product.name}"
