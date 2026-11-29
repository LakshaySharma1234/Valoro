import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import razorpay
from .models import CheckoutAttempt, Order, OutboxEmail, RateWindow, Refund, WebhookEvent
from .payments import apply_payment, apply_refund, attach_provider_order, release

logger = logging.getLogger(__name__)
MAX_RETRIES = 12
WATCH_DAYS = 7


def reconcile_attempt(attempt):
    if not attempt.provider_id:
        orders = [item for item in razorpay.collection("orders", receipt=attempt.receipt)
                  if item.get("receipt") == attempt.receipt]
        if len(orders) != 1:
            raise razorpay.GatewayError("receipt_missing" if not orders else "receipt_ambiguous")
        attach_provider_order(attempt, orders[0])
        attempt.refresh_from_db()
    provider_order = razorpay.call(f"orders/{attempt.provider_id}")
    if (provider_order.get("id") != attempt.provider_id or provider_order.get("receipt") != attempt.receipt
            or provider_order.get("amount") != attempt.order.breakdown["total"] or provider_order.get("currency") != "INR"
            or provider_order.get("status") not in {"created", "attempted", "paid"}):
        raise razorpay.GatewayError("provider_order_mismatch")
    payments = razorpay.collection(f"orders/{attempt.provider_id}/payments")
    # The oldest captured payment wins when the browser never confirmed any of them.
    for payment in sorted(payments, key=lambda item: (item.get("created_at", 0), item.get("id", ""))):
        order = apply_payment(attempt.order_id, payment)
        if payment.get("amount_refunded") or payment.get("status") == "refunded":
            reconcile_payment_refunds(payment["id"])
    order = Order.objects.get(pk=attempt.order_id)
    if order.payment_state == Order.Payment.PENDING and order.reserved_until <= timezone.now():
        if provider_order["status"] == "paid" or any(item["status"] in {"created", "authorized"} for item in payments):
            raise razorpay.GatewayError("unresolved_payment")
        # Re-read the provider order after listing payments before giving up the reservation.
        final_order = razorpay.call(f"orders/{attempt.provider_id}")
        if final_order.get("status") != provider_order["status"] or final_order.get("attempts") != provider_order.get("attempts"):
            raise razorpay.GatewayError("provider_state_changed")
        release(order.pk, Order.Payment.EXPIRED, checked_payments=[item["id"] for item in payments])
    return timedelta(minutes=1 if order.payment_state == Order.Payment.PENDING else 30)


def reconcile_payment_refunds(payment_id):
    refunds = razorpay.collection(f"payments/{payment_id}/refunds")
    for data in refunds:
        apply_refund(payment_id, data)
    return refunds


def reconcile_refund(refund):
    refunds = reconcile_payment_refunds(refund.payment_id)
    refund.refresh_from_db()
    if refund.provider_id:
        return timedelta(minutes=2)
    if refunds:
        raise razorpay.GatewayError("existing_refund_requires_review")
    data = razorpay.call(f"payments/{refund.payment_id}/refund", body={"amount": refund.amount},
                         headers={"X-Refund-Idempotency": str(refund.pk)})
    apply_refund(refund.payment_id, data)
    return timedelta(minutes=2)


def process_event(event):
    if event.kind.startswith("refund."):
        payment = razorpay.call(f"payments/{event.payment}")
        if payment.get("id") != event.payment:
            raise razorpay.GatewayError("provider_payment_mismatch")
        attempt = CheckoutAttempt.objects.filter(provider_id=payment.get("order_id")).exclude(provider_id=None).first()
        if not attempt:
            raise razorpay.GatewayError("unmatched_provider_order")
        apply_payment(attempt.order_id, payment)
        data = razorpay.call(f"payments/{event.payment}/refunds/{event.refund}")
        if data.get("id") != event.refund:
            raise razorpay.GatewayError("provider_refund_mismatch")
        apply_refund(event.payment, data)
    else:
        attempt = CheckoutAttempt.objects.filter(provider_id=event.provider_order).first()
        if not attempt:
            raise razorpay.GatewayError("unmatched_provider_order")
        data = razorpay.call(f"payments/{event.payment}")
        if data.get("id") != event.payment:
            raise razorpay.GatewayError("provider_payment_mismatch")
        apply_payment(attempt.order_id, data)
    return timedelta()


def deliver_email(email):
    if send_mail(email.subject, email.body, None, [email.recipient]) != 1:
        raise RuntimeError("Email delivery was not accepted")
    return timedelta()


@transaction.atomic
def claim(queryset):
    now = timezone.now()
    row = queryset.select_for_update(skip_locked=True, of=("self",)).filter(next_check__lte=now, retries__lt=MAX_RETRIES).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now),
    ).order_by("next_check", "pk").first()
    if row:
        row.lease_until = now + timedelta(minutes=5)
        row.save(update_fields=["lease_until"])
    return row


def drain(queryset, process, limit, done_field=None):
    for _ in range(limit):
        row = claim(queryset)
        if not row:
            break
        now = timezone.now()
        try:
            interval = process(row)
            updates = {"retries": 0, "next_check": now + interval}
            if done_field:
                updates[done_field] = now
                if isinstance(row, OutboxEmail):
                    updates["body"] = ""
            if hasattr(row, "last_error"):
                updates["last_error"] = ""
        except Exception as error:
            retries = row.retries + 1
            updates = {"retries": retries, "next_check": now + timedelta(minutes=min(2 ** retries, 60))}
            if hasattr(row, "last_error"):
                updates["last_error"] = str(error)[:100] if isinstance(error, razorpay.GatewayError) else type(error).__name__
            if retries in {3, MAX_RETRIES}:
                logger.error("Valoro job %s %s failed (%s/%s): %s", type(row).__name__, row.pk, retries,
                             MAX_RETRIES, updates.get("last_error", type(error).__name__))
        queryset.model.objects.filter(pk=row.pk, lease_until=row.lease_until).update(lease_until=None, **updates)


def run_jobs(limit):
    cutoff = timezone.now() - timedelta(days=WATCH_DAYS)
    drain(CheckoutAttempt.objects.exclude(status="rejected").filter(
        Q(order__payment_state=Order.Payment.PENDING) | Q(order__created_at__gte=cutoff),
    ), reconcile_attempt, limit)
    drain(WebhookEvent.objects.filter(processed_at=None), process_event, limit, "processed_at")
    drain(Refund.objects.exclude(status__in=["processed", "failed"]), reconcile_refund, limit)
    drain(OutboxEmail.objects.filter(sent_at=None), deliver_email, limit, "sent_at")
    RateWindow.objects.filter(expires_at__lt=timezone.now()).delete()
