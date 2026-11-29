import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .errors import Problem
from .models import MAX_QUANTITY, Cart, CartLine, Order, Product, Promo, Quote, ShippingRate, StorePolicy, User, Variant


def current_cart(request):
    if request.user.is_authenticated:
        cart, _ = Cart.objects.get_or_create(user=request.user)
        if request.session.get("guest"):
            merge_guest_cart(request, cart)
        return cart
    guest = request.session.get("guest")
    if not guest:
        guest = request.session["guest"] = str(uuid.uuid4())
    return Cart.objects.get_or_create(guest=guest)[0]


@transaction.atomic
def merge_guest_cart(request, target):
    User.objects.select_for_update().get(pk=target.user_id)
    guest = Cart.objects.select_for_update().filter(guest=request.session["guest"]).first()
    if not guest:
        return
    target = Cart.objects.select_for_update().get(pk=target.pk)
    guest_orders = Order.objects.filter(cart=guest, user=None)
    guest_orders.exclude(payment_state=Order.Payment.PENDING).update(user_id=target.user_id)
    pending_orders = Order.objects.filter(cart=guest, payment_state=Order.Payment.PENDING)
    if pending_orders.exists():
        if not Order.objects.filter(user_id=target.user_id, payment_state=Order.Payment.PENDING).exists():
            pending_orders.filter(user=None).update(user_id=target.user_id)
        return
    lines = list(guest.items.all())
    for line in lines:
        existing = target.items.filter(variant=line.variant_id).first()
        if existing:
            existing.quantity = min(MAX_QUANTITY, existing.quantity + line.quantity)
            existing.save(update_fields=["quantity"])
        else:
            CartLine.objects.create(cart=target, variant_id=line.variant_id, quantity=line.quantity)
        line.delete()
    if lines:
        if not target.promo:
            target.promo = guest.promo
        bump(target)
        guest.promo = ""
        bump(guest)


def bump(cart):
    cart.version += 1
    cart.save(update_fields=["version", "promo", "updated_at"])


def variant_public(variant):
    return {"id": variant.pk, "sku": variant.sku, "size": variant.size, "price": variant.price,
            "available": variant.active and variant.product.active and variant.product.category.active
                         and variant.stock > variant.reserved}


def product_public(product):
    return {"slug": product.slug, "name": product.name, "description": product.description,
            "nutrition": product.nutrition, "claims": product.claims, "currency": "INR",
            "category": {"slug": product.category.slug, "name": product.category.name},
            "images": [{"url": image.file.url, "alt": image.alt} for image in product.images.all()],
            "variants": [variant_public(variant) for variant in product.variants.all() if variant.active]}


def published_products():
    return Product.objects.filter(active=True, category__active=True, variants__active=True).distinct().select_related(
        "category",
    ).prefetch_related("images", "variants")


def cart_lines(cart):
    return list(cart.items.select_related("variant__product__category").prefetch_related(
        "variant__product__images",
    ).order_by("variant_id"))


def round_ratio(numerator, denominator):
    return (numerator * 2 + denominator) // (denominator * 2)


def discount_for(code, subtotal):
    if not code:
        return 0
    now = timezone.now()
    promo = Promo.objects.filter(code__iexact=code, active=True, start__lte=now, end__gt=now).first()
    if not promo or subtotal <= 0 or subtotal < promo.minimum_subtotal:
        raise Problem("promo_ineligible", "This promotion is unavailable for the current bag.")
    return min(subtotal, promo.fixed_amount or round_ratio(subtotal * promo.percent_bps, 10000))


def cart_public(cart):
    lines = cart_lines(cart)
    subtotal = sum(line.quantity * line.variant.price for line in lines)
    try:
        discount = discount_for(cart.promo, subtotal)
        promo_valid = True
    except Problem:
        discount, promo_valid = 0, False
    return {"id": cart.pk, "guest": cart.user_id is None, "version": cart.version, "currency": "INR",
            "count": sum(line.quantity for line in lines), "subtotal": subtotal,
            "promo": cart.promo, "promo_valid": promo_valid, "discount": discount,
            "items": [{"id": line.pk, "quantity": line.quantity, "variant": variant_public(line.variant),
                       "product": product_public(line.variant.product)} for line in lines],
            "pending_order": str(order) if (order := Order.objects.filter(
                cart=cart, payment_state=Order.Payment.PENDING,
            ).values_list("pk", flat=True).first()) else None}


@transaction.atomic
def change_line(cart, method, *, line_id=None, variant_id=None, quantity=None):
    cart = Cart.objects.select_for_update().get(pk=cart.pk)
    if method == "POST":
        variant = Variant.objects.select_related("product__category").filter(pk=variant_id).first()
        if not variant:
            raise Problem("variant_not_found", "This option is unavailable.", 404)
        line = cart.items.filter(variant=variant).first()
        quantity += line.quantity if line else 0
    else:
        line = cart.items.select_related("variant__product__category").filter(pk=line_id).first()
        if not line:
            raise Problem("line_not_found", "This bag item no longer exists.", 404)
        variant = line.variant
    if method == "DELETE":
        line.delete()
    else:
        if quantity > MAX_QUANTITY:
            raise Problem("quantity_limit", f"Limit {MAX_QUANTITY} per option.")
        if (not variant_public(variant)["available"] or quantity > variant.stock - variant.reserved):
            raise Problem("stock_changed", "This quantity is no longer available.", 409)
        if line:
            line.quantity = quantity
            line.save(update_fields=["quantity"])
        else:
            CartLine.objects.create(cart=cart, variant=variant, quantity=quantity)
    bump(cart)
    return cart_public(cart)


@transaction.atomic
def change_promo(cart, code):
    cart = Cart.objects.select_for_update().get(pk=cart.pk)
    summary = cart_public(cart)
    discount_for(code, summary["subtotal"])
    cart.promo = code
    bump(cart)
    return cart_public(cart)


def calculate(cart, address, *, lock=False):
    lines = cart_lines(cart)
    if not lines:
        raise Problem("empty_cart", "Add an item before checking out.", 409)
    variants = Variant.objects.filter(pk__in=[line.variant_id for line in lines]).order_by("pk")
    if lock:
        variants = variants.select_for_update(of=("self",))
    by_id = {variant.pk: variant for variant in variants.select_related("product__category")}
    policy = StorePolicy.objects.filter(pk=1).first()
    if not policy or not policy.invoice_details.strip():
        raise Problem("checkout_unconfigured", "Checkout is temporarily unavailable.", 503)
    shipping_rate = ShippingRate.objects.filter(pin=address["pin"], active=True).first()
    if not shipping_rate:
        raise Problem("pin_unserviceable", "Delivery is unavailable for this PIN code.")
    for line in lines:
        line.variant = by_id[line.variant_id]
        variant = line.variant
        if not variant_public(variant)["available"] or line.quantity > variant.stock - variant.reserved:
            raise Problem("stock_changed", "An item in your bag is no longer available in this quantity.", 409)
        if variant.tax_bps is None:
            raise Problem("checkout_unconfigured", "Checkout is temporarily unavailable.", 503)
    subtotal = sum(line.variant.price * line.quantity for line in lines)
    discount = discount_for(cart.promo, subtotal)
    shipping = shipping_rate.amount
    if policy.free_shipping_threshold is not None and subtotal - discount >= policy.free_shipping_threshold:
        shipping = 0

    def tax_for(amount, rate):
        return round_ratio(amount * rate, 10000 + rate if policy.prices_include_tax else 10000)

    shipping_tax = tax_for(shipping, policy.shipping_tax_bps)
    snapshots = []
    running_subtotal = allocated = 0
    for line in lines:
        variant = line.variant
        gross = variant.price * line.quantity
        running_subtotal += gross
        allocation = running_subtotal * discount // subtotal
        line_discount = allocation - allocated
        allocated = allocation
        snapshots.append({
            "source_line": str(line.pk), "variant_id": str(variant.pk), "sku": variant.sku,
            "name": variant.product.name, "size": variant.size, "quantity": line.quantity,
            "unit_price": variant.price, "discount": line_discount, "tax_bps": variant.tax_bps,
            "tax": tax_for(gross - line_discount, variant.tax_bps),
        })
    tax = shipping_tax + sum(line["tax"] for line in snapshots)
    total = subtotal - discount + shipping + (0 if policy.prices_include_tax else tax)
    if total < 100:
        raise Problem("payment_minimum", "The checkout total must be at least ₹1.")
    return {"currency": "INR", "subtotal": subtotal, "discount": discount, "shipping": shipping,
            "shipping_tax": shipping_tax, "shipping_tax_bps": policy.shipping_tax_bps, "tax": tax,
            "tax_included": policy.prices_include_tax, "total": total, "promo": cart.promo,
            "invoice_details": policy.invoice_details, "items": snapshots}, by_id


@transaction.atomic
def create_quote(cart, address):
    cart = Cart.objects.select_for_update().get(pk=cart.pk)
    breakdown, _ = calculate(cart, address)
    return Quote.objects.create(cart=cart, version=cart.version, address=address, breakdown=breakdown,
                                expires_at=timezone.now() + timedelta(minutes=10))
