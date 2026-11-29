# Valoro storefront

The Next.js storefront uses Django REST Framework and PostgreSQL for catalogue, inventory, accounts, carts, checkout and order status. Razorpay Standard Checkout collects payment. Django Admin manages products, shipping, fulfilment and refunds.

## Start locally

Use Node.js 24, npm, Python 3.13 and Docker Compose. A local PostgreSQL 17 instance can replace Docker if you have a database and role matching your environment settings.

Open a terminal at the repository root and run the one-time setup.

```bash
test -f .env || cp .env.example .env
docker compose up -d --wait postgres
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.txt
npm ci
set -a
. ./.env
set +a
python backend/manage.py migrate
python backend/manage.py seed_demo
python backend/manage.py createsuperuser
```

Start Django in that terminal.

```bash
python backend/manage.py runserver 127.0.0.1:8000
```

In a second terminal at the repository root, start Next.js.

```bash
npm run dev
```

- **Storefront** at [127.0.0.1:3000](http://127.0.0.1:3000). Use synthetic PIN `110001` and promo `DEMO10`. Add an item, open the bag and review the checkout total.
- **Django Admin** at [127.0.0.1:8000/admin/](http://127.0.0.1:8000/admin/). Sign in with the email and password from `createsuperuser`. Add approved product images through the Product admin and adjust stock through Stock adjustments.
- **Queued email and payment reconciliation** run in a third terminal with the same virtual environment and `.env` loaded. Run the command below whenever you want to process pending work locally, or repeat it once per minute while testing. Development emails appear in that terminal.

```bash
. .venv/bin/activate
set -a
. ./.env
set +a
python backend/manage.py reconcile_commerce
```

To create a customer account, use **Create Account** in the storefront. Run the queue command and open the verification link from its output. Set a password, then sign in to manage addresses and see orders. Password reset works through the same email queue.

### Razorpay Test Mode

1. Put your Test Mode values in `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` in your local `.env`. Reload the environment and restart Django, and use that environment for reconciliation.
2. Confirm automatic capture in the Razorpay Test Mode dashboard. Review a real server quote, continue to payment, then click **Pay with Razorpay**. The browser only shows payment received after Django verifies a matching capture.
3. To test signed webhook delivery, use the public staging endpoint described in the runbook with a separate webhook secret. You can exercise local recovery after browser closure using `reconcile_commerce`.
4. Issue a full refund from an order's admin page, then run the queue. Staff can separately record returned stock once the order is fully refunded.

With blank Razorpay keys, catalogue, cart, delivery quotes, accounts and admin are usable. Entering payment requires Test Mode keys or the isolated browser-test harness.

## Verification

```bash
python backend/manage.py check
python backend/manage.py makemigrations --check --dry-run
python backend/manage.py test commerce
npm run lint
npx tsc --noEmit
npm run build
```

The backend suite makes fake provider calls and creates a separate PostgreSQL test database. The configured database role needs `CREATEDB` locally.

To run Playwright, stop the two local app servers first. Create an empty `valoro_browser` database owned by the local Valoro role, then run the following with the local virtual environment and `.env` loaded. The browser harness accepts only a development database ending in `_browser` and blank Razorpay keys.

```bash
docker compose exec postgres createdb -U valoro valoro_browser
export POSTGRES_DB=valoro_browser
python backend/manage.py migrate
python backend/manage.py seed_demo
npx playwright install chromium
npm run test:browser
```

Use an isolated database for repeated browser testing and reseed a fresh one if fixture stock runs out. Use `VALORO_CHROME_CHANNEL=chrome` to run against an existing Chrome installation.

- [API contract](backend/API.md)
- [Staging, production and recovery runbook](deploy/RUNBOOK.md)
