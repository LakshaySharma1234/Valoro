# VALORO project transfer

This archive contains a local-only Next.js project. It does not include installed dependencies or build output.

## On the receiving computer

1. Extract `valoro-project-transfer.zip` into a project folder.
2. Install Node.js 20.9 or newer and npm.
3. From the extracted project folder, run `npm ci`.
4. Run `npm run dev` and open `http://127.0.0.1:3000`.

The scripts bind to loopback so the development server stays on the local computer. The project needs no `.env` file or credentials to run.

## Useful commands

```bash
npm run dev
npm run lint
npx tsc --noEmit
npm run build
npm start
```

The project uses local sample catalogue data and CSS image placeholders. Bag contents persist in local storage; address and latest demo reference use session storage for the current tab. Authentication, database, backend order processing, delivery verification, and Razorpay are not connected; the checkout confirmation is explicitly a local demo and no real payment or order is created.

The archive excludes `node_modules`, `.next`, `.git`, build caches, real `.env` files, credentials, and machine-specific files. Replaceable image slot suggestions are listed in `README.md`.
