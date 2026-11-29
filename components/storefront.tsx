"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Account, Auth, GuestOrder } from "./account";
import { Checkout, OrderStatus } from "./checkout";
import { api, ApiError, type Cart, type Page, type Product, type Session, money } from "./commerce-api";

function ProductPhoto({
  product,
  className = "",
}: {
  product: Product;
  className?: string;
}) {
  const image = product.images[0];
  if (image) {
    return (
      <div className={`product-photo with-photo ${className}`}>
        {/* eslint-disable-next-line @next/next/no-img-element -- The backend owns uploaded media and its delivery. */}
        <img src={image.url} alt={image.alt || product.name} />
      </div>
    );
  }
  const tone = product.category.slug === "pizza-bases" ? "bread" : "";
  return (
    <div
      className={`product-photo ${tone} ${className}`}
      role="img"
      aria-label={`${product.name} image placeholder`}
    >
      <span>
        {product.category.slug === "pizza-bases"
          ? "ARTISAN\nPIZZA BASE"
          : `VALORO\n${product.name.toUpperCase()}`}
      </span>
    </div>
  );
}

function Header({ count, signedIn, onMenu }: { count: number; signedIn: boolean; onMenu: () => void }) {
  return (
    <>
      <div className="announcement">
        EVERYDAY GOURMET. MADE FOR MODERN LIFE. <span>INDIA⌄</span>
      </div>
      <header className="site-header">
        <button
          className="mobile-toggle"
          aria-label="Open navigation"
          onClick={onMenu}
        >
          ☰
        </button>
        <Link href="/" className="wordmark">
          <b>V</b> VALORO<span>®</span>
        </Link>
        <nav>
          <Link href="/products">SHOP</Link>
          <Link href="/story">OUR STORY</Link>
          <Link href="/recipes">RECIPES</Link>
          <Link href="/contact">CONTACT</Link>
        </nav>
        <div className="header-actions">
          <Link aria-label="Account" href={signedIn ? "/account" : "/login"}>
            ♙
          </Link>
          <Link aria-label={`Shopping bag, ${count} items`} href="/cart">
            ♧<i>{count}</i>
          </Link>
        </div>
      </header>
    </>
  );
}

function ProductCard({
  product,
  add,
  busy,
}: {
  product: Product;
  add: (id: string) => Promise<boolean>;
  busy: boolean;
}) {
  const variant = product.variants.find((item) => item.available) ?? product.variants[0];
  return (
    <article className="product-card">
      <Link href={`/products/${product.slug}`}>
        <ProductPhoto product={product} />
        <h3>{product.name}</h3>
      </Link>
      <div className="product-meta">
        <span>{variant.size}</span>
        <strong>{money(variant.price)}</strong>
      </div>
      <button className="button outline full" disabled={busy || !variant.available} onClick={() => void add(variant.id)}>
        {variant.available ? "ADD TO BAG" : "SOLD OUT"}
      </button>
    </article>
  );
}

export default function Storefront({ page }: { page: string }) {
  const router = useRouter();
  const [cart, setCart] = useState<Cart | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [notice, setNotice] = useState("");
  const [cartError, setCartError] = useState("");
  const [legacyBag, setLegacyBag] = useState(false);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("featured");
  const [mobileMenu, setMobileMenu] = useState(false);
  const [detailQuantity, setDetailQuantity] = useState(1);
  const [variantId, setVariantId] = useState("");
  const [product, setProduct] = useState<Product | null>(null);
  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Product["category"][]>([]);
  const [catalogueError, setCatalogueError] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [nextPage, setNextPage] = useState<number | null>(null);
  const [cartBusy, setCartBusy] = useState(false);
  const changingCart = useRef(false);
  const toastTimeout = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const cartRequest = useRef(0);
  const category = page.startsWith("categories/") ? page.split("/")[1] : "";
  const slug = page.startsWith("products/") ? page.split("/")[1] : "";
  const listing = page === "products" || !!category;
  const authPage = ["login", "signup", "forgot-password", "resend-verification", "verify-email", "reset-password"].includes(page);
  const quoteId = page.startsWith("checkout/payment/") ? page.split("/")[2] : undefined;
  const oldCheckout = ["checkout/payment", "checkout/success", "checkout/failure"].includes(page);
  const orderRef = page.startsWith("orders/") ? page.split("/")[1] : undefined;
  const filters = new URLSearchParams({ search: query, sort, ...(category ? { category } : {}) }).toString();

  const refreshCart = useCallback((signal?: AbortSignal) => {
    const sequence = ++cartRequest.current;
    return api<Cart>("cart/", { signal }).then((data) => {
      if (sequence !== cartRequest.current || signal?.aborted) return;
      setCart(data);
      setCartError("");
    }).catch((failure: Error) => {
      if (sequence === cartRequest.current && !signal?.aborted) setCartError(failure.message);
    });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refreshCart(controller.signal);
    api<Session>("auth/session/", { signal: controller.signal }).then(setSession).catch((failure: Error) => {
      if (!controller.signal.aborted) setNotice(failure.message);
    });
    const timer = setTimeout(() => {
      try {
        setLegacyBag(!!localStorage.getItem("valoro-cart-v1"));
        sessionStorage.removeItem("valoro-address-v1");
        sessionStorage.removeItem("valoro-last-order-v1");
      } catch { /* The server bag is independent of browser storage. */ }
    }, 0);
    return () => { controller.abort(); clearTimeout(timer); clearTimeout(toastTimeout.current); };
  }, [refreshCart]);

  useEffect(() => {
    if (!listing && page !== "home" && !slug) return;
    const controller = new AbortController();
    const options = { signal: controller.signal };
    const timer = setTimeout(() => {
      setLoaded(false);
      setCatalogueError("");
      if (slug) {
        api<Product>(`products/${encodeURIComponent(slug)}/`, options)
          .then(setProduct).catch((failure: Error) => {
            if (!controller.signal.aborted) {
              setProduct(null);
              if (!(failure instanceof ApiError && failure.status === 404)) setCatalogueError(failure.message);
            }
          }).finally(() => { if (!controller.signal.aborted) setLoaded(true); });
      }
      api<Page<Product>>(`products/?${listing ? filters : ""}`, options).then((data) => {
        setProducts(data.results);
        setNextPage(data.next_page);
      }).catch((failure: Error) => {
        if (!controller.signal.aborted && !slug) setCatalogueError(failure.message);
      }).finally(() => { if (!controller.signal.aborted && !slug) setLoaded(true); });
      if (page === "home") {
        api<Page<Product["category"]>>("categories/", options).then((result) => setCategories(result.results))
          .catch((failure: Error) => { if (!controller.signal.aborted) setCatalogueError(failure.message); });
      }
    }, listing ? 180 : 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [filters, listing, page, slug]);

  const updateSession = (next: Session) => {
    setSession(next);
    setCart(null);
    void refreshCart();
  };
  const cartProducts = cart?.items ?? [];
  const count = cart?.count ?? 0;
  const subtotal = cart?.subtotal ?? 0;
  const variant = product?.variants.find((item) => item.id === variantId) ??
    product?.variants.find((item) => item.available) ?? product?.variants[0];
  const title = page.split("/").pop()?.replaceAll("-", " ") ?? "";
  const heading = title.replace(/\b\w/g, (letter) => letter.toUpperCase());

  async function mutateCart(path: string, method: string, body?: unknown, confirmation?: string) {
    if (changingCart.current || !cart) return false;
    changingCart.current = true;
    setCartBusy(true);
    setCartError("");
    clearTimeout(toastTimeout.current);
    setNotice("");
    try {
      ++cartRequest.current;
      setCart(await api<Cart>(path, { method, body }));
      if (confirmation) {
        setNotice(confirmation);
        toastTimeout.current = setTimeout(() => setNotice(""), 2200);
      }
      return true;
    } catch (failure) {
      if (page === "cart") setCartError((failure as Error).message);
      else setNotice((failure as Error).message);
      return false;
    } finally {
      changingCart.current = false;
      setCartBusy(false);
    }
  }
  async function add(id: string, quantity = 1) {
    const added = await mutateCart("cart/items/", "POST", { variant_id: id, quantity }, "Added to your bag");
    if (added && legacyBag) {
      try { localStorage.removeItem("valoro-cart-v1"); } catch { /* Storage may be disabled. */ }
      setLegacyBag(false);
    }
    return added;
  }
  const update = (id: string, quantity: number) => mutateCart(`cart/items/${id}/`, quantity < 1 ? "DELETE" : "PATCH",
    quantity < 1 ? undefined : { quantity });
  const applyPromo = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const code = new FormData(event.currentTarget).get("code");
    void mutateCart("cart/promo/", "PUT", { code });
  };

  return (
    <>
      <Header count={count} signedIn={!!session?.user} onMenu={() => setMobileMenu((open) => !open)} />
      {mobileMenu && (
        <div className="mobile-menu">
          <Link href="/products">Shop</Link>
          <Link href="/story">Our Story</Link>
          <Link href="/recipes">Recipes</Link>
          <Link href="/contact">Contact</Link>
        </div>
      )}
      {notice && (
        <div role="status" className="toast">
          {notice}
        </div>
      )}
      {page === "home" && (
        <>
          <main>
            <section className="hero">
              <div className="hero-copy">
                <p className="eyebrow">THE ART OF EVERYDAY GOURMET</p>
                <h1>
                  Make Every Meal <em>Extraordinary.</em>
                </h1>
                <p>
                  Thoughtfully crafted sauces and pizza bases, made to bring
                  something special to your table.
                </p>
                <Link className="button gold" href="/products">
                  EXPLORE THE COLLECTION <span>→</span>
                </Link>
                <div className="benefits">
                  <span>♧ &nbsp; PREMIUM INGREDIENTS</span>
                  <span>♧ &nbsp; ARTISAN RECIPES</span>
                  <span>♧ &nbsp; MADE FOR EVERYDAY LIFE</span>
                </div>
              </div>
              <div className="hero-image">
                <div className="hero-stilllife">
                  {products[0] && <ProductPhoto product={products[0]} />}
                  <span className="leaf">✳</span>
                </div>
              </div>
            </section>
            <section className="section">
              <h2>Discover the Collection</h2>
              <div className="category-grid">
                {categories.map((item) => (
                  <Link key={item.slug} className={`category-tile ${item.slug === "pizza-bases" ? "base-tile" : "sauce-tile"}`}
                    href={`/categories/${item.slug}`}>
                    <h3>{item.name}</h3><b>EXPLORE →</b>
                  </Link>
                ))}
              </div>
            </section>
            <section className="section">
              <div className="section-heading">
                <div>
                  <p className="eyebrow">A FEW FAVOURITES</p>
                  <h2>Made to Be Loved.</h2>
                </div>
                <Link href="/products" className="text-link">
                  VIEW ALL PRODUCTS →
                </Link>
              </div>
              <div className="product-grid">
                {products.slice(0, 4).map((item) => (
                  <ProductCard key={item.slug} product={item} add={add} busy={cartBusy || !cart} />
                ))}
              </div>
            </section>
            <section className="story-banner">
              <p className="eyebrow">GOOD FOOD, NO FUSS</p>
              <h2>
                Good Food.
                <br />
                <em>No Compromise.</em>
              </h2>
              <p>
                Thoughtful pantry staples for everyday meals worth slowing down
                for.
              </p>
              <Link className="text-link" href="/story">
                OUR STORY →
              </Link>
            </section>
          </main>
          <Footer />
        </>
      )}

      {listing && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　
            {page.startsWith("categories/") ? "Categories" : "Shop"}
          </div>
          <div className="section-heading">
            <div>
              <p className="eyebrow">THE VALORO PANTRY</p>
              <h1>
                {page.startsWith("categories/")
                  ? heading
                  : "Shop the Collection"}
              </h1>
              <p className="muted">Everyday essentials, elevated.</p>
            </div>
            <div className="filters">
              <input
                aria-label="Search products"
                placeholder="Search the collection"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <select
                aria-label="Sort products"
                value={sort}
                onChange={(event) => setSort(event.target.value)}
              >
                <option value="featured">Featured</option>
                <option value="price-low">Price: low to high</option>
                <option value="name">Name</option>
              </select>
            </div>
          </div>
          <div className="product-grid listing-grid">
            {products.map((item) => <ProductCard key={item.slug} product={item} add={add} busy={cartBusy || !cart} />)}
          </div>
          {!loaded && !products.length && <p className="muted">Loading the collection…</p>}
          {loaded && !catalogueError && !products.length && <p className="empty-state">No products match that search.</p>}
          {loaded && nextPage && (
            <button className="button outline commerce-action" onClick={async () => {
              setNextPage(null);
              try {
                const result = await api<Page<Product>>(`products/?${filters}&page=${nextPage}`);
                setProducts((items) => [...items, ...result.results.filter((item) => !items.some((current) => current.slug === item.slug))]);
                setNextPage(result.next_page);
                setCatalogueError("");
              } catch (failure) {
                setCatalogueError((failure as Error).message);
                setNextPage(nextPage);
              }
            }}>MORE PRODUCTS</button>
          )}
        </main>
      )}

      {page.startsWith("products/") && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　<Link href="/products">Shop</Link>
            　›　{product?.name ?? "Product"}
          </div>
          {product && variant ? (
            <>
              <div className="product-detail">
                <ProductPhoto product={product} className="detail-photo" />
                <div>
                  <p className="eyebrow">{product.category.name.toUpperCase()}</p>
                  <h1>{product.name}</h1>
                  <p className="price-large">{money(variant.price)} <small>({variant.size})</small></p>
                  <p>{product.description}</p>
                  {product.claims && <p>{product.claims}</p>}
                  {product.nutrition && <p>{product.nutrition}</p>}
                  {product.variants.length > 1 && (
                    <label>Size <select value={variant.id} onChange={(event) => {
                      setVariantId(event.target.value);
                      setDetailQuantity(1);
                    }}>
                      {product.variants.map((option) => <option key={option.id} value={option.id}>{option.size} · {money(option.price)}{option.available ? "" : " · Sold out"}</option>)}
                    </select></label>
                  )}
                  <div className="detail-buy">
                    <div className="quantity">
                      <button
                        aria-label="Decrease quantity"
                        onClick={() =>
                          setDetailQuantity((quantity) =>
                            Math.max(1, quantity - 1),
                          )
                        }
                      >
                        −
                      </button>
                      <span>{detailQuantity}</span>
                      <button
                        aria-label="Increase quantity"
                        onClick={() =>
                          setDetailQuantity((quantity) => Math.min(20, quantity + 1))
                        }
                      >
                        +
                      </button>
                    </div>
                    <div className="buy-row">
                      <button
                        className="button gold"
                        disabled={cartBusy || !cart || !variant.available}
                        onClick={() => void add(variant.id, detailQuantity)}
                      >
                        {variant.available ? `ADD TO BAG · ${money(variant.price * detailQuantity)}` : "SOLD OUT"}
                      </button>
                      <button className="button outline" disabled={cartBusy || !cart || !variant.available}
                        onClick={async () => { if (await add(variant.id, detailQuantity)) router.push("/cart"); }}>
                        BUY NOW
                      </button>
                    </div>
                  </div>
                  <p className="muted fine">
                    Delivery availability and final charges are confirmed at checkout.
                  </p>
                </div>
              </div>
              <section className="section">
                <h2>You May Also Like</h2>
                <div className="product-grid">
                  {products
                    .filter((item) => item.slug !== product.slug)
                    .slice(0, 4)
                    .map((item) => (
                      <ProductCard key={item.slug} product={item} add={add} busy={cartBusy || !cart} />
                    ))}
                </div>
              </section>
            </>
          ) : !loaded ? <p className="muted">Loading product…</p> : !catalogueError && (
            <div className="empty-state">
              <h1>Product not found</h1>
              <Link className="button gold" href="/products">
                Browse products
              </Link>
            </div>
          )}
        </main>
      )}

      {catalogueError && <p role="alert" className="commerce-alert">{catalogueError}</p>}
      {cartError && page !== "cart" && <p role="alert" className="commerce-alert">{cartError}</p>}
      {page === "cart" && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　Your Bag
          </div>
          <h1>Your Bag</h1>
          <p className="muted">
            Review your selection and continue when you’re ready.
          </p>
          {cartError && <p role="alert" className="local-notice">{cartError}</p>}
          {legacyBag && !count && <p className="local-notice">Rebuild your bag using the current catalogue. The previous demo bag used different product IDs.</p>}
          {cart?.pending_order && <p><Link className="button outline" href={`/orders/${cart.pending_order}`}>RESUME PENDING ORDER</Link></p>}
          {!cart ? (
            <p className="muted">{cartError ? "Your bag could not be loaded." : "Loading your bag…"}</p>
          ) : cartProducts.length ? (
            <div className="cart-layout">
              <section className="cart-list">
                <div className="cart-labels">
                  <span>PRODUCT</span>
                  <span>PRICE</span>
                  <span>QUANTITY</span>
                  <span>TOTAL</span>
                </div>
                {cartProducts.map((item) => (
                  <div className="cart-row" key={item.id}>
                    <ProductPhoto product={item.product} />
                    <div>
                      <Link href={`/products/${item.product.slug}`}>
                        <h3>{item.product.name}</h3>
                      </Link>
                      <span className="muted">{item.variant.size}</span>
                      <button
                        className="remove"
                        disabled={cartBusy}
                        onClick={() => void update(item.id, 0)}
                      >
                        Remove
                      </button>
                    </div>
                    <span>{money(item.variant.price)}</span>
                    <div className="quantity">
                      <button
                        aria-label="Decrease quantity"
                        disabled={cartBusy}
                        onClick={() => void update(item.id, item.quantity - 1)}
                      >
                        −
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        aria-label="Increase quantity"
                        disabled={cartBusy}
                        onClick={() => void update(item.id, item.quantity + 1)}
                      >
                        +
                      </button>
                    </div>
                    <strong>{money(item.variant.price * item.quantity)}</strong>
                  </div>
                ))}
                <Link className="text-link" href="/products">
                  ← CONTINUE SHOPPING
                </Link>
              </section>
              <aside className="summary">
                <h2>Order Summary</h2>
                <div>
                  <span>Subtotal ({count} items)</span>
                  <b>{money(subtotal)}</b>
                </div>
                <div>
                  <span>Delivery</span>
                  <span>Confirmed at checkout</span>
                </div>
                <form className="promo-form" onSubmit={applyPromo} key={cart.promo}>
                  <label>Promo code <input name="code" required defaultValue={cart.promo} maxLength={40} /></label>
                  <button type="submit" className="button outline" disabled={cartBusy}>APPLY</button>
                </form>
                {cart.promo && <div><span>{cart.promo_valid ? `Promotion −${money(cart.discount)}` : "Promotion is no longer eligible"}</span>
                  <button className="remove" disabled={cartBusy} onClick={() => void mutateCart("cart/promo/", "DELETE")}>Remove</button></div>}
                <hr />
                <div className="total">
                  <span>Estimated total</span>
                  <b>{money(subtotal - cart.discount)}</b>
                </div>
                <p className="fine muted">
                  Tax and delivery are calculated at checkout.
                </p>
                <Link className="button gold full" href="/checkout/address">
                  CONTINUE TO CHECKOUT →
                </Link>
              </aside>
            </div>
          ) : (
            <div className="empty-state">
              <div className="empty-mark">V</div>
              <h2>Your bag is waiting.</h2>
              <p className="muted">
                Discover something lovely for your kitchen.
              </p>
              <Link href="/products" className="button gold">
                EXPLORE THE COLLECTION
              </Link>
            </div>
          )}
        </main>
      )}

      {(page === "checkout/address" || quoteId) && <Checkout key={quoteId ?? "address"} quoteId={quoteId} cart={cart} email={session?.user?.email} />}
      {orderRef && <OrderStatus key={orderRef} reference={orderRef} onPaid={refreshCart} />}
      {oldCheckout && (
        <main className="page-wrap order-success">
          <h1>Find Your Order</h1>
          <p>Open your order from the bag, your account or the receipt email.</p>
          <div className="commerce-actions">
            <Link className="button gold" href="/cart">YOUR BAG</Link>
            <Link className="button outline" href="/account">YOUR ACCOUNT</Link>
          </div>
        </main>
      )}
      {page === "guest-order" && <GuestOrder />}
      {authPage && <Auth key={page} page={page} onLogin={updateSession} />}
      {page === "account" && <Account session={session} onSession={updateSession} />}

      {!["home", "cart", "checkout/address", "account", "guest-order"].includes(page) &&
        !listing && !slug && !authPage && !quoteId && !orderRef && !oldCheckout && (
          <main className="page-wrap simple-page">
            <p className="eyebrow">VALORO</p>
            <h1>{heading || "Welcome"}</h1>
            <p className="muted">
              {page === "story"
                ? "Everyday gourmet, made thoughtfully. This page is ready for your brand story."
                : page === "recipes"
                  ? "Ideas for bringing something special to your table. Recipes will live here."
                  : "We’d love to hear from you. Add your preferred contact details here."}
            </p>
            <Link href="/products" className="button gold">
              SHOP THE COLLECTION
            </Link>
          </main>
        )}
    </>
  );

}

function Footer() {
  return (
    <footer className="site-footer">
      <Link href="/" className="wordmark">
        <b>V</b> VALORO<span>®</span>
      </Link>
      <p>Everyday gourmet. Made for modern life.</p>
      <div>
        <Link href="/products">Shop</Link>
        <Link href="/story">Our Story</Link>
        <Link href="/recipes">Recipes</Link>
        <Link href="/contact">Contact</Link>
        <Link href="/privacy">Privacy</Link>
        <Link href="/terms">Terms</Link>
      </div>
      <small>© 2026 VALORO</small>
    </footer>
  );
}
