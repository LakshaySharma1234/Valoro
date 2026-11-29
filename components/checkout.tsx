"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { api, ApiError, type Address, type Breakdown, type Cart, type OrderDetail, type Quote, type SavedAddress, money } from "./commerce-api";

const addressFields = [
  { name: "name", label: "Full name", autoComplete: "name", max: 120 },
  { name: "email", label: "Email", autoComplete: "email", type: "email", max: 254 },
  { name: "phone", label: "Mobile number", autoComplete: "tel", type: "tel", max: 25 },
  { name: "street", label: "Address", autoComplete: "street-address", max: 250 },
  { name: "city", label: "City", autoComplete: "address-level2", max: 100 },
  { name: "state", label: "State", autoComplete: "address-level1", max: 100 },
  { name: "pin", label: "PIN code", autoComplete: "postal-code", max: 6 },
  { name: "landmark", label: "Landmark (optional)", autoComplete: "off", max: 120 },
] as const;

export function AddressFields({ address, email }: { address?: Address; email?: string }) {
  return addressFields.map((field) => (
    <label key={field.name} className={field.name === "street" ? "wide" : undefined}>
      {field.label}
      <input
        name={field.name}
        autoComplete={field.autoComplete}
        type={"type" in field ? field.type : "text"}
        inputMode={field.name === "pin" ? "numeric" : undefined}
        pattern={field.name === "pin" ? "[1-9][0-9]{5}" : undefined}
        maxLength={field.max}
        defaultValue={field.name === "email" && email ? email : address?.[field.name]}
        required={field.name !== "landmark"}
        readOnly={field.name === "email" && !!email}
      />
    </label>
  ));
}

export function addressFrom(form: HTMLFormElement) {
  const data = new FormData(form);
  return Object.fromEntries(addressFields.map(({ name }) => [name, String(data.get(name) ?? "")])) as Address;
}

function Total({ breakdown }: { breakdown: Breakdown }) {
  return (
    <aside className="summary">
      <h2>Order Summary</h2>
      {breakdown.items.map((line) => (
        <div key={line.sku}><span>{line.name} × {line.quantity}</span><b>{money(line.unit_price * line.quantity)}</b></div>
      ))}
      <hr />
      <div><span>Subtotal</span><b>{money(breakdown.subtotal)}</b></div>
      {breakdown.discount > 0 && <div><span>Promotion</span><b>−{money(breakdown.discount)}</b></div>}
      <div><span>Delivery</span><b>{money(breakdown.shipping)}</b></div>
      <div><span>{breakdown.tax_included ? "Tax included" : "Tax"}</span><b>{money(breakdown.tax)}</b></div>
      <hr />
      <div className="total"><span>Total</span><b>{money(breakdown.total)}</b></div>
    </aside>
  );
}

export function Checkout({ quoteId, cart, email }: { quoteId?: string; cart: Cart | null; email?: string }) {
  const router = useRouter();
  const [saved, setSaved] = useState<SavedAddress[]>([]);
  const [selected, setSelected] = useState("");
  const [quote, setQuote] = useState<Quote | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const requestKey = useRef<string | null>(null);
  const submitting = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    if (quoteId) {
      api<Quote>(`checkout/quotes/${encodeURIComponent(quoteId)}/`, { signal: controller.signal })
        .then(setQuote).catch((failure: Error) => { if (!controller.signal.aborted) setError(failure.message); });
    } else if (email) {
      api<{ results: SavedAddress[] }>("account/addresses/", { signal: controller.signal })
        .then((result) => setSaved(result.results))
        .catch((failure: Error) => { if (!controller.signal.aborted) setError(failure.message); });
    }
    return () => controller.abort();
  }, [quoteId, email]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    const body = selected ? { address_id: selected } : { address: addressFrom(event.currentTarget) };
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      if (quote) {
        requestKey.current ??= crypto.randomUUID();
        const order = await api<OrderDetail>("checkout/orders/", {
          method: "POST", key: requestKey.current, body: { quote_id: quote.id },
        });
        router.push(`/orders/${order.ref}`);
      } else {
        const result = await api<Quote>("checkout/quotes/", { method: "POST", body });
        router.push(`/checkout/payment/${result.id}`);
      }
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return (
    <main className="page-wrap">
      <div className="breadcrumbs"><Link href="/cart">Your Bag</Link>　›　Checkout</div>
      <div className="checkout-layout">
        <section>
          <h1>{quoteId ? "Review and Pay" : "Delivery Address"}</h1>
          {error && <p role="alert" className="local-notice">{error}</p>}
          {cart?.pending_order && (
            <p><Link href={`/orders/${cart.pending_order}`} className="button outline">RESUME PENDING ORDER</Link></p>
          )}
          {quoteId ? (
            <>
              <p className="muted">Review the total before continuing to Razorpay Checkout.</p>
              <Link className="text-link" href="/checkout/address">← REVIEW DELIVERY ADDRESS</Link>
              {quote && (
                <form onSubmit={submit}>
                  <button className="button gold pay-button" disabled={busy}>CONTINUE TO PAYMENT · {money(quote.breakdown.total)}</button>
                </form>
              )}
            </>
          ) : (
            <>
              <p className="muted">{email ? "Choose or enter an address in India." : "Enter a delivery address in India or sign in to use a saved address."}</p>
              {!email && <p><Link href="/login" className="text-link">SIGN IN</Link></p>}
              {cart && !cart.count ? <p><Link href="/products" className="text-link">ADD AN ITEM TO YOUR BAG</Link></p> : (
                <form className="address-form" onSubmit={submit}>
                  {!!saved.length && (
                    <label className="wide">
                      Saved address
                      <select value={selected} onChange={(event) => setSelected(event.target.value)}>
                        <option value="">Enter a new address</option>
                        {saved.map((address) => <option key={address.id} value={address.id}>{address.name} · {address.street} · {address.pin}</option>)}
                      </select>
                    </label>
                  )}
                  {!selected && <AddressFields key={email} email={email} />}
                  <button className="button gold wide" disabled={busy || !cart}>REVIEW DELIVERY AND TOTAL →</button>
                </form>
              )}
            </>
          )}
        </section>
        {quote && <Total breakdown={quote.breakdown} />}
      </div>
    </main>
  );
}

type CheckoutResult = { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string };
type RazorpayOptions = {
  key: string; order_id: string; amount: number; currency: string; name: string;
  handler: (result: CheckoutResult) => void; modal: { ondismiss: () => void };
};

type RazorpayWindow = Window & {
  Razorpay?: new (options: RazorpayOptions) => { open: () => void; on: (event: string, callback: () => void) => void };
};

let checkoutScript: Promise<void> | undefined;
function loadRazorpay() {
  if ((window as RazorpayWindow).Razorpay) return Promise.resolve();
  checkoutScript ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    const fail = () => {
      clearTimeout(timeout);
      checkoutScript = undefined;
      script.remove();
      reject(new Error("Razorpay Checkout could not load. Please try again."));
    };
    const timeout = setTimeout(fail, 15000);
    script.onload = () => {
      clearTimeout(timeout);
      if ((window as RazorpayWindow).Razorpay) resolve();
      else fail();
    };
    script.onerror = fail;
    document.head.append(script);
  });
  return checkoutScript;
}

const paymentLabels = { pending: "Payment pending", paid: "Payment received", expired: "Checkout expired", rejected: "Payment unavailable" };
export { paymentLabels };

export function OrderStatus({ reference, onPaid }: { reference: string; onPaid: () => void }) {
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [poll, setPoll] = useState(0);
  const launching = useRef(false);
  const paid = order?.payment_state === "paid";

  useEffect(() => {
    if (paid) onPaid();
  }, [onPaid, paid]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let checks = 0;
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const next = await api<OrderDetail>(`orders/${encodeURIComponent(reference)}/`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setError("");
        setOrder((previous) => previous?.payment_state === "paid" && next.payment_state !== "paid" ? previous : next);
        if (next.payment_state === "pending" && ++checks < 12) timer = setTimeout(refresh, 5000);
      } catch (failure) {
        if (!controller.signal.aborted) {
          setError((failure as Error).message);
          if (!(failure instanceof ApiError && failure.status === 404) && ++checks < 12) timer = setTimeout(refresh, 5000);
        }
      }
    };
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [reference, poll]);

  async function pay() {
    if (launching.current || !order?.checkout) return;
    const checkout = order.checkout;
    launching.current = true;
    setBusy(true);
    setStatus("");
    const finish = () => {
      launching.current = false;
      setBusy(false);
      setPoll((current) => current + 1);
    };
    try {
      await loadRazorpay();
      const Razorpay = (window as RazorpayWindow).Razorpay;
      if (!Razorpay) throw new Error("Razorpay Checkout is unavailable.");
      let verifying = false;
      const gateway = new Razorpay({
        key: checkout.key, order_id: checkout.provider_order_id, amount: checkout.amount,
        currency: checkout.currency, name: "Valoro",
        handler: async (result) => {
          if (verifying) return;
          verifying = true;
          setStatus("Checking your payment with Razorpay…");
          try {
            const next = await api<OrderDetail>(`orders/${order.ref}/payment/verify/`, { method: "POST", body: result });
            setOrder(next);
            setStatus(next.payment_state === "pending" ? "We’re still waiting for payment confirmation." : "");
          } catch (failure) {
            setStatus(`${(failure as Error).message} We’ll keep checking this order.`);
          } finally {
            finish();
          }
        },
        modal: { ondismiss: () => {
          if (verifying) return;
          setStatus("Checkout closed. Check this order’s status before trying again.");
          finish();
        } },
      });
      gateway.on("payment.failed", () => setStatus("Razorpay reported a failed attempt. Check your order status before paying again."));
      gateway.open();
    } catch (failure) {
      setStatus((failure as Error).message);
      finish();
    }
  }

  return (
    <main className="page-wrap order-success">
      {paid && <div className="success-icon">✓</div>}
      <h1>{order ? paymentLabels[order.payment_state] : error ? "Order unavailable" : "Checking your order…"}</h1>
      {error && <p role="alert">{error}</p>}
      {status && !paid && <p role="status">{status}</p>}
      {order && (
        <>
          <div className="order-card">
            <div><span>Order reference</span><b>{order.ref}</b></div>
            <div><span>Total</span><b>{money(order.total)}</b></div>
            <div><span>Delivery</span><b>{order.address.street}, {order.address.city}, {order.address.pin}</b></div>
            {order.refund_state && <div><span>Refund</span><b>{order.refund_state}</b></div>}
            {order.fulfilment_state === "on_hold" && <div><span>Fulfilment</span><b>On hold</b></div>}
            {order.shipment && (
              <div><span>{order.shipment.courier}</span>
                {order.shipment.tracking_url ? <a className="text-link" href={order.shipment.tracking_url} rel="noreferrer">{order.shipment.tracking_number}</a> : <b>{order.shipment.tracking_number}</b>}
              </div>
            )}
          </div>
          {order.payment_state === "pending" && (
            <p className="muted">Keep this page open to check payment status. You can return here later from your bag, account or order email.</p>
          )}
          {order.checkout && order.payment_state === "pending" && (
            <button className="button gold" type="button" onClick={() => void pay()} disabled={busy}>PAY WITH RAZORPAY · {money(order.total)}</button>
          )}
          {["expired", "rejected"].includes(order.payment_state) && (
            <Link className="button gold" href="/checkout/address">REVIEW BAG AND TRY AGAIN</Link>
          )}
        </>
      )}
      <p className="commerce-actions">
        <button className="button outline" onClick={() => setPoll((value) => value + 1)}>REFRESH STATUS</button>
        <Link href={paid ? "/products" : "/cart"} className="text-link">{paid ? "CONTINUE SHOPPING" : "BACK TO YOUR BAG"}</Link>
      </p>
    </main>
  );
}
