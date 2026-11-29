import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const syntheticKey = "synthetic-browser-signatures";
const python = process.env.VALORO_TEST_PYTHON ?? ".venv/bin/python";
const address = {
  "Full name": "Test Buyer",
  "Email": "buyer@example.test",
  "Mobile number": "9000000000",
  "Address": "Synthetic address",
  "City": "New Delhi",
  "State": "Delhi",
  "PIN code": "110001",
};

async function fillAddress(page: Page, pin = address["PIN code"], email = address.Email) {
  for (const [label, value] of Object.entries({ ...address, "PIN code": pin, Email: email })) {
    const input = page.locator(".address-form").filter({ visible: true }).getByLabel(label, { exact: true });
    if (await input.isEditable()) await input.fill(value);
  }
}

function django(code: string, env: Record<string, string> = {}) {
  return execFileSync(python, ["backend/manage.py", "shell", "-c", code], {
    env: { ...process.env, ...env },
    encoding: "utf8",
  }).trim().split("\n").at(-1)!;
}

function emailLink(email: string, subject: string) {
  const code = "import os; from commerce.models import OutboxEmail; print(OutboxEmail.objects.filter(recipient=os.environ['VALORO_TEST_RECIPIENT'], subject=os.environ['VALORO_TEST_SUBJECT']).latest('id').body.splitlines()[2])";
  return django(code, { VALORO_TEST_RECIPIENT: email, VALORO_TEST_SUBJECT: subject });
}

async function useSyntheticCheckout(page: Page) {
  await page.route("https://checkout.razorpay.com/v1/checkout.js", (route) => route.fulfill({
    contentType: "application/javascript", body: `
    window.Razorpay = class {
      constructor(options) { this.options = options; }
      on(event, callback) { this.failed = callback; }
      open() {
        const dialog = document.createElement("dialog");
        dialog.innerHTML = "<button>Cancel test payment</button><button>Fail test payment</button><button>Authorize test payment</button><button>Capture test payment</button>";
        const [cancel, fail, pending, capture] = dialog.querySelectorAll("button");
        const finish = async (result) => {
          dialog.close();
          dialog.remove();
          const providerOrder = this.options.order_id;
          const payment = "pay_" + result + "Test" + providerOrder.slice(6);
          const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(${JSON.stringify(syntheticKey)}), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
          const bytes = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(providerOrder + "|" + payment));
          const signature = [...new Uint8Array(bytes)].map((part) => part.toString(16).padStart(2, "0")).join("");
          this.options.handler({ razorpay_order_id: providerOrder, razorpay_payment_id: payment, razorpay_signature: signature });
        };
        cancel.onclick = () => { dialog.close(); dialog.remove(); this.options.modal.ondismiss(); };
        fail.onclick = () => { this.failed(); void finish("Failed"); };
        pending.onclick = () => void finish("Pending");
        capture.onclick = () => void finish("Captured");
        document.body.append(dialog);
        dialog.showModal();
      }
    };
    `,
  }));
}

async function bagOne(page: Page) {
  await page.goto("/products/classic-pizza-sauce");
  await page.getByRole("button", { name: /ADD TO BAG/ }).first().click();
  await expect(page.getByRole("link", { name: "Shopping bag, 1 items" })).toBeVisible();
  await page.goto("/cart");
  await expect(page.getByRole("heading", { name: "Classic Pizza Sauce" })).toBeVisible();
  await page.getByRole("link", { name: /CONTINUE TO CHECKOUT/ }).click();
}

async function createOrder(page: Page) {
  await page.getByRole("button", { name: /REVIEW DELIVERY AND TOTAL/ }).click();
  await expect(page.getByRole("heading", { name: "Review and Pay" })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: /CONTINUE TO PAYMENT/ }).click();
  await expect(page.getByRole("heading", { name: "Payment pending" })).toBeVisible();
  await expect(page.getByRole("button", { name: /PAY WITH RAZORPAY/ })).toBeEnabled();
}

test("guest checks PIN, cancels, retries, then recovers a captured order on another browser", async ({ page, browser }) => {
  await useSyntheticCheckout(page);
  const email = `guest-${randomUUID()}@example.test`;
  await bagOne(page);
  await fillAddress(page, "999999", email);
  await page.getByRole("button", { name: /REVIEW DELIVERY AND TOTAL/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Delivery is unavailable" })).toBeVisible();
  await page.getByLabel("PIN code").fill("110001");
  await createOrder(page);

  await page.getByRole("button", { name: /PAY WITH RAZORPAY/ }).click();
  await page.getByRole("button", { name: "Cancel test payment" }).click();
  await expect(page.getByRole("status")).toContainText("Checkout closed");
  await page.reload();
  await page.getByRole("button", { name: /PAY WITH RAZORPAY/ }).click();
  await Promise.all([
    page.waitForResponse((response) => response.url().includes("/payment/verify/") && response.status() === 202),
    page.getByRole("button", { name: "Fail test payment" }).click(),
  ]);
  await page.getByRole("button", { name: /PAY WITH RAZORPAY/ }).click();
  await page.getByRole("button", { name: "Capture test payment" }).click();
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Shopping bag, 0 items" })).toBeVisible();
  const url = page.url();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();

  const other = await browser.newPage();
  try {
    await other.goto(url);
    await expect(other.getByRole("heading", { name: "Order unavailable" })).toBeVisible();
    await other.goto(emailLink(email, "Your Valoro order status"));
    await other.getByRole("button", { name: "OPEN ORDER" }).click();
    await expect(other.getByRole("heading", { name: "Payment received" })).toBeVisible();
  } finally {
    await other.close();
  }
});

test("verified account uses a saved address and tracks order history", async ({ page }) => {
  test.skip(test.info().project.name === "mobile", "The guest test covers mobile checkout.");
  await useSyntheticCheckout(page);
  const email = `account-${randomUUID()}@example.test`;
  await page.goto("/signup");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "EMAIL ME A LINK" }).click();
  await expect(page.getByRole("status")).toContainText("receive a link");
  await page.goto(emailLink(email, "Verify your Valoro email"));
  await page.getByLabel("Password", { exact: true }).fill("Cumin-pesto-password-104");
  await page.getByRole("button", { name: "SAVE PASSWORD" }).click();
  await expect(page.getByRole("status")).toContainText("Password saved");
  await page.getByRole("link", { name: "Back to sign in" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("Cumin-pesto-password-104");
  await page.getByRole("button", { name: "SIGN IN" }).click();
  await page.getByRole("button", { name: "ADD ADDRESS" }).click();
  await fillAddress(page, address["PIN code"], email);
  await page.getByRole("button", { name: "SAVE ADDRESS" }).click();
  await expect(page.getByText(address["Full name"])).toBeVisible();
  await bagOne(page);
  await page.getByLabel("Saved address").selectOption({ label: "Test Buyer · Synthetic address · 110001" });
  await createOrder(page);
  await page.getByRole("button", { name: /PAY WITH RAZORPAY/ }).click();
  await page.getByRole("button", { name: "Capture test payment" }).click();
  await expect(page.getByRole("heading", { name: "Payment received" })).toBeVisible();
  await page.getByRole("link", { name: "Account" }).click();
  await expect(page.getByRole("heading", { name: "Order History" })).toBeVisible();
  await expect(page.getByRole("link", { name: "VIEW ORDER" })).toBeVisible();
});


test("a changed price requires review and an authorization remains pending after reload", async ({ page }) => {
  test.skip(test.info().project.name === "mobile", "The guest test covers mobile checkout.");
  await useSyntheticCheckout(page);
  await bagOne(page);
  await fillAddress(page);
  await page.getByRole("button", { name: /REVIEW DELIVERY AND TOTAL/ }).click();
  await expect(page.getByRole("heading", { name: "Review and Pay" })).toBeVisible();
  django("from commerce.models import Variant; Variant.objects.filter(sku='DEMO-CLASSIC').update(price=39900)");
  try {
    await page.getByRole("button", { name: /CONTINUE TO PAYMENT/ }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Prices or delivery changed" })).toBeVisible();
  } finally {
    django("from commerce.models import Variant; Variant.objects.filter(sku='DEMO-CLASSIC').update(price=34900)");
  }
  await page.getByRole("link", { name: /REVIEW DELIVERY ADDRESS/ }).click();
  await fillAddress(page);
  await createOrder(page);
  await page.getByRole("button", { name: /PAY WITH RAZORPAY/ }).click();
  await page.getByRole("button", { name: "Authorize test payment" }).click();
  await expect(page.getByRole("status")).toContainText("waiting for payment confirmation");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Payment pending" })).toBeVisible();
  await expect(page.getByRole("button", { name: /PAY WITH RAZORPAY/ })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Shopping bag, 1 items" })).toBeVisible();
});
