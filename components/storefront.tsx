"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

type Product = {
  id: string;
  name: string;
  slug: string;
  price: number;
  size: string;
  category: string;
  tone: string;
  description: string;
};
type Cart = Record<string, number>;
const products: Product[] = [
  {
    id: "classic",
    name: "Classic Pizza Sauce",
    slug: "classic-pizza-sauce",
    price: 349,
    size: "300 g",
    category: "Gourmet Sauces",
    tone: "tomato",
    description:
      "A rich, slow-cooked tomato sauce made for pizza nights and everyday cooking.",
  },
  {
    id: "arrabbiata",
    name: "Spicy Arrabbiata Sauce",
    slug: "spicy-arrabbiata-sauce",
    price: 349,
    size: "300 g",
    category: "Gourmet Sauces",
    tone: "chilli",
    description:
      "Bright tomato and a gentle chilli warmth for a little more character.",
  },
  {
    id: "garlic",
    name: "Roasted Garlic Sauce",
    slug: "roasted-garlic-sauce",
    price: 349,
    size: "300 g",
    category: "Gourmet Sauces",
    tone: "garlic",
    description:
      "Deep, mellow roasted garlic flavour for pasta, pizza and sharing plates.",
  },
  {
    id: "herb",
    name: "Herb Infused Sauce",
    slug: "herb-infused-sauce",
    price: 349,
    size: "300 g",
    category: "Gourmet Sauces",
    tone: "herb",
    description: "A fragrant tomato sauce with a considered blend of herbs.",
  },
  {
    id: "base",
    name: "Artisan Pizza Base",
    slug: "artisan-pizza-base",
    price: 299,
    size: "Pack of 2",
    category: "Pizza Bases",
    tone: "bread",
    description:
      "A crisp-edged, easy foundation for a thoughtful homemade pizza.",
  },
  {
    id: "lakshay-test-product",
    name: "Lakshay Test Product",
    slug: "lakshay-test-product",
    price: 29900,
    size: "Pack of 2",
    category: "Pizza Bases",
    tone: "bread",
    description:
      "A crisp-edged, easy foundation for a thoughtful homemade pizza.",
  },
];
const money = (value: number) => `₹ ${value.toLocaleString("en-IN")}`;

function ProductPhoto({
  product,
  className = "",
}: {
  product: Product;
  className?: string;
}) {
  return (
    <div
      className={`product-photo ${product.tone} ${className}`}
      role="img"
      aria-label={`${product.name} image placeholder`}
    >
      <span>
        {product.category === "Pizza Bases"
          ? "ARTISAN\nPIZZA BASE"
          : `VALORO\n${product.name.toUpperCase()}`}
      </span>
    </div>
  );
}

function Header({ count, onMenu }: { count: number; onMenu: () => void }) {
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
          <Link aria-label="Account" href="/login">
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
}: {
  product: Product;
  add: (id: string) => void;
}) {
  return (
    <article className="product-card">
      <Link href={`/products/${product.slug}`}>
        <ProductPhoto product={product} />
        <h3>{product.name}</h3>
      </Link>
      <div className="product-meta">
        <span>{product.size}</span>
        <strong>{money(product.price)}</strong>
      </div>
      <button className="button outline full" onClick={() => add(product.id)}>
        ADD TO BAG
      </button>
    </article>
  );
}

export default function Storefront({ page }: { page: string }) {
  const router = useRouter();
  const [cart, setCart] = useState<Cart>({});
  const [ready, setReady] = useState(false);
  const [address, setAddress] = useState("");
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("featured");
  const [selectedPayment, setSelectedPayment] = useState(
    "Razorpay Checkout (demo)",
  );
  const [mobileMenu, setMobileMenu] = useState(false);
  const [detailQuantity, setDetailQuantity] = useState(1);
  const [lastOrder, setLastOrder] = useState<{
    reference: string;
    total: number;
    address: string;
  } | null>(null);

  useEffect(() => {
    try {
      const stored = localStorage.getItem("valoro-cart-v1");
      if (stored) setCart(JSON.parse(stored) as Cart);
      setAddress(sessionStorage.getItem("valoro-address-v1") ?? "");
      const savedOrder = sessionStorage.getItem("valoro-last-order-v1");
      if (savedOrder)
        setLastOrder(
          JSON.parse(savedOrder) as {
            reference: string;
            total: number;
            address: string;
          },
        );
    } catch {
      setNotice("Your saved local cart could not be loaded.");
    }
    setReady(true);
  }, []);
  useEffect(() => {
    if (ready) localStorage.setItem("valoro-cart-v1", JSON.stringify(cart));
  }, [cart, ready]);
  const count = Object.values(cart).reduce(
    (sum, quantity) => sum + quantity,
    0,
  );
  const cartProducts = products.filter((product) => cart[product.id]);
  const subtotal = cartProducts.reduce(
    (sum, product) => sum + product.price * cart[product.id],
    0,
  );
  const filteredProducts = useMemo(
    () =>
      products
        .filter((product) =>
          `${product.name} ${product.category}`
            .toLowerCase()
            .includes(query.toLowerCase()),
        )
        .sort((a, b) =>
          sort === "price-low"
            ? a.price - b.price
            : sort === "name"
              ? a.name.localeCompare(b.name)
              : 0,
        ),
    [query, sort],
  );
  const add = (id: string, quantity = 1) => {
    setCart((current) => ({ ...current, [id]: (current[id] ?? 0) + quantity }));
    setNotice("Added to your bag");
    window.setTimeout(() => setNotice(""), 2200);
  };
  const update = (id: string, quantity: number) =>
    setCart((current) => {
      const next = { ...current };
      if (quantity < 1) delete next[id];
      else next[id] = quantity;
      return next;
    });

  const product = page.startsWith("products/")
    ? products.find((item) => item.slug === page.split("/")[1])
    : undefined;
  const title = page.split("/").pop()?.replaceAll("-", " ") ?? "";
  const heading = title
    ? title.replace(/\b\w/g, (letter) => letter.toUpperCase())
    : "";
  const placeOrder = () => {
    if (!count) {
      setNotice("Your bag is empty.");
      return;
    }
    if (!address.trim()) {
      setNotice("Please add a delivery address first.");
      return;
    }
    const reference = `VL-${new Date().getFullYear()}-${Math.floor(100000 + Math.random() * 900000)}`;
    const order = {
      reference,
      total: subtotal,
      address,
      items: cartProducts.map(({ id, name, price }) => ({
        id,
        name,
        price,
        quantity: cart[id],
      })),
    };
    sessionStorage.setItem("valoro-last-order-v1", JSON.stringify(order));
    setLastOrder(order);
    setCart({});
    router.push("/checkout/success");
  };

  return (
    <>
      <Header count={count} onMenu={() => setMobileMenu((open) => !open)} />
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
                  <ProductPhoto product={products[0]} />
                  <span className="leaf">✳</span>
                </div>
              </div>
            </section>
            <section className="section">
              <h2>Discover the Collection</h2>
              <div className="category-grid">
                <Link
                  className="category-tile sauce-tile"
                  href="/categories/gourmet-sauces"
                >
                  <span>GOURMET SAUCES</span>
                  <h3>
                    Rich flavours.
                    <br />
                    Real ingredients.
                  </h3>
                  <b>EXPLORE SAUCES →</b>
                </Link>
                <Link
                  className="category-tile base-tile"
                  href="/categories/pizza-bases"
                >
                  <span>ARTISAN PIZZA BASES</span>
                  <h3>
                    The perfect foundation
                    <br />
                    for great pizza.
                  </h3>
                  <b>EXPLORE PIZZA BASES →</b>
                </Link>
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
                  <ProductCard key={item.id} product={item} add={add} />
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

      {(page === "products" || page.startsWith("categories/")) && (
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
            {filteredProducts
              .filter(
                (item) =>
                  !page.startsWith("categories/") ||
                  (page.endsWith("pizza-bases")
                    ? item.category === "Pizza Bases"
                    : item.category === "Gourmet Sauces"),
              )
              .map((item) => (
                <ProductCard key={item.id} product={item} add={add} />
              ))}
          </div>
          {filteredProducts.length === 0 && (
            <p className="empty-state">No products match that search.</p>
          )}
        </main>
      )}

      {page.startsWith("products/") && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　<Link href="/products">Shop</Link>
            　›　{product?.name ?? "Product"}
          </div>
          {product ? (
            <>
              <div className="product-detail">
                <ProductPhoto product={product} className="detail-photo" />
                <div>
                  <p className="eyebrow">{product.category.toUpperCase()}</p>
                  <h1>{product.name}</h1>
                  <p className="tagline">Rich flavours. Real ingredients.</p>
                  <p className="price-large">
                    {money(product.price)} <small>({product.size})</small>
                  </p>
                  <p>{product.description}</p>
                  <div className="product-values">
                    <span>
                      ✳
                      <small>
                        THOUGHTFULLY
                        <br />
                        MADE
                      </small>
                    </span>
                    <span>
                      ♧
                      <small>
                        EVERYDAY
                        <br />
                        GOURMET
                      </small>
                    </span>
                    <span>
                      ✺
                      <small>
                        MADE FOR
                        <br />
                        SHARING
                      </small>
                    </span>
                  </div>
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
                          setDetailQuantity((quantity) => quantity + 1)
                        }
                      >
                        +
                      </button>
                    </div>
                    <div className="buy-row">
                      <button
                        className="button gold"
                        onClick={() => add(product.id, detailQuantity)}
                      >
                        ADD TO BAG · {money(product.price * detailQuantity)}
                      </button>
                      <Link
                        className="button outline"
                        href="/cart"
                        onClick={() => add(product.id, detailQuantity)}
                      >
                        BUY NOW
                      </Link>
                    </div>
                  </div>
                  <p className="muted fine">
                    Delivery availability and final charges are confirmed
                    outside this local demo.
                  </p>
                </div>
              </div>
              <section className="section">
                <h2>You May Also Like</h2>
                <div className="product-grid">
                  {products
                    .filter((item) => item.id !== product.id)
                    .slice(0, 4)
                    .map((item) => (
                      <ProductCard key={item.id} product={item} add={add} />
                    ))}
                </div>
              </section>
            </>
          ) : (
            <div className="empty-state">
              <h1>Product not found</h1>
              <Link className="button gold" href="/products">
                Browse products
              </Link>
            </div>
          )}
        </main>
      )}

      {page === "cart" && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　Your Bag
          </div>
          <h1>Your Bag</h1>
          <p className="muted">
            Review your selection and continue when you’re ready.
          </p>
          {cartProducts.length ? (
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
                    <ProductPhoto product={item} />
                    <div>
                      <Link href={`/products/${item.slug}`}>
                        <h3>{item.name}</h3>
                      </Link>
                      <span className="muted">{item.size}</span>
                      <button
                        className="remove"
                        onClick={() => update(item.id, 0)}
                      >
                        Remove
                      </button>
                    </div>
                    <span>{money(item.price)}</span>
                    <div className="quantity">
                      <button
                        aria-label="Decrease quantity"
                        onClick={() => update(item.id, cart[item.id] - 1)}
                      >
                        −
                      </button>
                      <span>{cart[item.id]}</span>
                      <button
                        aria-label="Increase quantity"
                        onClick={() => update(item.id, cart[item.id] + 1)}
                      >
                        +
                      </button>
                    </div>
                    <strong>{money(item.price * cart[item.id])}</strong>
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
                <hr />
                <div className="total">
                  <span>Total</span>
                  <b>{money(subtotal)}</b>
                </div>
                <p className="fine muted">
                  Local demo estimate. No order or payment is sent.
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

      {(page === "checkout/address" || page === "checkout/payment") && (
        <main className="page-wrap">
          <div className="breadcrumbs">
            <Link href="/">Home</Link>　›　Checkout　›　
            {page.endsWith("address") ? "Delivery Address" : "Payment"}
          </div>
          <div className="stepper">
            <span className={page.endsWith("address") ? "active" : "done"}>
              1　DELIVERY ADDRESS
            </span>
            <i />
            <span className={page.endsWith("payment") ? "active" : ""}>
              2　PAYMENT
            </span>
            <i />
            <span>3　ORDER PLACED</span>
          </div>
          <div className="checkout-layout">
            <section>
              <h1>
                {page.endsWith("address") ? "Delivery Address" : "Payment"}
              </h1>
              <p className="muted">
                {page.endsWith("address")
                  ? "Enter an address for this local checkout demo."
                  : "Choose how you would pay. No payment will be taken."}
              </p>
              {page.endsWith("address") ? (
                <form
                  className="address-form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const data = new FormData(event.currentTarget);
                    const value = [
                      data.get("name"),
                      data.get("phone"),
                      data.get("street"),
                      data.get("city"),
                      data.get("state"),
                      data.get("pin"),
                    ]
                      .filter(Boolean)
                      .join(", ");
                    if (
                      !data.get("name") ||
                      !data.get("phone") ||
                      !data.get("street") ||
                      !data.get("city") ||
                      !data.get("state") ||
                      !/^\d{6}$/.test(String(data.get("pin")))
                    ) {
                      setNotice(
                        "Complete each required field with a valid 6-digit PIN code.",
                      );
                      return;
                    }
                    setAddress(value);
                    sessionStorage.setItem("valoro-address-v1", value);
                    router.push("/checkout/payment");
                  }}
                >
                  <label>
                    Full Name
                    <input name="name" required placeholder="Your full name" />
                  </label>
                  <label>
                    Phone Number
                    <input
                      name="phone"
                      type="tel"
                      required
                      pattern="[0-9+() -]{8,16}"
                      placeholder="+91"
                    />
                  </label>
                  <label className="wide">
                    Address
                    <input
                      name="street"
                      required
                      placeholder="House number, street, locality"
                    />
                  </label>
                  <label>
                    City
                    <input name="city" required placeholder="City" />
                  </label>
                  <label>
                    State
                    <input name="state" required placeholder="State" />
                  </label>
                  <label>
                    PIN Code
                    <input
                      name="pin"
                      required
                      inputMode="numeric"
                      pattern="[0-9]{6}"
                      placeholder="6-digit PIN code"
                    />
                  </label>
                  <label>
                    Landmark (optional)
                    <input name="landmark" placeholder="Nearby landmark" />
                  </label>
                  <button className="button gold wide" type="submit">
                    CONTINUE TO PAYMENT →
                  </button>
                  <p className="fine muted wide">
                    Address is held in this browser tab for this local demo.
                  </p>
                </form>
              ) : (
                <>
                  <div className="payment-option">
                    <label>
                      <input
                        type="radio"
                        name="payment"
                        checked={selectedPayment === "Razorpay Checkout (demo)"}
                        onChange={() =>
                          setSelectedPayment("Razorpay Checkout (demo)")
                        }
                      />{" "}
                      <b>Razorpay Checkout</b>
                      <small>
                        UPI, cards, net banking and more · demo only
                      </small>
                    </label>
                    <span>DEMO</span>
                  </div>
                  <p className="fine muted">
                    Selecting Pay below completes a local demonstration order.
                    Razorpay is not connected.
                  </p>
                  <Link className="text-link" href="/checkout/address">
                    ← BACK TO DELIVERY ADDRESS
                  </Link>
                  <button
                    className="button gold pay-button"
                    onClick={placeOrder}
                  >
                    PLACE DEMO ORDER · {money(subtotal)} →
                  </button>
                </>
              )}
            </section>
            <aside className="summary">
              <h2>Order Summary</h2>
              {cartProducts.map((item) => (
                <div className="summary-product" key={item.id}>
                  <ProductPhoto product={item} />
                  <span>
                    {item.name} × {cart[item.id]}
                  </span>
                  <b>{money(item.price * cart[item.id])}</b>
                </div>
              ))}
              <hr />
              <div>
                <span>Subtotal</span>
                <b>{money(subtotal)}</b>
              </div>
              <div>
                <span>Delivery</span>
                <span>Demo</span>
              </div>
              <hr />
              <div className="total">
                <span>Total</span>
                <b>{money(subtotal)}</b>
              </div>
            </aside>
          </div>
        </main>
      )}

      {page === "checkout/success" && (
        <main className="page-wrap order-success">
          <div className="success-icon">✓</div>
          <p className="eyebrow">LOCAL DEMO COMPLETE</p>
          <h1>Demo Order Placed</h1>
          <p className="muted">
            This confirms the local checkout flow only. No payment was processed
            and no order was sent to a server.
          </p>
          <OrderSummary />
          <Link className="button gold" href="/products">
            CONTINUE SHOPPING
          </Link>
        </main>
      )}
      {page === "checkout/failure" && (
        <main className="page-wrap empty-state">
          <div className="failure-icon">!</div>
          <h1>Payment not completed</h1>
          <p className="muted">
            This local demo does not process payments. Your bag is still saved
            on this device.
          </p>
          <Link className="button gold" href="/checkout/payment">
            RETURN TO CHECKOUT
          </Link>
        </main>
      )}

      {(page === "login" ||
        page === "signup" ||
        page === "forgot-password") && (
        <main className="auth-layout">
          <section className="auth-visual">
            <p className="eyebrow">EVERYDAY GOURMET</p>
            <h1>
              Made for
              <br />
              <em>Modern Life.</em>
            </h1>
            <p>A thoughtful pantry begins with the ingredients you love.</p>
          </section>
          <section className="auth-panel">
            <Link href="/" className="wordmark">
              <b>V</b> VALORO<span>®</span>
            </Link>
            <h1>
              {page === "login"
                ? "Welcome Back"
                : page === "signup"
                  ? "Create Account"
                  : "Reset Password"}
            </h1>
            <p>
              {page === "login"
                ? "Sign in to your account"
                : "Your Valoro account, all in one place."}
            </p>
            <div className="local-notice">
              Account access is a visual demo. No sign-in or account data is
              sent.
            </div>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                setNotice(
                  "Authentication is not configured in this local demo.",
                );
              }}
            >
              <label>
                Email
                <input type="email" required placeholder="you@example.com" />
              </label>
              {page !== "forgot-password" && (
                <label>
                  Password
                  <input
                    type="password"
                    required
                    minLength={8}
                    placeholder="Enter your password"
                  />
                </label>
              )}
              <button className="button gold full">
                {page === "login"
                  ? "SIGN IN"
                  : page === "signup"
                    ? "CREATE ACCOUNT"
                    : "SEND RESET LINK"}
              </button>
            </form>
            <p className="fine">
              {page === "login" ? (
                <>
                  <Link href="/forgot-password">Forgot password?</Link>
                  　·　Don’t have an account?{" "}
                  <Link href="/signup">Create account</Link>
                </>
              ) : (
                <Link href="/login">Back to sign in</Link>
              )}
            </p>
          </section>
        </main>
      )}

      {![
        "home",
        "products",
        "cart",
        "checkout/address",
        "checkout/payment",
        "checkout/success",
        "checkout/failure",
        "login",
        "signup",
        "forgot-password",
      ].includes(page) &&
        !page.startsWith("products/") &&
        !page.startsWith("categories/") && (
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

  function OrderSummary() {
    return (
      <div className="order-card">
        <div>
          <span>Demo reference</span>
          <b>{lastOrder?.reference ?? "—"}</b>
        </div>
        <div>
          <span>Amount</span>
          <b>{money(lastOrder?.total ?? 0)}</b>
        </div>
        <div>
          <span>Delivery address</span>
          <b>{lastOrder?.address ?? "No saved order"}</b>
        </div>
      </div>
    );
  }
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
      <small>© 2026 VALORO · Local demonstration site</small>
    </footer>
  );
}
