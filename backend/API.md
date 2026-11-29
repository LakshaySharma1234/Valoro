# Commerce API v1

All paths are under `/api/v1/` and end in `/`. Responses use JSON, UUID public IDs or slugs, ISO 8601 timestamps and integer paise with currency `INR`. State-changing browser requests must include the same-origin session cookies and `X-CSRFToken`. Bootstrap with `GET /csrf/`, which returns `{"csrf_token":"…"}` and issues the CSRF cookie. Read the current cookie before a write because login rotates it. Private responses use `Cache-Control: private, no-store`.

Errors use `{"code":"pin_unserviceable","message":"Delivery is unavailable for this PIN code."}` with `fields` for field validation. Common statuses are 400 for invalid input, 401 for required authentication, 403 for invalid CSRF or signature, 404 for unavailable or unowned records, 409 for checkout conflicts, 429 for throttling and 503 for temporary outages. A 202 on checkout or verification means status is unresolved and should be checked on the order.

| Method and route | Request / response |
| --- | --- |
| GET `/products/` | Optional `search`, `category` slug, `sort` (`featured`, `price-low`, `name`), and integer `page`. Response wraps `results` and `next_page`. The product object includes slug, name, description, nutrition, claims, category, ordered images and variants. Each variant has id, SKU, size, price and available. |
| GET `/products/{slug}/`, `/categories/` | One product, or a paginated list of active categories (slug and name). |
| GET `/cart/` | Session or account cart with id, guest flag, version, count, subtotal, promo, promo_valid, discount, pending_order and items containing line id, quantity, variant and product. |
| POST `/cart/items/` | `{"variant_id":"…","quantity":1}` adds the quantity. |
| PATCH or DELETE `/cart/items/{id}/` | PATCH sets the total `{"quantity":2}`. DELETE removes the stable cart line. Both return the updated cart. |
| PUT or DELETE `/cart/promo/` | PUT accepts `{"code":"…"}`. DELETE clears the promo. Both return the updated cart. |
| POST `/checkout/quotes/`, GET `/checkout/quotes/{id}/` | POST accepts `{"address_id":"…"}` or `{"address":{…}}`. Both responses include id, cart_version, expires_at and breakdown. Breakdown includes items, subtotal, discount, shipping, tax, tax_included and total. |
| POST `/checkout/orders/` | `{"quote_id":"…"}` and an `Idempotency-Key` header (8–80 ASCII letters, digits, hyphens or underscores). Repeating the same request returns its original order. A different quote with the same key conflicts. |
| POST `/orders/{ref}/payment/verify/` | Official Checkout handler fields `razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`. Returns current order detail. |
| GET `/orders/{ref}/`, `/account/orders/` | Order detail requires ownership. Includes ref, timestamps, payment_state, fulfilment_state, refund_state, totals, address and shipment. Payable orders include checkout with public key, provider_order_id, amount and currency. Account history is paginated and omits address and provider fields. |
| POST `/guest-orders/redeem/` | `{"token":"…"}` exchanges a fragment credential for a scoped session and returns `{"ref":"…"}`. Links are one-time, expiring and revocable. |
| GET `/auth/session/` | `{"user":null}` or `{"user":{"email":"…"}}`. |
| POST `/auth/{action}/` | `signup`, `forgot-password` and `resend-verification` accept email. `verify-email` and `reset-password` accept token and password. `login` accepts email and password, rotates the session and combines eligible guest cart lines. `logout` clears the session. |
| GET or POST `/account/addresses/`, GET, PUT or DELETE `/account/addresses/{id}/` | Signed-in address CRUD. List wraps results. POST and PUT take the address object and return it with id. DELETE returns 204. |
| POST `/webhooks/razorpay/` | Raw body signed with the separate webhook secret. Requires `X-Razorpay-Signature` and `X-Razorpay-Event-Id`. Receives supported events into the durable inbox and returns 202. |
| GET `/health/live/`, `/health/ready/` | Minimal liveness and database readiness. |

An address has `name`, `email`, `phone` (Indian mobile number), `street`, `city`, `state`, `pin` (six digits), optional `landmark` and optional `country` defaulting to `IN`. For signed-in checkout the order contact email comes from the verified account.
