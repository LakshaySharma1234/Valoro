"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api, money, type Order, type Page, type SavedAddress, type Session } from "./commerce-api";
import { AddressFields, addressFrom, paymentLabels } from "./checkout";

const authTitles: Record<string, string> = {
  login: "Welcome Back",
  signup: "Create Account",
  "forgot-password": "Reset Password",
  "resend-verification": "Resend Verification",
  "verify-email": "Verify Email and Set Password",
  "reset-password": "Set a New Password",
};

export function Auth({ page, onLogin }: { page: string; onLogin: (session: Session) => void }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const hasToken = page === "verify-email" || page === "reset-password";
  const needsPassword = hasToken || page === "login";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const body = hasToken ? { token: window.location.hash.slice(1), password: data.get("password") } :
        page === "login" ? { email: data.get("email"), password: data.get("password") } : { email: data.get("email") };
      const result = await api<Session & { message?: string }>(`auth/${page}/`, { method: "POST", body });
      if (page === "login") {
        onLogin(result);
        router.push("/account");
      } else {
        if (hasToken) history.replaceState(history.state, "", window.location.pathname);
        setMessage(result.message ?? "");
      }
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-visual">
        <p className="eyebrow">EVERYDAY GOURMET</p>
        <h1>Made for<br /><em>Modern Life.</em></h1>
        <p>A thoughtful pantry begins with the ingredients you love.</p>
      </section>
      <section className="auth-panel">
        <Link href="/" className="wordmark"><b>V</b> VALORO<span>®</span></Link>
        <h1>{authTitles[page]}</h1>
        {page === "signup" && <p>We’ll email a link to verify your address and set your password.</p>}
        {error && <p role="alert" className="local-notice">{error}</p>}
        {message ? <p role="status">{message}</p> : (
          <form onSubmit={submit}>
            {!hasToken && <label>Email<input name="email" type="email" autoComplete="email" maxLength={254} required /></label>}
            {needsPassword && (
              <label>Password
                <input name="password" type="password" autoComplete={hasToken ? "new-password" : "current-password"}
                  minLength={hasToken ? 8 : undefined} maxLength={128} required />
              </label>
            )}
            <button className="button gold full" disabled={busy}>{page === "login" ? "SIGN IN" : hasToken ? "SAVE PASSWORD" : "EMAIL ME A LINK"}</button>
          </form>
        )}
        <p className="fine">
          {page === "login" ? (
            <><Link href="/forgot-password">Forgot password?</Link>　·　<Link href="/signup">Create account</Link>　·　<Link href="/resend-verification">Resend verification</Link></>
          ) : <Link href="/login">Back to sign in</Link>}
        </p>
      </section>
    </main>
  );
}

export function GuestOrder() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function redeem() {
    setBusy(true);
    setError("");
    try {
      const token = window.location.hash.slice(1);
      if (!token) throw new Error("Open your order link from the Valoro email.");
      const { ref } = await api<{ ref: string }>("guest-orders/redeem/", { method: "POST", body: { token } });
      history.replaceState(history.state, "", window.location.pathname);
      router.replace(`/orders/${ref}`);
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page-wrap order-success">
      <h1>View Your Order</h1>
      <p className="muted">Open this order in your current browser. Your email link can be used once.</p>
      {error && <p role="alert">{error}</p>}
      <button className="button gold" disabled={busy} onClick={() => void redeem()}>OPEN ORDER</button>
    </main>
  );
}

export function Account({ session, onSession }: { session: Session | null; onSession: (session: Session) => void }) {
  const router = useRouter();
  const [addresses, setAddresses] = useState<SavedAddress[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [editing, setEditing] = useState<SavedAddress | "new" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const email = session?.user?.email;

  useEffect(() => {
    if (!email) return;
    const controller = new AbortController();
    Promise.all([
      api<{ results: SavedAddress[] }>("account/addresses/", { signal: controller.signal }),
      api<Page<Order>>("account/orders/", { signal: controller.signal }),
    ]).then(([saved, history]) => {
      setAddresses(saved.results);
      setOrders(history.results);
      setNextPage(history.next_page);
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [email]);

  async function perform(operation: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await operation();
    } catch (failure) {
      setError((failure as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing) return;
    const body = addressFrom(event.currentTarget);
    const id = editing === "new" ? "" : editing.id;
    void perform(async () => {
      const saved = await api<SavedAddress>(id ? `account/addresses/${id}/` : "account/addresses/", { method: id ? "PUT" : "POST", body });
      setAddresses((rows) => id ? rows.map((row) => row.id === id ? saved : row) : [...rows, saved]);
      setEditing(null);
    });
  }

  if (!session) return <main className="page-wrap"><p>Loading your account…</p></main>;
  if (!email) return <main className="page-wrap empty-state"><h1>Your Account</h1><Link className="button gold" href="/login">SIGN IN</Link></main>;

  return (
    <main className="page-wrap">
      <div className="section-heading">
        <div><h1>Your Account</h1><p className="muted">{email}</p></div>
        <button className="button outline" disabled={busy} onClick={() => void perform(async () => {
          const next = await api<Session>("auth/logout/", { method: "POST" });
          onSession(next);
          router.push("/login");
        })}>SIGN OUT</button>
      </div>
      {error && <p role="alert" className="local-notice">{error}</p>}
      <div className="checkout-layout">
        <section>
          <h2>Order History</h2>
          {!orders.length && <p className="muted">No orders yet.</p>}
          {orders.map((order) => (
            <div key={order.ref} className="order-card">
              <div><span>{new Date(order.created_at).toLocaleDateString("en-IN")}</span><b>{money(order.total)}</b></div>
              <div><span>{paymentLabels[order.payment_state]}</span><Link className="text-link" href={`/orders/${order.ref}`}>VIEW ORDER</Link></div>
            </div>
          ))}
          {nextPage && <button className="button outline" disabled={busy} onClick={() => void perform(async () => {
            const page = await api<Page<Order>>(`account/orders/?page=${nextPage}`);
            setOrders((rows) => [...rows, ...page.results]);
            setNextPage(page.next_page);
          })}>MORE ORDERS</button>}
        </section>
        <section>
          <h2>Saved Addresses</h2>
          {addresses.map((address) => (
            <div className="order-card" key={address.id}>
              <b>{address.name}</b><span>{address.street}, {address.city}, {address.pin}</span>
              <div>
                <button className="button outline" disabled={busy} onClick={() => setEditing(address)}>EDIT</button>
                <button className="button outline" disabled={busy} onClick={() => void perform(async () => {
                  await api(`account/addresses/${address.id}/`, { method: "DELETE" });
                  setAddresses((rows) => rows.filter((row) => row.id !== address.id));
                  if (editing !== "new" && editing?.id === address.id) setEditing(null);
                })}>REMOVE</button>
              </div>
            </div>
          ))}
          {editing ? (
            <form className="address-form" onSubmit={save} key={editing === "new" ? "new" : editing.id}>
              <AddressFields address={editing === "new" ? undefined : editing} email={email} />
              <button className="button gold" disabled={busy}>SAVE ADDRESS</button>
              <button className="button outline" type="button" disabled={busy} onClick={() => setEditing(null)}>CANCEL</button>
            </form>
          ) : <button className="button outline commerce-action" disabled={busy} onClick={() => setEditing("new")}>ADD ADDRESS</button>}
        </section>
      </div>
    </main>
  );
}
