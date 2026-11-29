import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .errors import Problem
from .models import AccessToken, OutboxEmail, RateWindow


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def send_link(email, kind, route, hours, *, user=None, order=None):
    token = secrets.token_urlsafe(32)
    AccessToken.objects.create(digest=token_digest(token), kind=kind, user=user, order=order,
                               expires_at=timezone.now() + timedelta(hours=hours))
    subjects = {
        "verify": "Verify your Valoro email",
        "reset": "Reset your Valoro password",
        "guest": "Your Valoro order status",
    }
    OutboxEmail.objects.create(recipient=email, subject=subjects[kind],
                               body=f"{subjects[kind]}\n\n{settings.PUBLIC_ORIGIN}/{route}#{token}\n\n"
                                    f"This link expires in {hours} hours and can be redeemed once.")


def get_token(raw, kind):
    token = AccessToken.objects.select_for_update().filter(
        pk=token_digest(raw), kind=kind, used_at=None, revoked_at=None, expires_at__gt=timezone.now(),
    ).first()
    if not token:
        raise Problem("invalid_link", "This link has expired or has already been used.")
    return token


def consume_token(token):
    token.used_at = timezone.now()
    token.save(update_fields=["used_at"])


def rate_limit(request, action, limit, minutes=10):
    address = request.META.get("REMOTE_ADDR", "")
    if not settings.DEVELOPMENT:
        address = request.headers.get("X-Valoro-Client-IP", address)
    width = minutes * 60
    now = timezone.now()
    period = int(now.timestamp()) // width
    key = token_digest(f"{action}:{address}:{period}")
    with transaction.atomic():
        row, _ = RateWindow.objects.select_for_update().get_or_create(
            key=key, defaults={"expires_at": now + timedelta(minutes=minutes)},
        )
        limited = row.count >= limit
        if not limited:
            row.count += 1
            row.save(update_fields=["count"])
    if limited:
        raise Problem("rate_limited", "Too many requests. Try again in a few minutes.", 429)
