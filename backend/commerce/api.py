import json
import logging
import re

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import OperationalError, connection, transaction
from django.db.models import Min, Q
from django.http import JsonResponse
from django.middleware.csrf import get_token as csrf_token
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import MethodNotAllowed, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler as drf_exception_handler

from . import razorpay
from .accounts import consume_token, get_token, rate_limit, send_link, token_digest
from .cart import cart_public, change_line, change_promo, create_quote, current_cart, product_public, published_products
from .errors import Problem
from .models import AccessToken, Address, Cart, Category, Order, Quote, Refund, User, WebhookEvent
from .payments import apply_payment, create_provider_order, observe_callback, prepare_order, valid_id
from .serializers import (
    AddLineInput, CredentialsInput, DeliveryAddress, EmailInput, OrderInput, PasswordTokenInput,
    PaymentInput, PromoInput, QuantityInput, QuoteInput, TokenInput, checked_password, payload,
)

logger = logging.getLogger(__name__)


def exception_handler(exc, context):
    if isinstance(exc, OperationalError):
        logger.error("Valoro database operation unavailable")
        return Response({"code": "service_unavailable", "message": "Please try again shortly."}, status=503)
    response = drf_exception_handler(exc, context)
    if response is None or isinstance(exc, Problem):
        return response
    if isinstance(response.data, dict) and "detail" in response.data:
        response.data = {"code": exc.get_codes() if hasattr(exc, "get_codes") else "request_failed", "message": str(response.data["detail"])}
    else:
        response.data = {"code": "invalid_input", "message": "Check the supplied fields.", "fields": response.data}
    return response


def csrf_failure(request, reason=""):
    return JsonResponse({"code": "csrf_failed", "message": "Reload the page and try again."}, status=403)


class BrowserSession(SessionAuthentication):
    def authenticate(self, request):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            self.enforce_csrf(request)
        user = request._request.user
        return (user, None) if user.is_authenticated and user.is_active else None

    def enforce_csrf(self, request):
        try:
            super().enforce_csrf(request)
        except PermissionDenied:
            raise Problem("csrf_failed", "Reload the page and try again.", 403) from None


class BrowserView(APIView):
    authentication_classes = [BrowserSession]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        add_never_cache_headers(response)
        return response


class CsrfView(BrowserView):
    def get(self, request):
        return Response({"csrf_token": csrf_token(request)})


def live(request):
    return JsonResponse({"status": "ok"})


def ready(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except OperationalError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return live(request)


def paginate(request, queryset, serialize, page_size=24):
    try:
        page = int(request.query_params.get("page", 1))
    except ValueError:
        page = 0
    if not 1 <= page <= 10000:
        raise Problem("invalid_page", "Enter a valid page number.")
    offset = (page - 1) * page_size
    rows = list(queryset[offset:offset + page_size + 1])
    return Response({"results": [serialize(row) for row in rows[:page_size]],
                     "next_page": page + 1 if len(rows) > page_size else None})


class ProductsView(APIView):
    authentication_classes = []

    def get(self, request, slug=None):
        products = published_products()
        if slug:
            product = products.filter(slug=slug).first()
            if not product:
                raise Problem("product_not_found", "This product is unavailable.", 404)
            return Response(product_public(product))
        category = request.query_params.get("category", "")
        search = request.query_params.get("search", "").strip()[:100]
        sort = request.query_params.get("sort", "featured")
        if category:
            products = products.filter(category__slug=category)
        if search:
            products = products.filter(Q(name__icontains=search) | Q(category__name__icontains=search))
        if sort == "price-low":
            products = products.annotate(min_price=Min("variants__price", filter=Q(variants__active=True))).order_by("min_price", "slug")
        elif sort == "name":
            products = products.order_by("name", "slug")
        elif sort == "featured":
            products = products.order_by("position", "slug")
        else:
            raise Problem("invalid_sort", "Choose a supported catalogue sort.")
        return paginate(request, products, product_public)


class CategoriesView(APIView):
    authentication_classes = []

    def get(self, request):
        return paginate(request, Category.objects.filter(active=True).order_by("name", "slug"),
                        lambda row: {"slug": row.slug, "name": row.name})


class CartView(BrowserView):
    def get(self, request):
        cart = current_cart(request)
        data = cart_public(cart)
        if request.user.is_authenticated and not data["pending_order"]:
            owner = Q(user=request.user)
            if guest := request.session.get("guest"):
                owner |= Q(guest=guest)
            order = Order.objects.filter(owner, payment_state=Order.Payment.PENDING).order_by("-created_at").first()
            if order:
                data["pending_order"] = order.pk
        return Response(data)


class CartItemsView(BrowserView):
    def post(self, request, line_id=None):
        if line_id:
            raise MethodNotAllowed(request.method)
        return Response(change_line(current_cart(request), "POST", **payload(AddLineInput, request)))

    def patch(self, request, line_id=None):
        if not line_id:
            raise MethodNotAllowed(request.method)
        return Response(change_line(current_cart(request), "PATCH", line_id=line_id, **payload(QuantityInput, request)))

    def delete(self, request, line_id=None):
        if not line_id:
            raise MethodNotAllowed(request.method)
        return Response(change_line(current_cart(request), "DELETE", line_id=line_id))


class CartPromoView(BrowserView):
    def put(self, request):
        return Response(change_promo(current_cart(request), payload(PromoInput, request)["code"].upper()))

    def delete(self, request):
        return Response(change_promo(current_cart(request), ""))


def account(request):
    if not request.user.is_authenticated:
        raise Problem("authentication_required", "Sign in to continue.", 401)
    return request.user


def quote_public(quote):
    return {"id": quote.pk, "cart_version": quote.version,
            "breakdown": quote.breakdown, "expires_at": quote.expires_at}


class QuotesView(BrowserView):
    def get(self, request, quote_id=None):
        if not quote_id:
            raise MethodNotAllowed(request.method)
        quote = Quote.objects.filter(pk=quote_id, cart=current_cart(request)).first()
        if not quote:
            raise Problem("quote_not_found", "This quote is unavailable. Review delivery again.", 404)
        return Response(quote_public(quote))

    def post(self, request, quote_id=None):
        if quote_id:
            raise MethodNotAllowed(request.method)
        rate_limit(request, "quote", 60)
        data = payload(QuoteInput, request)
        if "address_id" in data:
            saved = Address.objects.filter(user=account(request), pk=data["address_id"]).first()
            if not saved:
                raise Problem("address_not_found", "This saved address is unavailable.", 404)
            address = saved.details
        else:
            address = dict(data["address"])
        if request.user.is_authenticated:
            address["email"] = request.user.email
        quote = create_quote(current_cart(request), address)
        return Response(quote_public(quote), status=201)


def order_public(order, *, detail=True):
    refund = Refund.objects.filter(payment_id=order.primary_payment_id).first() if order.primary_payment_id else None
    shipment = getattr(order, "shipment", None)
    fulfilment = "pending"
    if shipment:
        fulfilment = "shipped"
    elif order.exception or refund:
        fulfilment = "on_hold"
    elif order.paid_at:
        fulfilment = "processing"
    data = {"ref": order.pk, "created_at": order.created_at, "payment_state": order.payment_state,
            "fulfilment_state": fulfilment,
            "refund_state": refund.status if refund else None, "currency": "INR", "total": order.breakdown["total"]}
    if detail:
        data.update({
            "paid_at": order.paid_at, "address": order.address, "breakdown": order.breakdown,
            "reserved_until": order.reserved_until,
            "shipment": ({"courier": shipment.courier, "tracking_number": shipment.tracking_number,
                          "tracking_url": shipment.tracking_url, "shipped_at": shipment.shipped_at} if shipment else None),
        })
        if (order.payment_state == Order.Payment.PENDING and order.reserved_until > timezone.now()
                and settings.CHECKOUT_ENABLED and order.attempt.provider_id
                and not order.payments.filter(status__in=["created", "authorized", "captured", "refunded"]).exists()):
            data["checkout"] = {"key": settings.RAZORPAY_KEY_ID, "provider_order_id": order.attempt.provider_id,
                                "amount": order.breakdown["total"], "currency": "INR"}
    return data


def owned_order(request, ref):
    owned = Q(pk__in=[])
    if request.user.is_authenticated:
        owned |= Q(user=request.user)
    if guest := request.session.get("guest"):
        owned |= Q(guest=guest)
    if digest := request.session.get("guest_orders", {}).get(str(ref)):
        if AccessToken.objects.filter(
            pk=digest, kind="guest", order_id=ref, used_at__isnull=False, revoked_at=None,
            expires_at__gt=timezone.now(),
        ).exists():
            owned |= Q(pk=ref)
    order = Order.objects.filter(owned, pk=ref).select_related("attempt", "shipment").first()
    if not order:
        raise Problem("order_not_found", "This order is unavailable in your current session.", 404)
    return order


class CreateOrderView(BrowserView):
    def post(self, request):
        rate_limit(request, "checkout", 30)
        key = request.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key):
            raise Problem("idempotency_key_required", "Supply a valid Idempotency-Key header.")
        cart = current_cart(request)
        order, created = prepare_order(cart, payload(OrderInput, request)["quote_id"], key, guest=request.session.get("guest"))
        if created:
            order = create_provider_order(order)
        data = order_public(order)
        return Response(data, status=202 if order.payment_state == Order.Payment.PENDING and "checkout" not in data else 201 if created else 200)


class OrderView(BrowserView):
    def get(self, request, ref):
        rate_limit(request, "order_read", 240)
        return Response(order_public(owned_order(request, ref)))


class VerifyPaymentView(BrowserView):
    def post(self, request, ref):
        rate_limit(request, "verify_payment", 45)
        order = owned_order(request, ref)
        data = payload(PaymentInput, request)
        provider_id = order.attempt.provider_id
        payment_id = data["razorpay_payment_id"]
        if not provider_id or provider_id != data["razorpay_order_id"] or not razorpay.matches_signature(
            settings.RAZORPAY_KEY_SECRET, f"{provider_id}|{payment_id}".encode(), data["razorpay_signature"],
        ):
            raise Problem("invalid_payment_signature", "Payment could not be verified.", 403)
        try:
            observe_callback(order.pk, payment_id)
            verified = razorpay.call(f"payments/{payment_id}")
            if verified.get("id") != payment_id:
                raise razorpay.GatewayError("provider_payment_mismatch")
            order = apply_payment(order.pk, verified)
        except razorpay.GatewayError as error:
            logger.warning("Callback verification pending for %s: %s", order.pk, error)
            return Response(order_public(Order.objects.get(pk=order.pk)), status=202)
        return Response(order_public(order), status=202 if order.payment_state == Order.Payment.PENDING else 200)


class GuestOrderView(BrowserView):
    def post(self, request):
        rate_limit(request, "guest_redeem", 20)
        raw = payload(TokenInput, request)["token"]
        with transaction.atomic():
            token = get_token(raw, "guest")
            consume_token(token)
            grants = request.session.get("guest_orders", {})
            request.session["guest_orders"] = {**dict(list(grants.items())[-19:]), str(token.order_id): token.pk}
            request.session.save()
        return Response({"ref": token.order_id})


class AccountOrdersView(BrowserView):
    def get(self, request):
        user = account(request)
        orders = Order.objects.filter(user=user).select_related("shipment").order_by("-created_at", "pk")
        return paginate(request, orders, lambda order: order_public(order, detail=False))


class AddressView(BrowserView):
    def get(self, request, address_id=None):
        rows = Address.objects.filter(user=account(request)).order_by("pk")
        if address_id:
            row = rows.filter(pk=address_id).first()
            if not row:
                raise Problem("address_not_found", "This saved address is unavailable.", 404)
            return Response({"id": row.pk, **row.details})
        return Response({"results": [{"id": row.pk, **row.details} for row in rows]})

    def post(self, request, address_id=None):
        if address_id:
            raise MethodNotAllowed(request.method)
        user = account(request)
        data = dict(payload(DeliveryAddress, request), email=user.email)
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            if Address.objects.filter(user=user).count() >= 20:
                raise Problem("address_limit", "An account can save up to 20 addresses.")
            row = Address.objects.create(user=user, details=data)
        return Response({"id": row.pk, **row.details}, status=201)

    def put(self, request, address_id=None):
        if not address_id:
            raise MethodNotAllowed(request.method)
        user = account(request)
        data = dict(payload(DeliveryAddress, request), email=user.email)
        if not Address.objects.filter(user=user, pk=address_id).update(details=data):
            raise Problem("address_not_found", "This saved address is unavailable.", 404)
        return Response({"id": address_id, **data})

    def delete(self, request, address_id=None):
        if not address_id:
            raise MethodNotAllowed(request.method)
        if not Address.objects.filter(user=account(request), pk=address_id).delete()[0]:
            raise Problem("address_not_found", "This saved address is unavailable.", 404)
        return Response(status=204)


class AuthView(BrowserView):
    def get(self, request, action="session"):
        if action != "session":
            raise Problem("method_not_allowed", "Use POST for this action.", 405)
        return Response({"user": {"email": request.user.email} if request.user.is_authenticated else None})

    def post(self, request, action):
        if action == "logout":
            logout(request)
            return Response({"user": None})
        if action == "login":
            rate_limit(request, action, 15)
            data = payload(CredentialsInput, request)
            user = authenticate(request, username=data["email"], password=data["password"])
            if not user or not user.verified_at:
                raise Problem("invalid_login", "Check your credentials and verify your email before signing in.", 401)
            login(request, user)
            request.user = user
            current_cart(request)
            return Response({"user": {"email": user.email}})
        if action in {"signup", "resend-verification", "forgot-password"}:
            rate_limit(request, "account_email", 10)
            email = payload(EmailInput, request)["email"]
            with transaction.atomic():
                user = User.objects.select_for_update().filter(email=email).first()
                if action == "signup" and not user:
                    user, _ = User.objects.get_or_create(email=email, defaults={"password": "!"})
                if user and user.is_active:
                    if action in {"signup", "resend-verification"} and not user.verified_at:
                        send_link(email, "verify", "verify-email", 24, user=user)
                    elif action == "forgot-password" and user.verified_at:
                        send_link(email, "reset", "reset-password", 1, user=user)
            return Response({"message": "If this email is eligible, you’ll receive a link shortly."})
        if action in {"verify-email", "reset-password"}:
            rate_limit(request, "account_credentials", 15)
            data = payload(PasswordTokenInput, request)
            kind = "verify" if action == "verify-email" else "reset"
            with transaction.atomic():
                user_id = AccessToken.objects.filter(pk=token_digest(data["token"])).values_list("user_id", flat=True).first()
                user = User.objects.select_for_update().filter(pk=user_id).first()
                token = get_token(data["token"], kind)
                if not user or not user.is_active or (kind == "verify" and user.verified_at):
                    raise Problem("invalid_link", "This link has expired or has already been used.")
                checked_password(data["password"], user)
                user.set_password(data["password"])
                if kind == "verify":
                    user.verified_at = timezone.now()
                user.save(update_fields=["password", "verified_at"])
                consume_token(token)
                AccessToken.objects.filter(user=user, kind=kind, used_at=None, revoked_at=None).update(revoked_at=timezone.now())
            return Response({"message": "Password saved. You can now sign in."})
        raise Problem("not_found", "This authentication action does not exist.", 404)


class WebhookView(APIView):
    authentication_classes = []

    def post(self, request):
        if not settings.RAZORPAY_WEBHOOK_SECRET:
            raise Problem("webhook_unconfigured", "Webhook is temporarily unavailable.", 503)
        raw = request.body
        if not razorpay.matches_signature(settings.RAZORPAY_WEBHOOK_SECRET, raw, request.headers.get("X-Razorpay-Signature", "")):
            raise Problem("invalid_webhook_signature", "Invalid signature.", 403)
        try:
            data = json.loads(raw)
            kind = data["event"]
            if kind not in {"payment.captured", "payment.failed", "refund.created", "refund.processed", "refund.failed"}:
                return Response(status=204)
            event_id = request.headers.get("X-Razorpay-Event-Id", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", event_id):
                raise ValueError
            if kind.startswith("refund."):
                entity = data["payload"]["refund"]["entity"]
                fields = {"refund": entity["id"], "payment": entity["payment_id"]}
                valid = valid_id(fields["refund"], "rfnd")
            else:
                entity = data["payload"]["payment"]["entity"]
                # Failed payments that were never associated with a Razorpay order are outside this integration.
                if kind == "payment.failed" and not entity.get("order_id"):
                    return Response(status=204)
                fields = {"payment": entity["id"], "provider_order": entity["order_id"]}
                valid = valid_id(fields["provider_order"], "order")
            if not valid or not valid_id(fields["payment"], "pay"):
                raise ValueError
        except (KeyError, ValueError, TypeError, UnicodeError):
            raise Problem("invalid_webhook", "Invalid webhook envelope.") from None
        WebhookEvent.objects.get_or_create(pk=event_id, defaults={"kind": kind, **fields})
        return Response(status=202)
