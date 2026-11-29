import uuid

from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

MAX_QUANTITY = 20


class EmailUserManager(UserManager):
    def get_by_natural_key(self, username):
        return self.get(email__iexact=username.strip())

    def create_user(self, email, password=None, **extra_fields):
        user = self.model(email=email.strip().lower(), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        user = self.create_user(email, password, **{
            **extra_fields, "is_staff": True, "is_superuser": True, "verified_at": timezone.now(),
        })
        return user


class User(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []
    objects = EmailUserManager()

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="unique_normalized_email")]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)


class Category(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Product(models.Model):
    slug = models.SlugField(unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    name = models.CharField(max_length=140)
    description = models.TextField()
    nutrition = models.TextField(blank=True)
    claims = models.TextField(blank=True)
    active = models.BooleanField(default=False)
    position = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    product = models.ForeignKey(Product, related_name="images", on_delete=models.CASCADE)
    file = models.ImageField(upload_to="products/")
    alt = models.CharField(max_length=140, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("position", "pk")


class Variant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, related_name="variants", on_delete=models.PROTECT)
    sku = models.CharField(max_length=60, unique=True)
    size = models.CharField(max_length=60)
    price = models.PositiveIntegerField(help_text="Paise")
    tax_bps = models.PositiveSmallIntegerField(null=True, blank=True, help_text="100 basis points = 1%")
    active = models.BooleanField(default=False)
    stock = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(stock__gte=F("reserved")), name="stock_covers_reservations"),
            models.CheckConstraint(condition=Q(price__gt=0), name="positive_variant_price"),
            models.CheckConstraint(condition=Q(tax_bps__lte=10000), name="bounded_variant_tax"),
        ]

    def __str__(self):
        return self.sku


class StorePolicy(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    prices_include_tax = models.BooleanField()
    shipping_tax_bps = models.PositiveSmallIntegerField()
    free_shipping_threshold = models.PositiveIntegerField(null=True, blank=True, help_text="Paise after discounts")
    invoice_details = models.TextField(help_text="Approved seller and invoice information")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(pk=1), name="only_one_store_policy"),
            models.CheckConstraint(condition=Q(shipping_tax_bps__lte=10000), name="bounded_shipping_tax"),
        ]


class ShippingRate(models.Model):
    pin = models.CharField(max_length=6, unique=True)
    amount = models.PositiveIntegerField(help_text="Paise")
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.pin


class Promo(models.Model):
    code = models.SlugField(max_length=40, unique=True)
    fixed_amount = models.PositiveIntegerField(null=True, blank=True, help_text="Paise")
    percent_bps = models.PositiveSmallIntegerField(null=True, blank=True)
    minimum_subtotal = models.PositiveIntegerField(default=0)
    start = models.DateTimeField(default=timezone.now)
    end = models.DateTimeField()
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(fixed_amount__gt=0, percent_bps__isnull=True)
                           | Q(fixed_amount__isnull=True, percent_bps__gte=1, percent_bps__lte=10000)),
                name="one_promo_discount_type",
            ),
            models.CheckConstraint(condition=Q(end__gt=F("start")), name="valid_promo_window"),
            models.UniqueConstraint(Lower("code"), name="unique_normalized_promo"),
        ]


class Address(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    details = models.JSONField()


class Cart(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, null=True, blank=True, on_delete=models.PROTECT)
    guest = models.UUIDField(unique=True, null=True, blank=True)
    version = models.PositiveIntegerField(default=0)
    promo = models.CharField(max_length=40, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=Q(user__isnull=False, guest__isnull=True) | Q(user__isnull=True, guest__isnull=False),
            name="exactly_one_cart_owner",
        )]


class CartLine(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cart = models.ForeignKey(Cart, related_name="items", on_delete=models.CASCADE)
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT)
    quantity = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("cart", "variant"), name="one_line_per_variant"),
            models.CheckConstraint(condition=Q(quantity__gte=1, quantity__lte=MAX_QUANTITY), name="bounded_cart_quantity"),
        ]


class Quote(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cart = models.ForeignKey(Cart, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    address = models.JSONField()
    breakdown = models.JSONField()
    expires_at = models.DateTimeField()


class Order(models.Model):
    class Payment(models.TextChoices):
        PENDING = "pending"
        PAID = "paid"
        EXPIRED = "expired"
        REJECTED = "rejected"

    ref = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    quote = models.OneToOneField(Quote, on_delete=models.PROTECT)
    cart = models.ForeignKey(Cart, on_delete=models.PROTECT)
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT)
    guest = models.UUIDField(null=True, blank=True, db_index=True)
    address = models.JSONField()
    breakdown = models.JSONField()
    payment_state = models.CharField(max_length=12, choices=Payment.choices, default=Payment.PENDING)
    primary_payment_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    exception = models.CharField(max_length=100, blank=True)
    reserved_until = models.DateTimeField()
    reservation = models.CharField(max_length=10, default="held")
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("cart",), condition=Q(payment_state="pending"), name="one_pending_checkout_per_cart"),
            models.CheckConstraint(condition=Q(user__isnull=False) | Q(guest__isnull=False), name="order_has_owner"),
            models.CheckConstraint(condition=Q(reservation__in=("held", "released", "consumed")), name="valid_reservation_state"),
        ]
        permissions = [
            ("issue_refund", "Can request full refunds"),
            ("manage_inventory", "Can adjust inventory"),
        ]

    def __str__(self):
        return str(self.ref)


class OrderLine(models.Model):
    order = models.ForeignKey(Order, related_name="lines", on_delete=models.PROTECT)
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT)
    source_line = models.UUIDField()
    name = models.CharField(max_length=140)
    sku = models.CharField(max_length=60)
    size = models.CharField(max_length=60)
    quantity = models.PositiveSmallIntegerField()
    unit_price = models.PositiveIntegerField()
    discount = models.PositiveIntegerField()
    tax = models.PositiveIntegerField()
    tax_bps = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("order", "variant"), name="one_order_line_per_variant"),
            models.CheckConstraint(condition=Q(quantity__gte=1, quantity__lte=MAX_QUANTITY), name="bounded_order_quantity"),
        ]


class CheckoutAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.OneToOneField(Order, related_name="attempt", on_delete=models.PROTECT)
    provider_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    status = models.CharField(max_length=16, default="creating")
    next_check = models.DateTimeField(default=timezone.now, db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    retries = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=100, blank=True)

    @property
    def receipt(self):
        return f"vl_{self.id.hex}"


class CheckoutKey(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.PROTECT)
    key = models.CharField(max_length=80)
    quote = models.ForeignKey(Quote, on_delete=models.PROTECT)
    order = models.ForeignKey(Order, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("cart", "key"), name="unique_checkout_key")]


class Payment(models.Model):
    id = models.CharField(max_length=80, primary_key=True)
    order = models.ForeignKey(Order, related_name="payments", on_delete=models.PROTECT)
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=16)
    updated_at = models.DateTimeField(auto_now=True)


class Refund(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.OneToOneField(Payment, on_delete=models.PROTECT)
    actor = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    reason = models.CharField(max_length=250)
    amount = models.PositiveIntegerField()
    provider_id = models.CharField(max_length=80, unique=True, null=True, blank=True)
    status = models.CharField(max_length=16, default="requested")
    next_check = models.DateTimeField(default=timezone.now, db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    retries = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class Shipment(models.Model):
    order = models.OneToOneField(Order, related_name="shipment", on_delete=models.PROTECT)
    courier = models.CharField(max_length=80)
    tracking_number = models.CharField(max_length=80)
    tracking_url = models.URLField(blank=True)
    shipped_at = models.DateTimeField(auto_now_add=True)


class StockAdjustment(models.Model):
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT)
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    delta = models.IntegerField()
    reason = models.CharField(max_length=250)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(delta=0), name="nonzero_stock_adjustment"),
            models.UniqueConstraint(fields=("order", "variant"), condition=Q(order__isnull=False, delta__gt=0),
                                    name="one_return_per_order_variant"),
        ]


class AccessToken(models.Model):
    digest = models.CharField(max_length=64, primary_key=True)
    kind = models.CharField(max_length=10)
    user = models.ForeignKey(User, null=True, on_delete=models.CASCADE)
    order = models.ForeignKey(Order, null=True, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class WebhookEvent(models.Model):
    id = models.CharField(max_length=100, primary_key=True)
    kind = models.CharField(max_length=40)
    provider_order = models.CharField(max_length=80, blank=True)
    payment = models.CharField(max_length=80, blank=True)
    refund = models.CharField(max_length=80, blank=True)
    next_check = models.DateTimeField(default=timezone.now, db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    retries = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=100, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)


class OutboxEmail(models.Model):
    recipient = models.EmailField()
    subject = models.CharField(max_length=140)
    body = models.TextField()
    next_check = models.DateTimeField(default=timezone.now, db_index=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    retries = models.PositiveIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)


class RateWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    count = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)
