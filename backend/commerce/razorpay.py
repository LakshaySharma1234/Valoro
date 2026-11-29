import base64
import hashlib
import hmac
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from django.conf import settings


class GatewayError(Exception):
    def __init__(self, code, *, rejected=False):
        super().__init__(code)
        self.rejected = rejected


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def matches_signature(secret, body, signature):
    return bool(secret and signature and signature.isascii() and hmac.compare_digest(
        hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), signature,
    ))


def configured():
    return bool(settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET)


def call(path, *, body=None, query=None, headers=None):
    if not configured():
        raise GatewayError("gateway_unconfigured")
    credentials = base64.b64encode(f"{settings.RAZORPAY_KEY_ID}:{settings.RAZORPAY_KEY_SECRET}".encode()).decode()
    url = f"https://api.razorpay.com/v1/{path}"
    if query:
        url += f"?{urlencode(query)}"
    request = Request(url, data=json.dumps(body).encode() if body is not None else None,
                      headers={"Authorization": f"Basic {credentials}", "Content-Type": "application/json", **(headers or {})})
    try:
        with build_opener(NoRedirect()).open(request, timeout=8) as response:
            data = json.loads(response.read(1024 * 1024))
            if not isinstance(data, dict):
                raise GatewayError("gateway_invalid_response")
            return data
    except HTTPError as exc:
        raise GatewayError(f"gateway_http_{exc.code}", rejected=exc.code in {400, 401, 403, 422}) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise GatewayError("gateway_unavailable") from None


def collection(path, **query):
    first = call(path, query={**query, "count": 100}).get("items")
    if not isinstance(first, list) or not all(isinstance(item, dict) for item in first):
        raise GatewayError("gateway_invalid_collection")
    if len(first) >= 100:
        raise GatewayError("gateway_collection_requires_review")
    return first
