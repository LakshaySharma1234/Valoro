# Valoro staging, production and recovery

## Environment setup

Provision a public HTTPS hostname and managed PostgreSQL per environment. Use independent database credentials, Django signing secrets, SMTP accounts or credentials, Razorpay merchant mode and webhook secrets, and media volumes. The deployment example uses private Django and Next.js containers behind Caddy. For a managed container platform, build using the same Dockerfiles, mount durable shared media at `/srv/valoro/media`, and map the routes in the supplied Caddy configuration. Back up the media volume along with the database.

Required server configuration goes in a private environment file or the platform's secret store.

| Variables | Values |
| --- | --- |
| `VALORO_ENV`, `PUBLIC_ORIGIN`, `DJANGO_SECRET_KEY` | Use `staging` or `production`, the exact public HTTPS origin, and a generated secret of at least 50 characters. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | Managed PostgreSQL credentials and network address. Use `POSTGRES_SSLMODE=verify-full` and set `POSTGRES_SSLROOTCERT` to your mounted CA when required. |
| `DEFAULT_FROM_EMAIL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Verified sender and SMTP with STARTTLS. |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Environment-specific values. Staging uses Razorpay Test Mode. |
| `CHECKOUT_ENABLED`, `RESERVATION_MINUTES` | Start with checkout disabled and a 15-minute reservation window. |

Only ingress should be public. At direct ingress Caddy overwrites Django's trusted protocol and client address headers. When using a load balancer or CDN, configure its trusted proxy CIDRs and update the client IP header to use Caddy's validated client IP. Verify that the ingress rejects bypass traffic and that rate limits identify the client. Keep API/account responses private and bypass CDN caching for `/api/` and `/admin/`. Never log browser request bodies, payment credentials or raw webhook bodies.

## Example deployment commands

From the repository root, set `VALORO_DOMAIN` and `VALORO_SERVER_ENV_FILE` for the intended environment. Restrict access to the server environment file. Use a distinct Compose project name per environment if running multiple stacks.

```bash
docker compose -f deploy/compose.yaml build
docker compose -f deploy/compose.yaml run --rm django python manage.py check --deploy --fail-level WARNING
docker compose -f deploy/compose.yaml run --rm django python manage.py migrate
docker compose -f deploy/compose.yaml run --rm django python manage.py collectstatic --noinput
docker compose -f deploy/compose.yaml run --rm django python manage.py createsuperuser
docker compose -f deploy/compose.yaml up -d
```

Create a managed recurring job every minute using the same Django image and environment, with command `python manage.py reconcile_commerce`. Use the equivalent Compose command for a scheduler on the ingress host. Configure your scheduler to avoid overlapping whole runs where possible. The individual jobs use PostgreSQL claim leases and can recover when a worker exits. Capacity-plan `--limit` based on queue age and run duration. Make sure migration and collectstatic succeed before switching traffic. Keep outbound access to Razorpay and SMTP and monitor both health endpoints through ingress.

## Stage a purchase

1. Add approved or explicitly synthetic staging catalogue products, variants, photos, stock, exact PIN rates, tax rates, free-shipping threshold if applicable and approved invoice details. Production staging data and launch policy are managed through Django Admin. The demo seed command is development-only.
2. Confirm the Test Mode account uses automatic capture. Register `https://<staging-host>/api/v1/webhooks/razorpay/` in the Test Mode Dashboard with its dedicated secret. Subscribe to `payment.captured`, `payment.failed`, `refund.created`, `refund.processed` and `refund.failed`.
3. Confirm HTTPS, admin static files, media, database readiness, signup and reset delivery. Enable checkout in staging. Buy an item as a guest and again with a signed-in account. Compare provider amount and state with Django Admin, stock, cart quantities and order history.
4. Make another test payment and close the browser before the callback completes. Confirm the webhook inbox or scheduler finalizes it, then redeem the emailed guest link in a different browser. Verify a cancellation or authorization keeps the order pending until Razorpay supplies a final state.
5. Request a finance refund from the order admin, verify gateway status and confirm order history updates. Verify the shipping permission, tracking email and one-time shipped-order stock return only after receipt and inspection. Verify customer accounts cannot issue refunds.
6. Record test timestamp, synthetic order reference, scenario result and any configuration issue. Before live activation confirm seller/tax/invoice details, catalogue copy and images, rates and supported PINs, return and fulfilment policy, sender domain, merchant activation and who owns alerts. Confirm approved evidence before changing `CHECKOUT_ENABLED` in production.

The tax calculator uses half-up paise rounding per discounted product line and shipping charge. It supports a store-wide inclusive or exclusive policy and per-variant basis-point rates. The free shipping threshold applies after promotions. Each order stores its calculation and seller details. Confirm those decisions with the store owner before launch.

## Fulfilment, refunds and recovery

- Give operations users order viewing and shipment permissions. Give only finance staff `Can request full refunds`. Grant stock correction and inspected-return recording separately through `Can adjust inventory`. Keep staff permissions and superuser access narrowly assigned.
- Watch readiness, job exit failures, oldest unfinished queue items, expired leases, attempts beyond their reservation time, unmatched provider IDs, provider amount mismatches, duplicate captures and stock or refund exceptions. Logs include job or order identifiers and stable failure categories. Set alerts for repeated failures.
- For a timed-out order creation, review the checkout attempt's unique receipt with the provider. The worker accepts a single exact receipt match with matching INR amount. Zero or multiple matches stay on hold. Do not start another provider order while the first result is ambiguous. Have finance confirm the provider state before altering inventory or issuing a refund. Use the attempt and order references when escalating ambiguity.
- After fixing the cause of a failed inbox job, a superuser can select it in **Webhook events** and use **Retry selected unfinished jobs**. The same action on attempts, refunds and outbox email resets an expired claim and retriable errors. An already committed event or mail is skipped, and the finance team reviews terminal failed refunds with the provider before taking any action.
- Late captures first try to acquire remaining stock. If stock is gone, keep fulfilment on hold and let the worker request the full refund. Additional captures get a separate refund linked to the extra payment. Finance can clear an additional-capture hold after all extra refunds are processed. External partial refunds stay on hold for manual review.
- Use **Record shipment** on an eligible paid order for courier and tracking. Use **Record returned stock** only when the entire return qualifies under the store's policy. A refund alone never increments stock. An authorized staff member can issue a fresh guest order link to the original order email. That revokes earlier recovery links and grants.
- Disable new checkout by setting `CHECKOUT_ENABLED=0` and restarting Django. Keep the webhook endpoint, API credentials, database, media and scheduler running for existing orders. Existing Razorpay modals can still complete, so keep monitoring unsettled orders after disabling checkout.
- Enable managed PostgreSQL point-in-time recovery, encrypt backups and capture the media volumes. Practice restoring to an isolated network with test keys and outbound email disabled. Check inventory/reservation balances, pending provider IDs, inbox state and matching media before switching traffic. Retain the previous compatible application image. For schema changes, verify backwards compatibility before rolling back the application. Restore a database only after identifying provider activity since the restore point and planning its reconciliation.
