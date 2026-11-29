export type Variant = { id: string; sku: string; size: string; price: number; available: boolean };
export type Product = {
  slug: string;
  name: string;
  description: string;
  nutrition: string;
  claims: string;
  category: { slug: string; name: string };
  images: { url: string; alt: string }[];
  variants: Variant[];
};
export type Page<T> = { results: T[]; next_page: number | null };
export type Cart = {
  id: string;
  version: number;
  count: number;
  subtotal: number;
  discount: number;
  promo: string;
  promo_valid: boolean;
  pending_order: string | null;
  items: { id: string; quantity: number; variant: Variant; product: Product }[];
};
export type Address = {
  name: string; email: string; phone: string; street: string; city: string;
  state: string; pin: string; landmark: string;
};
export type SavedAddress = Address & { id: string };
export type Breakdown = {
  subtotal: number; discount: number; shipping: number; tax: number; total: number;
  tax_included: boolean;
  items: { sku: string; name: string; quantity: number; unit_price: number }[];
};
export type Quote = { id: string; cart_version: number; expires_at: string; breakdown: Breakdown };
export type Order = {
  ref: string;
  total: number;
  created_at: string;
  payment_state: "pending" | "paid" | "expired" | "rejected";
  fulfilment_state: "pending" | "processing" | "shipped" | "on_hold";
  refund_state: "requested" | "processing" | "processed" | "failed" | null;
};
export type OrderDetail = Order & {
  address: Address;
  breakdown: Breakdown;
  reserved_until: string;
  shipment: { courier: string; tracking_number: string; tracking_url: string } | null;
  checkout?: { key: string; provider_order_id: string; amount: number; currency: "INR" };
};
export type Session = { user: { email: string } | null };

const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0 });
export const money = (paise: number) => currency.format(paise / 100);

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

function fieldMessages(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(fieldMessages).join(" ");
  if (value && typeof value === "object") {
    return Object.entries(value).map(([key, detail]) => {
      const message = fieldMessages(detail);
      return key === "non_field_errors" || typeof detail === "object" && detail && !Array.isArray(detail)
        ? message : `${key.replaceAll("_", " ")} — ${message}`;
    }).join(" ");
  }
  return "";
}

let csrfBootstrap: Promise<string> | undefined;

export async function api<T>(path: string, options: { method?: string; body?: unknown; key?: string; signal?: AbortSignal } = {}): Promise<T> {
  const { method = "GET", body, key, signal } = options;
  const headers: Record<string, string> = {};
  if (method !== "GET") {
    const cookie = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1];
    if (!cookie && !csrfBootstrap) {
      csrfBootstrap = api<{ csrf_token: string }>("csrf/").then((data) => data.csrf_token)
        .finally(() => { csrfBootstrap = undefined; });
    }
    headers["X-CSRFToken"] = cookie ?? await csrfBootstrap!;
  }
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      method, credentials: "same-origin", cache: "no-store", headers, signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(503, "network", "Valoro is temporarily unavailable. Please try again.");
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    const message = typeof data?.message === "string" ? data.message : "Valoro is temporarily unavailable. Please try again.";
    const fields = fieldMessages(data?.fields);
    throw new ApiError(response.status, data?.code ?? "unavailable", fields ? `${message} ${fields}` : message);
  }
  return data as T;
}
