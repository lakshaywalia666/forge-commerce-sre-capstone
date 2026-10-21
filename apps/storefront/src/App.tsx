import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Copy,
  Flame,
  LoaderCircle,
  Minus,
  Monitor,
  Moon,
  Package,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  ShoppingBag,
  Sun,
  Trash2,
  WifiOff,
  X,
} from "lucide-react";
import type { FormEvent } from "react";
import { createOrder, getOrder, getProducts, getPayment } from "./client";
import { APIError, cartProblem, cartTotal, money, uuid } from "./domain";
import type { FakePayment, Order, Payment, Product } from "./domain";
import { gear, Illustration } from "./Illustration";
import { CheckoutSession } from "./session";

function browserSession() {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}
const checkout = new CheckoutSession(browserSession(), createOrder);
const categories = ["All essentials", "Desk", "Connectivity"] as const;
type Category = (typeof categories)[number];
type Theme = "light" | "dark" | "system";
const details = (product: Product) => {
  switch (gear(product.sku)) {
    case "notebook":
      return {
        category: "Desk",
        tagline: "For the ideas worth keeping.",
        description:
          "A place for diagrams, discoveries and the occasional very good mistake.",
        tag: "THE THINKING TOOL",
      };
    case "cable":
      return {
        category: "Connectivity",
        tagline: "Make a better connection.",
        description:
          "The quiet essential that brings the pieces of your lab together.",
        tag: "THE CONNECTOR",
      };
    case "adapter":
      return {
        category: "Connectivity",
        tagline: "A little more possibility.",
        description:
          "One compact companion. More room for the things you want to connect.",
        tag: "THE MULTITASKER",
      };
    default:
      return {
        category: "Desk",
        tagline: "Ready for your next experiment.",
        description: "An essential for your local learning lab.",
        tag: "THE LAB ESSENTIAL",
      };
  }
};

function useCatalogue() {
  const [products, setProducts] = useState<Product[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const [refreshing, setRefreshing] = useState(false);
  const [updated, setUpdated] = useState<Date | null>(null);
  const sequence = useRef(0);
  const refresh = useCallback(async () => {
    const request = ++sequence.current;
    setRefreshing(true);
    try {
      const result = await getProducts();
      if (request !== sequence.current) return;
      setProducts(result);
      setStatus("ready");
      setUpdated(new Date());
    } catch {
      if (request === sequence.current) setStatus("error");
    } finally {
      if (request === sequence.current) setRefreshing(false);
    }
  }, []);
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh();
    }, 10_000);
    const focus = () => {
      void refresh();
    };
    window.addEventListener("focus", focus);
    return () => {
      sequence.current++;
      window.clearInterval(timer);
      window.removeEventListener("focus", focus);
    };
  }, [refresh]);
  return { products, status, refreshing, updated, refresh };
}

function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem("forge-supply-theme");
      if (saved === "light" || saved === "dark" || saved === "system")
        return saved;
    } catch {
      /* Appearance still works without storage. */
    }
    return "system";
  });
  useEffect(() => {
    const media = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      document.documentElement.dataset.theme =
        theme === "system" ? (media.matches ? "dark" : "light") : theme;
    };
    apply();
    media.addEventListener("change", apply);
    try {
      localStorage.setItem("forge-supply-theme", theme);
    } catch {
      /* Nonessential preference. */
    }
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  return { theme, setTheme };
}

export default function App() {
  const state = useSyncExternalStore(checkout.subscribe, checkout.getSnapshot);
  const { session, busy, storageReady, message } = state;
  const catalogue = useCatalogue();
  const { theme, setTheme } = useTheme();
  const [route, setRoute] = useState(
    () => location.hash.slice(1) || "catalogue",
  );
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<Category>("All essentials");
  const [inStock, setInStock] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const previousReceipt = useRef(session.receipt?.id);
  const wasBusy = useRef(false);
  const orderView = route === "orders" || route.startsWith("orders/");
  const count = session.cart.reduce((sum, item) => sum + item.quantity, 0);
  const locked = !!session.attempt || busy || !storageReady;
  const problem =
    catalogue.status === "ready"
      ? cartProblem(session.cart, catalogue.products)
      : "Refresh the catalogue before starting a new checkout.";
  const total = cartTotal(session.cart, catalogue.products);
  const filtered = catalogue.products.filter((product) => {
    const info = details(product);
    return (
      (category === "All essentials" || info.category === category) &&
      (!inStock || product.available > 0) &&
      `${product.name} ${product.sku} ${info.tagline}`
        .toLowerCase()
        .includes(search.trim().toLowerCase())
    );
  });

  useEffect(() => {
    const change = () => {
      setRoute(location.hash.slice(1) || "catalogue");
      requestAnimationFrame(() => {
        const anchor =
          location.hash === "#kit"
            ? "kit-title"
            : location.hash === "#collection"
              ? "collection-title"
              : location.hash === "#main"
                ? "main"
                : "page-title";
        const target = document.getElementById(anchor);
        target?.focus({ preventScroll: true });
        if (["#kit", "#collection", "#main"].includes(location.hash))
          target?.scrollIntoView({ block: "start", behavior: "instant" });
        else window.scrollTo({ top: 0, behavior: "instant" });
      });
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  useEffect(() => {
    if (
      session.receipt &&
      session.receipt.id !== previousReceipt.current &&
      !session.attempt
    )
      location.hash = "orders/" + session.receipt.id;
    previousReceipt.current = session.receipt?.id;
    if (wasBusy.current && !busy) void catalogue.refresh();
    wasBusy.current = busy;
  }, [session.receipt, session.attempt, busy, catalogue.refresh]);

  const add = (product: Product) => {
    const current =
      session.cart.find((item) => item.product_id === product.id)?.quantity ||
      0;
    if (
      locked ||
      catalogue.status !== "ready" ||
      current >= product.available ||
      current >= 100
    )
      return;
    checkout.setQuantity(product.id, current + 1);
    if (
      checkout
        .getSnapshot()
        .session.cart.find((item) => item.product_id === product.id)
        ?.quantity ===
      current + 1
    )
      setAnnouncement(`${product.name} added to your kit.`);
  };

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <div className="practice-bar">
        <span className="practice-dot" /> A real little store. A practice world.{" "}
        <span className="practice-detail">
          Synthetic products · No payment or personal details
        </span>
      </div>
      <header className="site-header">
        <a href="#catalogue" className="brand" aria-label="Forge Supply home">
          <span className="brand-icon">
            <Flame size={22} strokeWidth={1.8} />
          </span>
          <span>
            forge<span className="brand-divider">/</span>
            <strong>supply</strong>
          </span>
        </a>
        <nav aria-label="Main navigation">
          <a
            className={!orderView ? "selected" : ""}
            href="#catalogue"
            aria-current={!orderView ? "page" : undefined}
          >
            The collection
          </a>
          <a
            className={orderView ? "selected" : ""}
            href="#orders"
            aria-current={orderView ? "page" : undefined}
          >
            Your orders
          </a>
        </nav>
        <div className="header-actions">
          <label className="theme-select">
            <span className="sr-only">Appearance</span>
            {theme === "dark" ? (
              <Moon size={17} />
            ) : theme === "light" ? (
              <Sun size={17} />
            ) : (
              <Monitor size={17} />
            )}
            <select
              aria-label="Appearance"
              value={theme}
              onChange={(event) => setTheme(event.target.value as Theme)}
            >
              <option value="system">System</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </select>
          </label>
          <a
            href="#kit"
            className="kit-link"
            aria-label={`Your kit, ${count} ${count === 1 ? "item" : "items"}`}
          >
            <ShoppingBag size={18} />
            <span>Your kit</span>
            <b>{count}</b>
          </a>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {session.attempt && (
          <div className="saved-banner" role="status">
            <ShieldCheck size={21} />
            <div>
              <strong>A checkout is waiting for confirmation.</strong>
              <span>
                Your kit is saved in this tab. Retry the saved checkout to find
                out whether it was reserved.
              </span>
            </div>
            <a href="#kit">
              Go to checkout <ArrowRight size={16} />
            </a>
          </div>
        )}
        {!storageReady && (
          <div className="error-banner" role="alert">
            {message}
          </div>
        )}
        {orderView ? (
          <Orders
            id={route.startsWith("orders/") ? route.slice(7) : ""}
            receipt={session.receipt}
            replayed={
              state.replayed && route === "orders/" + session.receipt?.id
            }
          />
        ) : (
          <>
            <section className="hero" aria-labelledby="page-title">
              <div>
                <p className="eyebrow">
                  <span /> SMALL COLLECTION. BIG POSSIBILITIES.
                </p>
                <h1 id="page-title" tabIndex={-1}>
                  Good gear.
                  <br />
                  <span>Better experiments.</span>
                </h1>
                <p className="hero-copy">
                  A few essentials for your next build.
                  <br className="desktop-break" /> Put your kit together. See
                  where it takes you.
                </p>
                <a href="#collection" className="text-link">
                  Explore the collection <ArrowDown size={16} />
                </a>
              </div>
              <div className="hero-note">
                <div className="note-symbol">
                  <Flame size={39} strokeWidth={1.3} />
                </div>
                <p>
                  For the curious.
                  <br />
                  For the builders.
                  <br />
                  <em>For the next attempt.</em>
                </p>
                <span>THE FORGE WAY — EST. 2026</span>
              </div>
              <div className="hero-number" aria-hidden="true">
                01—03
              </div>
            </section>
            <div className="shop-layout">
              <section
                id="collection"
                className="collection"
                aria-labelledby="collection-title"
              >
                <div className="section-heading">
                  <div>
                    <p className="eyebrow">01 / THE COLLECTION</p>
                    <h2 id="collection-title" tabIndex={-1}>
                      Build your everyday kit<span>.</span>
                    </h2>
                  </div>
                  <button
                    className="refresh-button"
                    onClick={() => void catalogue.refresh()}
                    disabled={catalogue.refreshing}
                    aria-label="Refresh available stock"
                  >
                    <RefreshCw
                      size={15}
                      className={catalogue.refreshing ? "spin" : ""}
                    />
                    <span>Refresh stock</span>
                  </button>
                </div>
                <div className="filters">
                  <div
                    className="category-tabs"
                    role="group"
                    aria-label="Product category"
                  >
                    {categories.map((item) => (
                      <button
                        key={item}
                        aria-pressed={category === item}
                        className={category === item ? "active" : ""}
                        onClick={() => setCategory(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                  <label className="search-box">
                    <Search size={16} />
                    <span className="sr-only">Search products</span>
                    <input
                      type="search"
                      value={search}
                      onChange={(event) => setSearch(event.target.value)}
                      placeholder="Find your essential…"
                    />
                  </label>
                </div>
                <div className="collection-meta">
                  <span>
                    {catalogue.status === "loading"
                      ? "Finding your essentials…"
                      : `${filtered.length} ${filtered.length === 1 ? "essential" : "essentials"}`}
                  </span>
                  <label>
                    <input
                      type="checkbox"
                      checked={inStock}
                      onChange={(event) => setInStock(event.target.checked)}
                    />{" "}
                    In stock only
                  </label>
                </div>
                {catalogue.status === "error" && (
                  <div className="error-banner" role="alert">
                    <WifiOff size={20} />
                    <div>
                      <strong>The store is taking a breather.</strong>
                      <span>
                        We couldn't refresh prices and stock.{" "}
                        {catalogue.products.length
                          ? "The collection below is from the last successful refresh."
                          : "Please try again in a moment."}{" "}
                        New checkouts are paused.
                      </span>
                    </div>
                    <button
                      className="text-link"
                      onClick={() => void catalogue.refresh()}
                    >
                      Try again <RefreshCw size={15} />
                    </button>
                  </div>
                )}
                {catalogue.status === "loading" ? (
                  <div
                    className="product-grid"
                    aria-label="Loading products"
                    aria-busy="true"
                  >
                    {[1, 2, 3].map((item) => (
                      <div className="product-skeleton" key={item}>
                        <div />
                        <span />
                        <span />
                      </div>
                    ))}
                  </div>
                ) : filtered.length ? (
                  <div className="product-grid">
                    {filtered.map((product, index) => {
                      const info = details(product);
                      const quantity =
                        session.cart.find(
                          (item) => item.product_id === product.id,
                        )?.quantity || 0;
                      const limit =
                        quantity >= Math.min(100, product.available);
                      return (
                        <article className="product-card" key={product.id}>
                          <div
                            className={`product-visual visual-${gear(product.sku)}`}
                          >
                            <span className="product-index">
                              F / {String(index + 1).padStart(2, "0")}
                            </span>
                            <span className="product-tag">{info.category}</span>
                            <Illustration kind={gear(product.sku)} />
                          </div>
                          <div className="product-info">
                            <span className="product-eyebrow">{info.tag}</span>
                            <h3>{product.name}</h3>
                            <p className="product-tagline">{info.tagline}</p>
                            <p className="product-description">
                              {info.description}
                            </p>
                            <div className="price-row">
                              <strong>{money(product.unit_price_minor)}</strong>
                              <span
                                className={`stock ${product.available ? "" : "sold-out"}`}
                              >
                                <i />
                                {product.available
                                  ? `${product.available} available`
                                  : "Out of stock"}
                              </span>
                            </div>
                            <button
                              className="add-button"
                              onClick={() => add(product)}
                              disabled={
                                locked ||
                                catalogue.status !== "ready" ||
                                product.available === 0 ||
                                limit
                              }
                              aria-label={`Add ${product.name} to kit`}
                            >
                              {product.available === 0
                                ? "Back soon"
                                : limit
                                  ? "Available quantity in kit"
                                  : quantity
                                    ? `Add another · ${quantity} in kit`
                                    : "Add to kit"}
                              <Plus size={17} />
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                ) : (
                  catalogue.status === "ready" && (
                    <div className="empty-state">
                      <Search size={32} strokeWidth={1.3} />
                      <h3>
                        {catalogue.products.length
                          ? "Nothing here just yet."
                          : "The collection is empty."}
                      </h3>
                      <p>
                        {catalogue.products.length
                          ? "Try another search or open up your filters."
                          : "New essentials will appear here when they're available."}
                      </p>
                      {catalogue.products.length > 0 && (
                        <button
                          className="text-link"
                          onClick={() => {
                            setSearch("");
                            setCategory("All essentials");
                            setInStock(false);
                          }}
                        >
                          Reset filters <X size={15} />
                        </button>
                      )}
                    </div>
                  )
                )}
                <div className="collection-footnote">
                  <span
                    className={`live-dot ${catalogue.status === "error" ? "offline" : ""}`}
                  />
                  {catalogue.status === "ready" && catalogue.updated
                    ? `Stock checked ${catalogue.updated.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}. Availability is confirmed when you reserve.`
                    : catalogue.status === "loading"
                      ? "Connecting to the store…"
                      : "Live stock is temporarily unavailable."}
                </div>
                <div className="promise-strip">
                  <div>
                    <Package size={20} />
                    <span>
                      <strong>Small, considered collection</strong>
                      <small>Just the essentials for your lab.</small>
                    </span>
                  </div>
                  <div>
                    <ShieldCheck size={20} />
                    <span>
                      <strong>A safe place to experiment</strong>
                      <small>No payments. No personal details.</small>
                    </span>
                  </div>
                </div>
              </section>
              <aside id="kit" className="cart" aria-labelledby="kit-title">
                <div className="cart-heading">
                  <div>
                    <p className="eyebrow">02 / YOUR SELECTION</p>
                    <h2 id="kit-title" tabIndex={-1}>
                      Your kit<span>.</span>
                    </h2>
                  </div>
                  <span className="cart-count">
                    {String(count).padStart(2, "0")}
                  </span>
                </div>
                {!session.cart.length ? (
                  <div className="empty-cart">
                    <div>
                      <ShoppingBag size={30} strokeWidth={1.2} />
                    </div>
                    <h3>A little room for possibility.</h3>
                    <p>
                      Your kit is empty.
                      <br />
                      Add an essential to get started.
                    </p>
                  </div>
                ) : (
                  <>
                    <ul className="cart-items">
                      {session.cart.map((item) => {
                        const product = catalogue.products.find(
                          (product) => product.id === item.product_id,
                        );
                        const name = product?.name || "Saved lab essential";
                        return (
                          <li className="cart-item" key={item.product_id}>
                            <div className="cart-thumbnail">
                              {product ? (
                                <Illustration kind={gear(product.sku)} />
                              ) : (
                                <Package size={26} />
                              )}
                            </div>
                            <div className="cart-item-main">
                              <div className="cart-item-top">
                                <h3>{name}</h3>
                                <button
                                  className="icon-button"
                                  aria-label={`Remove ${name}`}
                                  disabled={locked}
                                  onClick={() =>
                                    checkout.setQuantity(item.product_id, 0)
                                  }
                                >
                                  <X size={15} />
                                </button>
                              </div>
                              <span className="cart-unit">
                                {product
                                  ? `${money(product.unit_price_minor)} each`
                                  : "Refresh catalogue for price"}
                              </span>
                              <div className="cart-item-bottom">
                                <div className="quantity-control">
                                  <button
                                    aria-label={`Decrease ${name} quantity`}
                                    disabled={locked}
                                    onClick={() =>
                                      checkout.setQuantity(
                                        item.product_id,
                                        item.quantity - 1,
                                      )
                                    }
                                  >
                                    <Minus size={12} />
                                  </button>
                                  <label>
                                    <span className="sr-only">
                                      {name} quantity
                                    </span>
                                    <input
                                      type="number"
                                      min="1"
                                      max="100"
                                      inputMode="numeric"
                                      value={item.quantity}
                                      disabled={locked}
                                      onChange={(event) => {
                                        const quantity = Number(
                                          event.target.value,
                                        );
                                        if (quantity > 0)
                                          checkout.setQuantity(
                                            item.product_id,
                                            quantity,
                                          );
                                      }}
                                    />
                                  </label>
                                  <button
                                    aria-label={`Increase ${name} quantity`}
                                    disabled={
                                      locked ||
                                      item.quantity >=
                                        Math.min(100, product?.available ?? 100)
                                    }
                                    onClick={() =>
                                      checkout.setQuantity(
                                        item.product_id,
                                        item.quantity + 1,
                                      )
                                    }
                                  >
                                    <Plus size={12} />
                                  </button>
                                </div>
                                <strong>
                                  {product
                                    ? money(
                                        item.quantity *
                                          product.unit_price_minor,
                                      )
                                    : "—"}
                                </strong>
                              </div>
                              {product &&
                                item.quantity > product.available &&
                                !session.attempt && (
                                  <span className="stock-warning">
                                    {product.available} available — update
                                    quantity
                                  </span>
                                )}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                    {!locked && (
                      <button
                        className="clear-cart text-link"
                        onClick={() => checkout.clearCart()}
                      >
                        <Trash2 size={12} /> Clear kit
                      </button>
                    )}
                  </>
                )}
                <div className="cart-summary">
                  <div>
                    <span>Items subtotal</span>
                    <span>{total === null ? "—" : money(total)}</span>
                  </div>
                  <div>
                    <span>Payment today</span>
                    <span>No charge</span>
                  </div>
                  <div className="total">
                    <strong>Kit value</strong>
                    <strong>{total === null ? "—" : money(total)}</strong>
                  </div>
                </div>
                {storageReady && message && (
                  <p
                    className={`checkout-message ${session.attempt ? "uncertain" : ""}`}
                    role="alert"
                  >
                    {message}
                  </p>
                )}
                {session.attempt && !message && (
                  <p className="checkout-message uncertain">
                    This tab has a saved checkout. Retry it to retrieve or
                    complete the same reservation.
                  </p>
                )}
                {!session.attempt && session.cart.length > 0 && problem && (
                  <p className="cart-problem">{problem}</p>
                )}
                <div className="payment-choice">
                  <label htmlFor="fake-payment">Practice payment outcome</label>
                  <select id="fake-payment" value={session.fakePayment ?? "approve"} disabled={locked} onChange={(event) => checkout.setFakePayment(event.target.value as FakePayment)}>
                    <option value="approve">Approve</option>
                    <option value="decline">Decline and return stock</option>
                    <option value="retry_once">Temporary failure, then approve</option>
                    <option value="always_fail">Fail until retries are exhausted</option>
                  </select>
                  <small>Simulation only. No card details or real money.</small>
                </div>
                <button
                  className="checkout-button"
                  disabled={
                    busy || !storageReady || (!session.attempt && !!problem)
                  }
                  onClick={() => void checkout.checkout(catalogue.products)}
                >
                  {busy ? (
                    <>
                      <LoaderCircle size={17} className="spin" /> Confirming
                      your kit…
                    </>
                  ) : (
                    <>
                      {session.attempt
                        ? "Retry saved checkout"
                        : "Reserve your kit"}
                      <ArrowRight size={18} />
                    </>
                  )}
                </button>
                <p className="checkout-note">
                  <ShieldCheck size={13} />{" "}
                  {session.attempt
                    ? "Your saved checkout stays the same."
                    : "Practice order. No payment is taken."}
                </p>
                <div className="cart-bottom">
                  <span>Made for learning.</span>
                  <Flame size={17} />
                </div>
              </aside>
            </div>
          </>
        )}
      </main>
      <footer>
        <a href="#catalogue" className="brand footer-brand">
          <Flame size={18} /> forge / supply
        </a>
        <span>A small store for your next big idea.</span>
        <span>LOCAL LAB · SYNTHETIC GOODS · 2026</span>
      </footer>
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
    </>
  );
}

function Orders({
  id,
  receipt,
  replayed,
}: {
  id: string;
  receipt: Order | null;
  replayed: boolean;
}) {
  const [input, setInput] = useState(id);
  const [validation, setValidation] = useState("");
  const [order, setOrder] = useState<Order | null>(
    receipt?.id === id ? receipt : null,
  );
  const [status, setStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [copied, setCopied] = useState("");
  const paymentSettled = useCallback(() => setReload((value) => value + 1), []);
  useEffect(() => {
    setInput(id);
    setCopied("");
    if (!id || !uuid.test(id)) {
      setOrder(null);
      setStatus("ready");
      return;
    }
    let active = true;
    setOrder((previous) => previous?.id === id ? previous : receipt?.id === id ? receipt : null);
    setStatus("loading");
    setError("");
    getOrder(id)
      .then((result) => {
        if (active) {
          setOrder(result);
          setStatus("ready");
        }
      })
      .catch((error) => {
        if (!active) return;
        setStatus("error");
        setError(
          error instanceof APIError && error.status === 404
            ? "That order wasn't found. Check the full ID from your confirmation and try again."
            : "We couldn't reach your order. Try refreshing in a moment.",
        );
      });
    return () => {
      active = false;
    };
  }, [id, receipt, reload]);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const value = input.trim();
    if (!uuid.test(value)) {
      setValidation("Enter the full order ID from your confirmation.");
      return;
    }
    setValidation("");
    location.hash = "orders/" + value.toLowerCase();
    setReload((value) => value + 1);
  };
  return (
    <section className="orders-page">
      <div className="orders-header">
        <p className="eyebrow">YOUR FORGE SUPPLY ORDERS</p>
        <h1 id="page-title" tabIndex={-1}>
          {order
            ? "A good start to your next build."
            : "Keep track of your kit."}
        </h1>
        <p>
          {order
            ? "Your essentials have a place in the lab. Here's your reservation."
            : "Look up a reservation with the order ID from your confirmation."}
        </p>
      </div>
      <div className="orders-layout">
        <div className="order-content">
          {status === "loading" && !order && id && (
            <div className="empty-state" role="status">
              <LoaderCircle size={28} className="spin" />
              <h2>Finding your reservation…</h2>
            </div>
          )}
          {status === "error" && (
            <div className="error-banner" role="alert">
              <WifiOff size={20} />
              <div>
                <strong>{error}</strong>
                {order && (
                  <span>
                    The confirmation below was saved in this tab. It has not
                    been verified by the service.
                  </span>
                )}
              </div>
            </div>
          )}
          {order ? (
            <article className="receipt" aria-labelledby="receipt-title">
              <div className="receipt-top">
                <span className="confirmation-icon">
                  <Check size={28} />
                </span>
                <div>
                  <p className="eyebrow">
                    {status === "ready"
                      ? order.status === "confirmed" ? "ORDER CONFIRMED" : order.status === "payment_failed" ? "PAYMENT SIMULATION FAILED" : "RESERVATION CONFIRMED"
                      : "SAVED CONFIRMATION"}
                  </p>
                  <h2 id="receipt-title">{order.status === "confirmed" ? "Your practice order is confirmed." : order.status === "payment_failed" ? "Your stock has been returned." : "Your kit is reserved."}</h2>
                  <p>
                    {replayed
                      ? "Your saved checkout returned the original order. No extra stock was reserved."
                      : "No payment was taken. This is a synthetic lab order."}
                  </p>
                </div>
              </div>
              <PaymentPanel key={order.id} orderId={order.id} onSettled={paymentSettled} />
              <div className="order-reference">
                <span>ORDER ID</span>
                <div>
                  <code>{order.id}</code>
                  <button
                    className="icon-button"
                    aria-label="Copy order ID"
                    onClick={() => {
                      navigator.clipboard
                        .writeText(order.id)
                        .then(() => setCopied("Order ID copied."))
                        .catch(() =>
                          setCopied("Copy the displayed order ID manually."),
                        );
                    }}
                  >
                    <Copy size={15} />
                  </button>
                </div>
                <small>
                  {new Date(order.created_at).toLocaleString("en-IN", {
                    dateStyle: "medium",
                    timeStyle: "short",
                  })}
                </small>
                <span className="copy-status" role="status">
                  {copied}
                </span>
              </div>
              <ul className="receipt-items">
                {order.items.map((item) => (
                  <li key={item.product_id}>
                    <span className="receipt-thumb">
                      <Illustration kind={gear(item.sku)} />
                    </span>
                    <div>
                      <h3>{item.name}</h3>
                      <span>
                        {item.quantity} × {money(item.unit_price_minor)}
                      </span>
                    </div>
                    <strong>{money(item.subtotal_minor)}</strong>
                  </li>
                ))}
              </ul>
              <div className="receipt-total">
                <span>
                  Total kit value <small>INR · No payment taken</small>
                </span>
                <strong>{money(order.total_minor)}</strong>
              </div>
              <div className="receipt-actions">
                <a href="#catalogue" className="text-link">
                  <ArrowLeft size={16} /> Back to the collection
                </a>
                <button
                  className="text-link"
                  onClick={() => setReload((value) => value + 1)}
                  disabled={status === "loading"}
                >
                  <RefreshCw
                    size={14}
                    className={status === "loading" ? "spin" : ""}
                  />{" "}
                  Refresh order
                </button>
              </div>
            </article>
          ) : (
            !id && (
              <div className="order-placeholder">
                <Package size={60} strokeWidth={1} />
                <h2>Every good build starts somewhere.</h2>
                <p>Your order details will appear here.</p>
                <a href="#catalogue" className="text-link">
                  Find your essentials <ArrowRight size={15} />
                </a>
              </div>
            )
          )}
          {!order && status === "error" && (
            <button
              className="secondary-button"
              onClick={() => setReload((value) => value + 1)}
            >
              Try again <RefreshCw size={15} />
            </button>
          )}
        </div>
        <aside className="lookup-card">
          <p className="eyebrow">FIND A RESERVATION</p>
          <h2>Your order, at a glance.</h2>
          <form onSubmit={submit}>
            <label htmlFor="order-id">Order ID</label>
            <input
              id="order-id"
              value={input}
              onChange={(event) => {
                setInput(event.target.value);
                setValidation("");
              }}
              placeholder="Paste your full order ID"
              autoCapitalize="none"
              spellCheck={false}
              aria-describedby={validation ? "lookup-error" : "lookup-help"}
              aria-invalid={!!validation}
            />
            {validation ? (
              <p className="field-error" id="lookup-error" role="alert">
                {validation}
              </p>
            ) : (
              <p id="lookup-help">
                You'll find this on your reservation confirmation.
              </p>
            )}
            <button className="secondary-button" type="submit">
              Find order <ArrowRight size={16} />
            </button>
          </form>
          {receipt && receipt.id !== id && (
            <div className="last-order">
              <span>LAST ORDER IN THIS TAB</span>
              <a href={`#orders/${receipt.id}`}>
                <CheckCircle2 size={16} />
                {receipt.id.slice(0, 8)}…<ArrowRight size={14} />
              </a>
            </div>
          )}
          <div className="lookup-note">
            <ShieldCheck size={18} />
            <p>
              Keep your confirmation ID. This practice store doesn't collect
              your name, email or address.
            </p>
          </div>
        </aside>
      </div>
    </section>
  );
}

function PaymentPanel({ orderId, onSettled }: { orderId: string; onSettled: () => void }) {
  const [payment, setPayment] = useState<Payment | null | undefined>(undefined);
  const [unavailable, setUnavailable] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const notified = useRef(false);
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const result = await getPayment(orderId);
        if (!active) return;
        setPayment(result); setUnavailable(false);
        if (result?.status === "pending") timer = window.setTimeout(() => void load(), 2000);
        else if (result && !notified.current) { notified.current = true; onSettled(); }
      } catch {
        if (active) { setUnavailable(true); timer = window.setTimeout(() => void load(), 5000); }
      }
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [orderId, onSettled, refresh]);
  const title = unavailable ? "Payment status unavailable" : payment === undefined ? "Checking payment simulation…" : payment === null ? "Earlier reservation" : { pending: "Fake payment pending", succeeded: "Fake payment approved", declined: "Fake payment declined", failed: "Fake payment retries exhausted" }[payment.status];
  const detail = unavailable ? "The last result may be out of date. We will retry the status check." : payment === null ? "This reservation predates payment processing. No payment task was created." : payment?.status === "pending" ? "Your reservation is saved. Processing will continue when the worker is available." : payment?.status === "succeeded" ? "Simulation completed. Your reserved stock is confirmed." : payment ? "The reservation was released and its stock returned. You can start a new practice order." : "Loading the latest result.";
  return <section className={`payment-panel ${payment?.status ?? "pending"}`} aria-label="Payment simulation" aria-live="polite">
    <span className="eyebrow">PAYMENT SIMULATION · NO REAL MONEY</span>
    <h3>{title}</h3><p>{detail}</p>
    {payment && <small>{payment.attempts} of 5 processing attempts · {payment.scenario.replaceAll("_", " ")}</small>}
    {unavailable && <button className="text-link" onClick={() => setRefresh((value) => value + 1)}>Refresh payment status <RefreshCw size={14} /></button>}
  </section>;
}
