# VALORO local storefront

A responsive Next.js storefront prototype for VALORO. It runs on this computer at `http://127.0.0.1:3000` and has no backend, analytics, remote image, authentication, or payment integration.

## Run locally

Requires Node.js 20.9 or newer and npm.

```bash
npm ci
npm run dev
```

Open `http://127.0.0.1:3000`. The dev and start scripts bind to loopback (`127.0.0.1`), so the app is not exposed to other devices on your network.

## Local demo behavior

- Catalogue and prices are sample data in `components/storefront.tsx`.
- Bag contents persist in local storage. Address and latest demo reference stay in session storage for the current browser tab.
- Checkout's “Place Demo Order” button creates a local-only confirmation. It does not contact a server or payment gateway.
- Login, signup, and password recovery are visual forms only; no credentials are submitted or stored.
- Product photography has CSS placeholders. Replace `ProductPhoto` in `components/storefront.tsx` with local files from `public/images/` when you add final brand assets.
- This is a local prototype, not a production store. Prices, delivery, inventory, account access, order status, and payment are not server-validated.

## Image slots

Add your own files under `public/images/`. Suggested names: `home-hero.jpg`, `category-sauces.jpg`, `category-pizza-bases.jpg`, `brand-story.jpg`, and `product-classic-pizza-sauce.jpg`, `product-spicy-arrabbiata.jpg`, `product-roasted-garlic.jpg`, `product-herb-infused.jpg`, `product-artisan-pizza-base.jpg`. Use landscape 3:2 or square product images at 1200px or larger. The current prototype does not fetch external photos.

## Checks

```bash
npm run lint
npx tsc --noEmit
npm run build
```

No test runner is configured in this starter project.
