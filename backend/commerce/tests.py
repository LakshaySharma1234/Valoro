import hashlib
import hmac
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import razorpay
from .accounts import send_link
from .cart import create_quote, round_ratio
from .errors import Problem
from .jobs import reconcile_attempt, reconcile_refund, run_jobs
from .models import AccessToken, Cart, CartLine, CheckoutAttempt, Order, OutboxEmail, Payment, Quote, Refund, StockAdjustment, StorePolicy, User, Variant, WebhookEvent
from .payments import apply_payment, apply_refund, attach_provider_order, prepare_order, release, request_refund, return_stock, ship_order

ADDRESS = {
    "name": "Test Buyer", "email": "buyer@example.test", "phone": "+919000000000",
    "street": "Synthetic test address", "city": "New Delhi", "state": "Delhi", "pin": "110001", "country": "IN",
}
API = "/api/v1/"
KEY = "synthetic-api-secret"
WEBHOOK = "synthetic-webhook-secret"


def signature(secret, content):
    return hmac.new(secret.encode(), content, hashlib.sha256).hexdigest()


def seed():
    call_command("seed_demo", stdout=StringIO())


def add(client, sku="DEMO-CLASSIC", quantity=1, **headers):
    return client.post(API + "cart/items/", {"variant_id": str(Variant.objects.get(sku=sku).pk), "quantity": quantity},
                       content_type="application/json", **headers)


def post(client, route, body, **headers):
    return client.post(API + route, body, content_type="application/json", **headers)


def known_order(attempt, status="created"):
    return {"id": "order_" + attempt.pk.hex, "receipt": attempt.receipt, "amount": attempt.order.breakdown["total"],
            "currency": "INR", "status": status, "attempts": 0}


def provider_payment(order, state="captured", payment_id="pay_synthetic"):
    provider_id = CheckoutAttempt.objects.get(order=order).provider_id
    return {"id": payment_id, "order_id": provider_id, "status": state, "amount": order.breakdown["total"], "currency": "INR"}


@override_settings(DEVELOPMENT=True, CHECKOUT_ENABLED=True, RAZORPAY_KEY_ID="rzp_test_synthetic",
                   RAZORPAY_KEY_SECRET=KEY, RAZORPAY_WEBHOOK_SECRET=WEBHOOK)
class CommerceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def setUp(self):
        self.client = Client()

    def quote(self, client=None):
        client = client or self.client
        result = post(client, "checkout/quotes/", {"address": ADDRESS})
        self.assertEqual(result.status_code, 201, result.content)
        return result.json()

    def pending(self, quantity=1):
        self.assertEqual(add(self.client, quantity=quantity).status_code, 200)
        quote = self.quote()
        with patch("commerce.razorpay.call") as call:
            call.side_effect = lambda *args, **kwargs: known_order(CheckoutAttempt.objects.get(order__quote_id=quote["id"]))
            result = post(self.client, "checkout/orders/", {"quote_id": quote["id"]}, HTTP_IDEMPOTENCY_KEY="first_checkout")
        self.assertEqual(result.status_code, 201, result.content)
        return Order.objects.get(pk=result.json()["ref"]), quote

    def test_anonymous_and_account_csrf_session_rotation_and_cart_merge(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(add(client).status_code, 403)
        self.assertEqual(post(client, "auth/signup/", {"email": "a@example.test"}).status_code, 403)
        csrf = client.get(API + "csrf/").json()["csrf_token"]
        self.assertEqual(add(client, quantity=2, HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        session_before = client.cookies["sessionid"].value
        user = User.objects.create_user("  A@EXAMPLE.TEST  ", "Fennel-basket-71", verified_at=timezone.now())
        self.assertEqual(post(client, "auth/login/", {"email": user.email, "password": "Fennel-basket-71"},
                              HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        self.assertNotEqual(client.cookies["sessionid"].value, session_before)
        self.assertEqual(client.get(API + "cart/").json()["count"], 2)
        self.assertTrue(client.get(API + "cart/").has_header("Cache-Control"))
        self.assertEqual(add(client, HTTP_X_CSRFTOKEN=csrf).status_code, 403)
        csrf = client.get(API + "csrf/").json()["csrf_token"]
        self.assertEqual(add(client, HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        self.assertEqual(client.get(API + "cart/").json()["count"], 3)

    def test_account_email_links_reset_and_address_ownership(self):
        email = "account@example.test"
        self.assertEqual(post(self.client, "auth/signup/", {"email": email}).status_code, 200)
        user = User.objects.get(email=email)
        self.assertFalse(user.has_usable_password())
        token = OutboxEmail.objects.latest("pk").body.split("#")[1].split()[0]
        data = {"token": token, "password": "Cumin-mortar-502"}
        self.assertEqual(post(self.client, "auth/verify-email/", data).status_code, 200)
        self.assertEqual(post(self.client, "auth/verify-email/", data).status_code, 400)
        self.assertEqual(post(self.client, "auth/login/", {"email": email, "password": data["password"]}).status_code, 200)
        saved = post(self.client, "account/addresses/", ADDRESS).json()
        self.assertEqual(saved["email"], email)
        other = Client()
        other.force_login(User.objects.create_user("other@example.test", "Another-pass-897"))
        self.assertEqual(other.get(API + f"account/addresses/{saved['id']}/").status_code, 404)
        self.assertEqual(post(other, "checkout/quotes/", {"address_id": saved["id"]}).status_code, 404)
        self.assertEqual(post(self.client, "auth/forgot-password/", {"email": email}).status_code, 200)
        reset = OutboxEmail.objects.latest("pk").body.split("#")[1].split()[0]
        self.assertEqual(post(self.client, "auth/reset-password/", {"token": reset, "password": "Fennel-tin-86"}).status_code, 200)
        self.assertEqual(self.client.get(API + "account/orders/").status_code, 401)

    def test_quoted_tax_shipping_discount_and_validation(self):
        self.assertEqual(round_ratio(1, 2), 1)
        self.assertEqual(add(self.client, quantity=21).status_code, 400)
        self.assertEqual(add(self.client, quantity=3).status_code, 200)
        self.assertEqual(post(self.client, "checkout/quotes/", {"address": {**ADDRESS, "pin": "999999"}}).json()["code"],
                         "pin_unserviceable")
        self.assertEqual(post(self.client, "checkout/quotes/", {"address": {**ADDRESS, "phone": "123"}}).status_code, 400)
        self.assertEqual(self.client.put(API + "cart/promo/", {"code": "demo10"}, content_type="application/json").status_code, 200)
        breakdown = self.quote()["breakdown"]
        self.assertEqual((breakdown["subtotal"], breakdown["discount"], breakdown["shipping"], breakdown["tax"], breakdown["total"]),
                         (104700, 10470, 6500, 4797, 100730))
        StorePolicy.objects.update(prices_include_tax=False, free_shipping_threshold=94000)
        breakdown = self.quote()["breakdown"]
        self.assertEqual((breakdown["shipping"], breakdown["tax"], breakdown["total"]), (0, 4712, 98942))

    def test_stale_quotes_changed_prices_and_inactive_variants(self):
        add(self.client)
        quote = self.quote()
        Variant.objects.filter(sku="DEMO-CLASSIC").update(price=41900)
        result = post(self.client, "checkout/orders/", {"quote_id": quote["id"]}, HTTP_IDEMPOTENCY_KEY="price_changed")
        self.assertEqual(result.json()["code"], "quote_changed")
        quote = self.quote()
        Variant.objects.filter(sku="DEMO-CLASSIC").update(active=False)
        result = post(self.client, "checkout/orders/", {"quote_id": quote["id"]}, HTTP_IDEMPOTENCY_KEY="stock_changed")
        self.assertEqual(result.json()["code"], "stock_changed")
        Variant.objects.filter(sku="DEMO-CLASSIC").update(active=True)
        order_cart = Cart.objects.get()
        Quote.objects.filter(pk=quote["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(post(self.client, "checkout/orders/", {"quote_id": quote["id"]},
                              HTTP_IDEMPOTENCY_KEY="expired_quote").json()["code"], "quote_stale")
        self.assertEqual(order_cart.version, 1)

    def test_idempotency_and_no_second_attempt_while_provider_is_uncertain(self):
        add(self.client)
        quote, other = self.quote(), self.quote()
        with patch("commerce.razorpay.call", side_effect=razorpay.GatewayError("timeout")) as gateway:
            for key in ("first_checkout", "first_checkout", "second_checkout"):
                result = post(self.client, "checkout/orders/", {"quote_id": quote["id"]}, HTTP_IDEMPOTENCY_KEY=key)
                self.assertEqual(result.status_code, 202, result.content)
            gateway.assert_called_once()
        order = Order.objects.get()
        self.assertEqual(order.attempt.status, "uncertain")
        self.assertEqual(post(self.client, "checkout/orders/", {"quote_id": other["id"]},
                              HTTP_IDEMPOTENCY_KEY="first_checkout").json()["code"], "idempotency_conflict")
        self.assertEqual(post(self.client, "checkout/orders/", {"quote_id": other["id"]},
                              HTTP_IDEMPOTENCY_KEY="new_checkout").json()["code"], "checkout_active")
        with patch("commerce.razorpay.call", side_effect=[
            {"items": [known_order(order.attempt)]}, known_order(order.attempt), {"items": []},
        ]):
            reconcile_attempt(order.attempt)
        self.assertIsNotNone(CheckoutAttempt.objects.get(order=order).provider_id)
        self.assertEqual(Order.objects.count(), 1)

    def test_callback_signature_and_capture_preserve_later_quantities(self):
        order, _ = self.pending(2)
        variant = Variant.objects.get(sku="DEMO-CLASSIC")
        self.assertEqual(variant.reserved, 2)
        self.assertEqual(add(self.client, quantity=1).status_code, 200)
        route = f"orders/{order.pk}/payment/verify/"
        body = {"razorpay_order_id": order.attempt.provider_id, "razorpay_payment_id": "pay_synthetic",
                "razorpay_signature": "0" * 64}
        with patch("commerce.razorpay.call") as gateway:
            self.assertEqual(post(self.client, route, body).status_code, 403)
            gateway.assert_not_called()
        body["razorpay_signature"] = signature(KEY, f"{order.attempt.provider_id}|pay_synthetic".encode())
        for override in ({"amount": 100}, {"currency": "USD"}, {"status": "authorized"}):
            with patch("commerce.razorpay.call", return_value={**provider_payment(order), **override}):
                response = post(self.client, route, body)
                self.assertEqual(response.status_code, 202)
                self.assertNotIn("checkout", response.json())
        with patch("commerce.razorpay.call", return_value=provider_payment(order)):
            self.assertEqual(post(self.client, route, body).json()["payment_state"], "paid")
            self.assertEqual(post(self.client, route, body).json()["payment_state"], "paid")
        variant.refresh_from_db()
        self.assertEqual((variant.stock, variant.reserved, CartLine.objects.get().quantity), (28, 0, 1))
        self.assertEqual(StockAdjustment.objects.filter(order=order, delta=-2).count(), 1)
        self.assertEqual(OutboxEmail.objects.filter(subject="Valoro order confirmed").count(), 1)

    def test_signed_webhook_inbox_survives_missing_callback_and_older_failure(self):
        order, _ = self.pending()
        path = API + "webhooks/razorpay/"
        data = {"event": "payment.captured", "payload": {"payment": {"entity": {
            "id": "pay_synthetic", "order_id": order.attempt.provider_id, "email": "discard@example.test",
        }}}}
        raw = json.dumps(data).encode()
        self.assertEqual(self.client.post(path, raw, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE="invalid").status_code, 403)
        for _ in range(2):
            self.assertEqual(self.client.post(path, raw, content_type="application/json",
                                             HTTP_X_RAZORPAY_SIGNATURE=signature(WEBHOOK, raw),
                                             HTTP_X_RAZORPAY_EVENT_ID="evt_synthetic").status_code, 202)
        self.assertEqual(WebhookEvent.objects.count(), 1)
        with patch("commerce.razorpay.call", return_value=provider_payment(order)):
            run_jobs(10)
        order.refresh_from_db()
        self.assertIsNotNone(WebhookEvent.objects.get().processed_at)
        self.assertEqual(order.payment_state, "paid")
        apply_payment(order.pk, provider_payment(order, "failed"))
        self.assertEqual(Payment.objects.get().status, "captured")

    def test_expiry_late_capture_extra_capture_and_recreated_cart_line(self):
        order, _ = self.pending()
        CheckoutAttempt.objects.filter(order=order).update(next_check=timezone.now())
        Order.objects.filter(pk=order.pk).update(reserved_until=timezone.now() - timedelta(seconds=1))
        with patch("commerce.razorpay.call", side_effect=[
            known_order(order.attempt), {"items": []}, known_order(order.attempt),
        ]):
            reconcile_attempt(CheckoutAttempt.objects.get(order=order))
        order.refresh_from_db()
        self.assertEqual(order.payment_state, "expired")
        CartLine.objects.get().delete()
        add(self.client)
        apply_payment(order.pk, provider_payment(order))
        self.assertEqual(CartLine.objects.get().quantity, 1)
        apply_payment(order.pk, provider_payment(order, payment_id="pay_extra"))
        order.refresh_from_db()
        self.assertEqual(order.primary_payment_id, "pay_synthetic")
        self.assertEqual(Refund.objects.get().payment_id, "pay_extra")
        self.assertEqual(StockAdjustment.objects.filter(order=order, delta=-1).count(), 1)

    def test_late_capture_without_available_stock_records_refund(self):
        order, _ = self.pending()
        release(order.pk, Order.Payment.EXPIRED)
        Variant.objects.filter(sku="DEMO-CLASSIC").update(stock=0)
        apply_payment(order.pk, provider_payment(order))
        order.refresh_from_db()
        self.assertEqual(order.exception, "late_capture_no_stock")
        self.assertEqual(Refund.objects.get().amount, order.breakdown["total"])
        with self.assertRaises(Problem):
            ship_order(order.pk, "Test Courier", "TEST", "")

    def test_scoped_guest_link_replay_expiry_and_revocation(self):
        order, _ = self.pending()
        token = OutboxEmail.objects.get(subject="Your Valoro order status").body.split("#")[1].split()[0]
        stranger = Client()
        route = f"orders/{order.pk}/"
        self.assertEqual(stranger.get(API + route).status_code, 404)
        self.assertEqual(post(stranger, "guest-orders/redeem/", {"token": token}).status_code, 200)
        self.assertEqual(stranger.get(API + route).status_code, 200)
        self.assertEqual(post(Client(), "guest-orders/redeem/", {"token": token}).status_code, 400)
        AccessToken.objects.filter(order=order).update(revoked_at=timezone.now())
        self.assertEqual(stranger.get(API + route).status_code, 404)
        send_link(ADDRESS["email"], "guest", "guest-order", -1, order=order)
        expired = OutboxEmail.objects.latest("pk").body.split("#")[1].split()[0]
        self.assertEqual(post(stranger, "guest-orders/redeem/", {"token": expired}).status_code, 400)

    def test_refund_permissions_idempotency_timeout_and_shipped_return(self):
        order, _ = self.pending()
        apply_payment(order.pk, provider_payment(order))
        ship_order(order.pk, "Test Courier", "TEST-123", "https://courier.example.test/")
        staff = User.objects.create_user("staff@example.test", "Long-pass-771", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="view_order"))
        self.client.force_login(staff)
        self.assertEqual(self.client.post(f"/admin/commerce/order/{order.pk}/operation/refund/",
                                          {"reason": "Returned"}).status_code, 403)
        staff.user_permissions.add(*Permission.objects.filter(codename__in=["issue_refund", "manage_inventory"]))
        staff = User.objects.get(pk=staff.pk)
        refund, created = request_refund(order.pk, staff, "Returned")
        self.assertTrue(created)
        self.assertFalse(request_refund(order.pk, staff, "Duplicate")[1])
        data = {"id": "rfnd_synthetic", "payment_id": refund.payment_id, "amount": refund.amount,
                "currency": "INR", "status": "processed"}
        with patch("commerce.razorpay.call", side_effect=[{"items": []}, razorpay.GatewayError("timeout")]) as gateway:
            with self.assertRaises(razorpay.GatewayError):
                reconcile_refund(refund)
            self.assertEqual(gateway.call_args.kwargs["headers"], {"X-Refund-Idempotency": str(refund.pk)})
        with patch("commerce.razorpay.call", return_value={"items": [data]}) as gateway:
            reconcile_refund(refund)
            gateway.assert_called_once()
        refund.refresh_from_db()
        self.assertEqual(refund.status, "processed")
        apply_refund(refund.payment_id, {**data, "status": "failed"})
        self.assertEqual(Refund.objects.get().status, "processed")
        self.assertEqual(Variant.objects.get(sku="DEMO-CLASSIC").stock, 29)
        return_stock(order.pk, staff, "Return received and inspected")
        self.assertEqual(Variant.objects.get(sku="DEMO-CLASSIC").stock, 30)
        with self.assertRaises(Problem):
            return_stock(order.pk, staff, "Duplicate")

    def test_partial_provider_refund_blocks_fulfilment(self):
        order, _ = self.pending()
        apply_payment(order.pk, provider_payment(order))
        apply_refund("pay_synthetic", {"id": "rfnd_synthetic", "payment_id": "pay_synthetic",
                                       "amount": 100, "currency": "INR", "status": "processed"})
        order.refresh_from_db()
        self.assertEqual(order.exception, "external_partial_refund")
        self.assertFalse(Refund.objects.exists())
        with self.assertRaises(Problem):
            ship_order(order.pk, "Test Courier", "TEST-123", "")

    @override_settings(DEVELOPMENT=False)
    def test_seed_refuses_nondevelopment_settings(self):
        from django.core.management import CommandError
        with self.assertRaisesMessage(CommandError, "only be loaded in development"):
            call_command("seed_demo")


@override_settings(DEVELOPMENT=True, CHECKOUT_ENABLED=True, RAZORPAY_KEY_ID="rzp_test_synthetic", RAZORPAY_KEY_SECRET=KEY)
class ConcurrencyTests(TransactionTestCase):
    def run_parallel(self, tasks):
        barrier = Barrier(len(tasks), timeout=10)

        def worker(task):
            try:
                barrier.wait()
                return task()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            return list(pool.map(worker, tasks))

    def test_independent_carts_cannot_reserve_last_unit(self):
        seed()
        variant = Variant.objects.get(sku="DEMO-CLASSIC")
        Variant.objects.filter(pk=variant.pk).update(stock=1)
        carts = [Cart.objects.create(guest=uuid.uuid4()) for _ in range(2)]
        quotes = []
        for cart in carts:
            CartLine.objects.create(cart=cart, variant=variant, quantity=1)
            quotes.append(create_quote(cart, ADDRESS))

        def attempt(quote):
            try:
                return prepare_order(quote.cart, quote.pk, "concurrent_key")[1]
            except Problem as exc:
                return str(exc.detail["code"])

        results = self.run_parallel([lambda: attempt(quotes[0]), lambda: attempt(quotes[1])])
        self.assertCountEqual(results, [True, "stock_changed"])
        variant.refresh_from_db()
        self.assertEqual((variant.stock, variant.reserved), (1, 1))

    def test_concurrent_callback_and_webhook_consume_once(self):
        seed()
        variant = Variant.objects.get(sku="DEMO-CLASSIC")
        cart = Cart.objects.create(guest=uuid.uuid4())
        CartLine.objects.create(cart=cart, variant=variant, quantity=2)
        quote = create_quote(cart, ADDRESS)
        order, _ = prepare_order(cart, quote.pk, "concurrent_key")
        attach_provider_order(order.attempt, known_order(order.attempt))
        fact = provider_payment(order)
        self.assertEqual(self.run_parallel([lambda: apply_payment(order.pk, fact).payment_state] * 2), ["paid", "paid"])
        variant.refresh_from_db()
        self.assertEqual((variant.stock, variant.reserved), (28, 0))
        self.assertEqual(StockAdjustment.objects.filter(order=order).count(), 1)
        self.assertEqual(OutboxEmail.objects.filter(subject="Valoro order confirmed").count(), 1)
