"""Local test harness for the real Django browser API, with a synthetic gateway."""
import os
import sys

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
django.setup()

from django.conf import settings
from django.core.management import execute_from_command_line

from commerce import razorpay
from commerce.models import CheckoutAttempt

if not settings.DEVELOPMENT or not settings.DATABASES["default"]["NAME"].endswith("_browser") or settings.RAZORPAY_KEY_ID or settings.RAZORPAY_KEY_SECRET:
    raise SystemExit("Use an isolated _browser database, development settings and blank Razorpay keys.")
settings.RAZORPAY_KEY_ID = "rzp_test_browser"
settings.RAZORPAY_KEY_SECRET = "synthetic-browser-signatures"

def fake_razorpay(path, *, body=None, query=None, headers=None):
    if path == "orders" and body:
        return {**body, "id": "order_" + body["receipt"][3:]}
    if path.startswith("payments/pay_"):
        payment_id = path.split("/")[1]
        attempt = CheckoutAttempt.objects.get(provider_id="order_" + payment_id.rsplit("Test", 1)[1])
        payment = {"id": payment_id, "order_id": attempt.provider_id, "status": "captured",
                   "amount": attempt.order.breakdown["total"], "currency": "INR"}
        if payment_id.startswith("pay_PendingTest"):
            payment["status"] = "authorized"
        if payment_id.startswith("pay_FailedTest"):
            payment["status"] = "failed"
        return payment
    raise razorpay.GatewayError("unexpected_test_gateway_call")


razorpay.call = fake_razorpay
execute_from_command_line(["manage.py", *sys.argv[1:]])
