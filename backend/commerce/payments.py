import logging
import re
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import razorpay
from .accounts import send_link
from .cart import bump, calculate
from .errors import Problem
from .models import Cart, CheckoutAttempt, CheckoutKey, Order, OrderLine, OutboxEmail, Payment, Quote, Refund, Shipment, StockAdjustment, User, Variant

logger = logging.getLogger(__name__)


@transaction.atomic
def prepare_order(cart, quote_id, key, *, guest=None):
    # Account and guest checkout follow the same lock order as guest cart merge.
    if cart.user_id:
        User.objects.select_for_update().get(pk=cart.user_id)
    guest_cart = Cart.objects.select_for_update().filter(guest=guest).first() if cart.user_id and guest else None
    cart = Cart.objects.select_for_update().get(pk=cart.pk)
    quote = Quote.objects.filter(pk=quote_id, cart=cart).first()
    existing = CheckoutKey.objects.filter(cart=cart, key=key).select_related("order").first()
    if existing:
        if existing.quote_id != quote_id:
            raise Problem("idempotency_conflict", "This checkout key was used for a different quote.", 409)
        return existing.order, False
    if not quote:
        raise Problem("quote_not_found", "This quote is unavailable. Review delivery again.", 404)
    order = Order.objects.filter(quote=quote).first()
    if order:
        CheckoutKey.objects.create(cart=cart, key=key, quote=quote, order=order)
        return order, False
    active = Order.objects.filter(payment_state=Order.Payment.PENDING)
    if active.filter(cart=cart).exists() or (cart.user_id and active.filter(user_id=cart.user_id).exists()):
        raise Problem("checkout_active", "Resume the pending checkout from your bag.", 409)
    if guest_cart and Order.objects.filter(cart=guest_cart, payment_state=Order.Payment.PENDING).exists():
        raise Problem("checkout_active", "Resume the pending guest checkout from your bag.", 409)
    if not settings.CHECKOUT_ENABLED or not razorpay.configured():
        raise Problem("payment_unavailable", "Online payment is temporarily unavailable.", 503)
    if quote.expires_at <= timezone.now() or quote.version != cart.version:
        raise Problem("quote_stale", "Your quote expired or your bag changed. Review delivery again.", 409)
    breakdown, variants = calculate(cart, quote.address, lock=True)
    if breakdown != quote.breakdown:
        raise Problem("quote_changed", "Prices or delivery changed. Review a new quote before paying.", 409)
    order = Order.objects.create(
        quote=quote, cart=cart, user=cart.user, guest=cart.guest, address=quote.address, breakdown=breakdown,
        reserved_until=timezone.now() + timedelta(minutes=settings.RESERVATION_MINUTES),
    )
    OrderLine.objects.bulk_create([OrderLine(order=order, **line) for line in breakdown["items"]])
    for line in breakdown["items"]:
        variant = variants[UUID(line["variant_id"])]
        variant.reserved += line["quantity"]
    Variant.objects.bulk_update(variants.values(), ["reserved"])
    CheckoutAttempt.objects.create(order=order, next_check=timezone.now() + timedelta(minutes=1))
    CheckoutKey.objects.create(cart=cart, key=key, quote=quote, order=order)
    if not order.user_id:
        send_link(order.address["email"], "guest", "guest-order", 168, order=order)
    return order, True


def create_provider_order(order):
    attempt = order.attempt
    try:
        data = razorpay.call("orders", body={
            "amount": order.breakdown["total"], "currency": "INR", "receipt": attempt.receipt,
            "partial_payment": False,
        })
        attach_provider_order(attempt, data)
    except razorpay.GatewayError as error:
        if error.rejected:
            release(order.pk, Order.Payment.REJECTED)
            CheckoutAttempt.objects.filter(pk=attempt.pk, provider_id=None).update(status="rejected", last_error=str(error))
        else:
            CheckoutAttempt.objects.filter(pk=attempt.pk, provider_id=None).update(status="uncertain", last_error=str(error))
    return Order.objects.get(pk=order.pk)


@transaction.atomic
def attach_provider_order(attempt, data):
    provider_id = data.get("id")
    if (not valid_id(provider_id, "order") or data.get("receipt") != attempt.receipt
            or data.get("amount") != attempt.order.breakdown["total"] or data.get("currency") != "INR"):
        raise razorpay.GatewayError("provider_order_mismatch")
    Order.objects.select_for_update().get(pk=attempt.order_id)
    attempt = CheckoutAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.provider_id and attempt.provider_id != provider_id:
        raise razorpay.GatewayError("multiple_provider_orders")
    attempt.provider_id = provider_id
    attempt.status = "ready"
    attempt.last_error = ""
    attempt.save(update_fields=["provider_id", "status", "last_error"])


def valid_id(value, prefix):
    return isinstance(value, str) and bool(re.fullmatch(rf"{prefix}_[A-Za-z0-9]{{1,70}}", value))


def lock_order(order_ref):
    cart_id = Order.objects.values_list("cart_id", flat=True).get(pk=order_ref)
    cart = Cart.objects.select_for_update().get(pk=cart_id)
    return Order.objects.select_for_update().get(pk=order_ref), cart


def locked_inventory(order):
    lines = list(order.lines.order_by("variant_id"))
    variants = {variant.pk: variant for variant in Variant.objects.select_for_update().filter(
        pk__in=[line.variant_id for line in lines],
    ).order_by("pk")}
    return [(line, variants[line.variant_id]) for line in lines]


@transaction.atomic
def release(order_ref, state, *, checked_payments=()):
    order, _ = lock_order(order_ref)
    if order.payment_state != Order.Payment.PENDING:
        return
    if state == Order.Payment.EXPIRED and order.payments.filter(
        status__in=["created", "authorized"],
    ).exclude(pk__in=checked_payments).exists():
        raise razorpay.GatewayError("unresolved_callback")
    for line, variant in locked_inventory(order):
        variant.reserved -= line.quantity
        variant.save(update_fields=["reserved"])
    order.reservation = "released"
    order.payment_state = state
    order.save(update_fields=["reservation", "payment_state"])


@transaction.atomic
def observe_callback(order_ref, payment_id):
    order, _ = lock_order(order_ref)
    payment, _ = Payment.objects.get_or_create(pk=payment_id, defaults={
        "order": order, "amount": order.breakdown["total"], "status": "created",
    })
    if payment.order_id != order.pk:
        raise razorpay.GatewayError("provider_payment_reused")


@transaction.atomic
def apply_payment(order_ref, data):
    order, cart = lock_order(order_ref)
    payment_id = data.get("id")
    state = data.get("status")
    if (not valid_id(payment_id, "pay") or not order.attempt.provider_id
            or data.get("order_id") != order.attempt.provider_id or data.get("currency") != "INR"
            or data.get("amount") != order.breakdown["total"]
            or state not in {"created", "authorized", "failed", "captured", "refunded"}):
        raise razorpay.GatewayError("provider_payment_mismatch")
    captured = state in {"captured", "refunded"}
    payment, _ = Payment.objects.get_or_create(pk=payment_id, defaults={
        "order": order, "amount": data["amount"], "status": state,
    })
    if payment.order_id != order.pk:
        raise razorpay.GatewayError("provider_payment_reused")
    terminal_rank = {"captured": 1, "refunded": 2}
    if state != payment.status and state != "created" and (
        payment.status not in terminal_rank or terminal_rank.get(state, 0) > terminal_rank[payment.status]
    ):
        payment.status = state
        payment.save(update_fields=["status", "updated_at"])
    if not captured or order.primary_payment_id == payment_id:
        return order
    if order.primary_payment_id:
        refund, created = Refund.objects.get_or_create(payment=payment, defaults={"amount": payment.amount, "reason": "Additional capture"})
        if not order.exception and (created or refund.status != "processed"):
            order.exception = "additional_capture"
            order.save(update_fields=["exception"])
            logger.error("Additional capture for order %s", order.pk)
        return order
    inventory = locked_inventory(order)
    can_consume = order.reservation == "held" or all(
        variant.stock - variant.reserved >= line.quantity for line, variant in inventory
    )
    order.primary_payment_id = payment_id
    order.payment_state = Order.Payment.PAID
    order.paid_at = timezone.now()
    if not can_consume:
        order.exception = "late_capture_no_stock"
        Refund.objects.get_or_create(payment=payment, defaults={"amount": payment.amount, "reason": "Late capture without stock"})
        logger.error("Late capture without stock for order %s", order.pk)
    else:
        for line, variant in inventory:
            variant.stock -= line.quantity
            if order.reservation == "held":
                variant.reserved -= line.quantity
            variant.save(update_fields=["stock", "reserved"])
            StockAdjustment.objects.create(variant=variant, order=order, delta=-line.quantity, reason="Order capture")
        order.reservation = "consumed"
    changed = False
    for order_line, _ in inventory:
        line = cart.items.filter(pk=order_line.source_line).first()
        if line:
            line.quantity -= min(line.quantity, order_line.quantity)
            if line.quantity:
                line.save(update_fields=["quantity"])
            else:
                line.delete()
            changed = True
    if changed:
        if not cart.items.exists():
            cart.promo = ""
        bump(cart)
    order.save(update_fields=["payment_state", "primary_payment_id", "paid_at", "reservation", "exception"])
    if can_consume:
        OutboxEmail.objects.create(recipient=order.address["email"], subject="Valoro order confirmed",
                                   body=f"Payment received for order {order.pk}.\n{settings.PUBLIC_ORIGIN}/orders/{order.pk}")
    return order


@transaction.atomic
def apply_refund(payment_id, data):
    payment = Payment.objects.select_related("order").get(pk=payment_id)
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    provider_id = data.get("id")
    if (not valid_id(provider_id, "rfnd") or data.get("payment_id") != payment_id
            or data.get("currency") != "INR" or not isinstance(data.get("amount"), int)
            or data.get("status") not in {"pending", "processed", "failed"}):
        raise razorpay.GatewayError("provider_refund_mismatch")
    if data["amount"] != payment.amount:
        order.exception = "external_partial_refund"
        order.save(update_fields=["exception"])
        logger.error("External partial refund for order %s", order.pk)
        return
    refund, _ = Refund.objects.select_for_update().get_or_create(
        payment=payment, defaults={"reason": "External full refund", "amount": payment.amount},
    )
    if refund.provider_id and refund.provider_id != provider_id:
        raise razorpay.GatewayError("multiple_provider_refunds")
    refund.provider_id = provider_id
    incoming = "processing" if data["status"] == "pending" else data["status"]
    rank = {"requested": 0, "processing": 1, "failed": 2, "processed": 3}
    if rank[incoming] > rank[refund.status]:
        refund.status = incoming
    refund.save(update_fields=["provider_id", "status", "updated_at"])


@transaction.atomic
def request_refund(ref, actor, reason):
    order = Order.objects.select_for_update().get(pk=ref)
    if not actor.has_perm("commerce.issue_refund") or not actor.is_staff:
        raise Problem("refund_forbidden", "Finance permission required.", 403)
    if not order.primary_payment_id or order.exception == "external_partial_refund":
        raise Problem("refund_blocked", "This order requires manual refund review.", 409)
    payment = Payment.objects.get(pk=order.primary_payment_id, order=order)
    return Refund.objects.get_or_create(payment=payment, defaults={
        "actor": actor, "reason": reason, "amount": payment.amount,
    })


@transaction.atomic
def ship_order(ref, courier, tracking_number, tracking_url):
    order = Order.objects.select_for_update().get(pk=ref)
    if (order.payment_state != Order.Payment.PAID or order.reservation != "consumed" or order.exception
            or Refund.objects.filter(payment_id=order.primary_payment_id).exists()
            or Shipment.objects.filter(order=order).exists()):
        raise Problem("shipment_blocked", "This order cannot be shipped.", 409)
    shipment = Shipment.objects.create(order=order, courier=courier, tracking_number=tracking_number, tracking_url=tracking_url)
    OutboxEmail.objects.create(recipient=order.address["email"], subject="Your Valoro order has shipped",
                               body=f"Order {order.pk}\n{courier}: {tracking_number}\n{tracking_url}")
    return shipment


@transaction.atomic
def return_stock(ref, actor, reason):
    order = Order.objects.select_for_update().get(pk=ref)
    if (not actor.is_staff or not actor.has_perm("commerce.manage_inventory")
            or order.reservation != "consumed"
            or not Refund.objects.filter(payment_id=order.primary_payment_id, status="processed").exists()
            or StockAdjustment.objects.filter(order=order, delta__gt=0).exists()):
        raise Problem("return_blocked", "A confirmed full refund and inventory permission are required.", 409)
    for line, variant in locked_inventory(order):
        variant.stock += line.quantity
        variant.save(update_fields=["stock"])
        StockAdjustment.objects.create(variant=variant, order=order, actor=actor, delta=line.quantity, reason=reason)
