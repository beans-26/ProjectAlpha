import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchOnlineMenu, fetchOnlineTrack, resubmitOnlineReceipt, submitOnlineOrder } from "../api/online.js";
import logoImg from "../assets/logo.jpg";
import { formatPeso } from "../utils/money.js";
import { cropToQr } from "../utils/qrCrop.js";
import { shrinkImage } from "../utils/shrinkImage.js";
import { pollWhileVisible } from "../utils/visiblePoll.js";
import PrivacyPage from "./PrivacyPage.jsx";
import "./online.css";

const CART_KEY = "online_checkout_v1";
const EMPTY_CUSTOMER = { name: "", email: "" };
const RECEIPT_TYPES = ["image/jpeg", "image/png", "image/webp"];
const RECEIPT_MAX_BYTES = 5 * 1024 * 1024;
// A picked screenshot may be bigger than RECEIPT_MAX_BYTES: it is shrunk on the phone first.
const RECEIPT_PICK_MAX_BYTES = 25 * 1024 * 1024;

/** Check a picked screenshot and shrink it for upload. Returns { file } or { error }. */
async function prepareReceipt(picked) {
  if (!RECEIPT_TYPES.includes(picked.type)) {
    return { error: "Please upload a screenshot in JPG, PNG or WebP format." };
  }
  if (picked.size > RECEIPT_PICK_MAX_BYTES) {
    return { error: "That file is too large. Please choose a screenshot." };
  }
  const file = await shrinkImage(picked);
  if (file.size > RECEIPT_MAX_BYTES) {
    return { error: "That screenshot is too large. Please choose a smaller one." };
  }
  return { file };
}
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const PROGRESS_LABELS = ["Order submitted", "Checking payment", "Preparing your order", "Your order is ready for pickup"];

/** Capital letter at the start of each word, as the customer types. */
function capitalizeWords(value) {
  return value.replace(/(^|\s)(\S)/g, (_, space, letter) => space + letter.toUpperCase());
}

function newId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "");
  // Older browsers: still use the secure random source, never Math.random (the key must be unguessable).
  if (typeof crypto !== "undefined" && crypto.getRandomValues) {
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  }
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}${Math.random().toString(36).slice(2, 12)}`;
}

/** Cart lines grouped by product and sorted by name, so related items (e.g. "Burgers" and "Plain burger") sit together. */
function groupCart(cart) {
  const groups = [];
  const byProduct = new Map();
  for (const line of cart) {
    let group = byProduct.get(line.productId);
    if (!group) {
      group = { productId: line.productId, lines: [] };
      byProduct.set(line.productId, group);
      groups.push(group);
    }
    group.lines.push(line);
  }
  return groups.sort((a, b) =>
    a.lines[0].productName.localeCompare(b.lines[0].productName, undefined, { sensitivity: "base" }),
  );
}

/** Same cart and email -> same string. Used to decide whether a retry key still fits the order. */
function checkoutSignature(cart, customer) {
  const lines = cart
    .map((line) => `${line.productId}:${line.variantId ?? ""}:${line.quantity}`)
    .sort()
    .join("|");
  return `${(customer.email || "").trim().toLowerCase()}#${lines}`;
}

function loadSaved() {
  try {
    const raw = localStorage.getItem(CART_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : null;
  } catch {
    return null;
  }
}

function saveState(state) {
  try {
    localStorage.setItem(CART_KEY, JSON.stringify(state));
  } catch {
    // Private browsing or full storage: the flow still works, it just can't resume.
  }
}

function clearSaved() {
  try {
    localStorage.removeItem(CART_KEY);
  } catch {
    // Nothing to clear.
  }
}

/** Public entry point for /order, /track/<token> and /privacy. Staff login is not involved. */
export default function OnlineFlow({ path, navigate }) {
  if (path.replace(/\/+$/, "") === "/privacy") return <PrivacyPage navigate={navigate} />;
  const trackMatch = path.match(/^\/track\/([^/]+)$/);
  if (trackMatch) {
    return <TrackPage token={decodeURIComponent(trackMatch[1])} navigate={navigate} />;
  }
  return <OrderFlow path={path} navigate={navigate} />;
}

// Each checkout step has its own address, so the URL always says which page the customer is on.
const STEP_PATHS = { menu: "/order", cart: "/order/cart", pay: "/order/pay", receipt: "/order/receipt" };

function stepFromPath(path) {
  const clean = (path || "").replace(/\/+$/, "");
  if (clean === "/order/cart") return "cart";
  if (clean === "/order/pay") return "pay";
  if (clean === "/order/receipt") return "receipt";
  return "menu";
}

function OrderFlow({ path, navigate }) {
  const saved = useMemo(() => loadSaved(), []);
  const [menu, setMenu] = useState(null);
  const [menuError, setMenuError] = useState("");
  // The step comes from the URL, not from saved state, so /order always opens the menu.
  const step = stepFromPath(path);
  const setStep = (next) => navigate(STEP_PATHS[next] || STEP_PATHS.menu);
  // Drop saved lines with no valid quantity, so an empty cart never looks like it has items.
  const [cart, setCart] = useState(() =>
    Array.isArray(saved?.cart)
      ? saved.cart.filter((line) => line && Number(line.quantity) > 0)
      : [],
  );
  const [customer, setCustomer] = useState({ ...EMPTY_CUSTOMER, ...(saved?.customer || {}) });
  // The key is kept with the saved state, so a retry after a dropped connection
  // cannot create a second order.
  // The retry key for this exact checkout: { key, sig }. sig records the cart and email it was made for,
  // so a changed order gets a new key instead of replaying the earlier one.
  const [attemptKey, setAttemptKey] = useState(
    saved?.attemptKey && typeof saved.attemptKey === "object" && saved.attemptKey.key ? saved.attemptKey : null,
  );
  // I've paid only unlocks after the QR was saved. Kept with the saved state so it survives the trip to the payment app.
  const [qrSaved, setQrSaved] = useState(Boolean(saved?.qrSaved));

  useEffect(() => {
    saveState({ cart, customer, attemptKey, qrSaved });
  }, [cart, customer, attemptKey, qrSaved]);

  // An empty cart means the menu. Without this, a saved "cart" step stays hidden behind the menu
  // and jumps into view the moment the first item is added.
  useEffect(() => {
    if (cart.length === 0 && step !== "menu") navigate(STEP_PATHS.menu, true);
  }, [cart.length, step]);

  async function loadMenu() {
    setMenuError("");
    try {
      setMenu(await fetchOnlineMenu());
    } catch (err) {
      setMenuError(err.message);
    }
  }

  useEffect(() => {
    loadMenu();
  }, []);

  const total = cart.reduce((sum, line) => sum + line.unitPrice * line.quantity, 0);
  const itemCount = cart.reduce((sum, line) => sum + line.quantity, 0);

  // Each add records which product was added and when, so the card and cart bar can pulse.
  const [added, setAdded] = useState(null);
  // Counts adds so the cart bar can restart its pulse each time; never cleared.
  const [addCount, setAddCount] = useState(0);

  // The pulse is over after a second. Clearing the marker stops it replaying when the menu is redrawn
  // (for example after emptying the cart and coming back).
  useEffect(() => {
    if (!added) return undefined;
    const timer = setTimeout(() => setAdded(null), 1000);
    return () => clearTimeout(timer);
  }, [added]);

  function addToCart(product, variant) {
    const key = `${product.id}-${variant ? variant.id : "base"}`;
    setAdded({ productId: product.id, n: Date.now() + Math.random() });
    setAddCount((count) => count + 1);
    setCart((current) => {
      const existing = current.find((line) => line.key === key);
      if (existing) {
        return current.map((line) =>
          line.key === key ? { ...line, quantity: Math.min(line.quantity + 1, 999) } : line,
        );
      }
      return [
        ...current,
        {
          key,
          productId: product.id,
          productName: product.name,
          imageUrl: product.image_url || "",
          category: product.category || "",
          variantId: variant ? variant.id : null,
          variantName: variant ? variant.name : "",
          unitPrice: Number(variant ? variant.price : product.price),
          quantity: 1,
        },
      ];
    });
  }

  function changeQuantity(key, delta) {
    setCart((current) =>
      current
        .map((line) => (line.key === key ? { ...line, quantity: line.quantity + delta } : line))
        .filter((line) => line.quantity > 0),
    );
  }

  if (menuError && !menu) {
    return (
      <Shell navigate={navigate}>
        <div className="online-card">
          <p className="online-error" role="alert">{menuError}</p>
          <button type="button" className="online-btn" onClick={loadMenu}>Try again</button>
        </div>
      </Shell>
    );
  }

  if (!menu) {
    return (
      <Shell navigate={navigate}>
        <div className="online-card online-loading">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <p>Loading the menu...</p>
        </div>
      </Shell>
    );
  }

  if (!menu.shop.open) {
    return (
      <Shell navigate={navigate} shopName={menu.shop.name}>
        <div className="online-card">
          <h2>Online ordering is closed right now</h2>
          <p>Please come back later, or visit us at {menu.shop.address || "the stall"}.</p>
        </div>
      </Shell>
    );
  }

  const shell = { navigate, shopName: menu.shop.name };

  // An emptied cart always sends the customer back to the menu.
  const knownSteps = ["menu", "cart", "pay", "receipt"];
  const activeStep = cart.length === 0 || !knownSteps.includes(step) ? "menu" : step;

  if (activeStep === "menu") {
    return (
      <Shell {...shell} wide>
        <MenuStep
          menu={menu}
          cart={cart}
          total={total}
          itemCount={itemCount}
          onAdd={addToCart}
          added={added}
          addCount={addCount}
          onChange={changeQuantity}
          onClear={() => setCart([])}
          onViewCart={() => setStep("cart")}
          onContinue={() => setStep("pay")}
        />
      </Shell>
    );
  }

  if (activeStep === "cart") {
    return (
      <Shell {...shell}>
        <CartStep
          cart={cart}
          products={menu.products}
          total={total}
          itemCount={itemCount}
          shopName={menu.shop.name}
          address={menu.shop.address}
          onChange={changeQuantity}
          onBack={() => setStep("menu")}
          onReview={() => setStep("pay")}
        />
      </Shell>
    );
  }

  if (activeStep === "pay") {
    return (
      <Shell {...shell}>
        <PayStep
          payment={menu.payment}
          total={total}
          qrSaved={qrSaved}
          customer={customer}
          onCustomerChange={setCustomer}
          onBack={() => setStep("cart")}
          onSaved={() => setQrSaved(true)}
          onPaid={() => {
            const sig = checkoutSignature(cart, customer);
            setAttemptKey((current) => (current && current.sig === sig ? current : { key: newId(), sig }));
            setStep("receipt");
          }}
        />
      </Shell>
    );
  }

  return (
    <Shell {...shell}>
      <ReceiptStep
        cart={cart}
        total={total}
        customer={customer}
        attemptKey={attemptKey?.key}
        onBack={() => setStep("pay")}
        onSubmitted={(order) => {
          clearSaved();
          navigate(`/track/${order.tracking_token}`, true);
        }}
      />
    </Shell>
  );
}

function Shell({ children, shopName, navigate, wide = false }) {
  return (
    <main className="online-shell">
      <header className="online-header">
        <button type="button" className="online-brand" onClick={() => navigate("/order")}>
          <img src={logoImg} alt="" className="online-brand-logo" />
          <span>{shopName || "Hotdog ni Besh"}</span>
        </button>
      </header>
      <div className={`online-body ${wide ? "online-body--wide" : ""}`}>{children}</div>
      <footer className="online-footer">
        <a
          href="/privacy"
          onClick={(event) => {
            event.preventDefault();
            navigate("/privacy");
          }}
        >
          Privacy &amp; Cookies
        </a>
        <p className="online-copyright">© {shopName || "Hotdog ni Besh"}</p>
      </footer>
    </main>
  );
}

function MenuStep({ menu, cart, total, itemCount, onAdd, onChange, onClear, onViewCart, onContinue, added, addCount }) {
  const [chooser, setChooser] = useState(null);

  const groups = useMemo(() => {
    const byCategory = new Map();
    for (const product of menu.products) {
      const list = byCategory.get(product.category) || [];
      list.push(product);
      byCategory.set(product.category, list);
    }
    // Food first; drinks go to the bottom, other categories keep their order.
    const isDrink = ([name]) => /drink|beverage/i.test(name);
    const entries = [...byCategory.entries()];
    return [...entries.filter((e) => !isDrink(e)), ...entries.filter(isDrink)];
  }, [menu]);

  const qtyByProduct = new Map();
  const qtyByKey = new Map();
  for (const line of cart) {
    qtyByProduct.set(line.productId, (qtyByProduct.get(line.productId) || 0) + line.quantity);
    qtyByKey.set(line.key, line.quantity);
  }

  // While the variant chooser is open, keep the page behind it still.
  useEffect(() => {
    if (!chooser) return undefined;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [chooser]);

  if (menu.products.length === 0) {
    return <p className="online-muted">Nothing is available to order right now.</p>;
  }

  function handleAdd(product) {
    const variants = product.variants || [];
    if (variants.length > 1) {
      setChooser(product);
      return;
    }
    onAdd(product, variants.length === 1 ? variants[0] : null);
  }

  return (
    <div className="pos-layout online-menu-layout">
      <section className="panel pos-catalog-panel" aria-label="Menu">
        {groups.map(([category, products], index) => (
          <div key={category} id={`online-cat-${index}`} className="online-group">
            <h3 className="online-group-title">{category}</h3>
            <div className="pos-product-grid">
              {products.map((product) => {
                const variants = product.variants || [];
                const key = variants.length > 1 ? null : `${product.id}-${variants.length === 1 ? variants[0].id : "base"}`;
                const keyQty = key ? qtyByKey.get(key) || 0 : 0;
                const qtyInCart = qtyByProduct.get(product.id) || 0;
                const priceLabel = onlinePriceLabel(product);
                return (
                  <article key={product.id} className={`pos-product-card ${qtyInCart > 0 ? "is-in-order" : ""}`}>
                    {added && added.productId === product.id ? (
                      <span key={added.n} className="oc-add-fx" aria-hidden="true">
                        <span className="oc-add-ring" />
                        <span className="oc-add-plus">+1</span>
                      </span>
                    ) : null}
                    <button
                      type="button"
                      className="pos-product-tap"
                      onClick={() => handleAdd(product)}
                      aria-label={`Add ${product.name}, ${priceLabel}`}
                    >
                      <span className="pos-product-media">
                        {product.image_url ? (
                          <img loading="lazy" decoding="async" src={product.image_url} alt="" className="product-card-img" />
                        ) : (
                          <span className="product-card-placeholder" aria-hidden="true">
                            <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="1.6">
                              <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
                            </svg>
                          </span>
                        )}
                        {qtyInCart > 0 && <span className="pos-in-cart-badge">{qtyInCart} in order</span>}
                      </span>
                      <span className="pos-product-body">
                        <span className="product-title">{product.name}</span>
                        <span className="product-price">{priceLabel}</span>
                      </span>
                    </button>

                    <div className="pos-product-actions">
                      {key && keyQty > 0 ? (
                        <div className="qty-stepper pos-card-stepper">
                          <button type="button" className="qty-btn" onClick={() => onChange(key, -1)} aria-label={`One less ${product.name}`}>
                            −
                          </button>
                          <span className="qty-value" aria-live="polite">{keyQty}</span>
                          <button
                            type="button"
                            className="qty-btn"
                            onClick={() => onAdd(product, variants.length === 1 ? variants[0] : null)}
                            aria-label={`One more ${product.name}`}
                          >
                            +
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm pos-add-btn"
                          onClick={() => handleAdd(product)}
                          tabIndex={-1}
                          aria-hidden="true"
                        >
                          {key ? "Add" : "Choose"}
                        </button>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        ))}
      </section>

      <aside id="online-cart-panel" className="panel pos-cart-panel" aria-label="Your order">
        <div className="panel-header">
          <div>
            <h2>Your order</h2>
            <p className="muted">
              {itemCount} {itemCount === 1 ? "item" : "items"}
            </p>
          </div>
          {cart.length > 0 && (
            <div className="pos-cart-header-actions">
              <button type="button" className="btn-mini btn-mini-danger" onClick={onClear}>
                Clear
              </button>
            </div>
          )}
        </div>

        {cart.length === 0 ? (
          <div className="cart-empty">
            <p className="muted">Tap a menu item to add it.</p>
          </div>
        ) : (
          <ul className="cart-list">
            {groupCart(cart).map((group) => {
              const hasVariants = group.lines.some((line) => line.variantName);
              return (
                <li key={group.productId} className="cart-item cart-group">
                  {hasVariants ? <strong className="cart-group-name">{group.lines[0].productName}</strong> : null}
                  {group.lines.map((line) => {
                    const title = line.variantName ? `${line.productName} (${line.variantName})` : line.productName;
                    return (
                      <div key={line.key} className="cart-subitem">
                        <div className="cart-item-info">
                          {hasVariants ? (
                            <span className="cart-item-variant">{line.variantName}</span>
                          ) : (
                            <strong>{line.productName}</strong>
                          )}
                          <span>{formatPeso(line.unitPrice)} each</span>
                        </div>
                        <div className="cart-item-controls">
                          <div className="qty-stepper">
                            <button type="button" className="qty-btn" onClick={() => onChange(line.key, -1)} aria-label={`One less ${title}`}>
                              −
                            </button>
                            <span className="qty-value">{line.quantity}</span>
                            <button type="button" className="qty-btn" onClick={() => onChange(line.key, 1)} aria-label={`One more ${title}`}>
                              +
                            </button>
                          </div>
                          <strong className="cart-line-total">{formatPeso(line.unitPrice * line.quantity)}</strong>
                          <button
                            type="button"
                            className="cart-remove-btn"
                            onClick={() => onChange(line.key, -line.quantity)}
                            aria-label={`Remove ${title}`}
                            title="Remove"
                          >
                            ×
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </li>
              );
            })}
          </ul>
        )}

        <div className="cart-summary">
          <div className="cart-summary-row cart-summary-total">
            <strong>Total</strong>
            <strong>{formatPeso(total)}</strong>
          </div>
          <button
            type="button"
            className="btn btn-primary cart-checkout-btn"
            disabled={cart.length === 0}
            onClick={onContinue}
          >
            Review payment
          </button>
        </div>
      </aside>

      {!chooser && (
      <button
        key={`bar-${addCount}`}
        type="button"
        className={`pos-mobile-cart-bar online-view-cart ${added ? "is-added" : ""}`}
        onClick={onViewCart}
        disabled={itemCount === 0}
        aria-label={
          itemCount === 0
            ? "Your order is empty"
            : `View order, ${itemCount} ${itemCount === 1 ? "item" : "items"}, ${formatPeso(total)}`
        }
      >
        <span key={itemCount} className="online-view-count online-view-bump">{itemCount}</span>
        <span className="online-view-label">{itemCount === 0 ? "Your order is empty" : "View order"}</span>
        <strong key={`t-${total}`} className="online-view-total online-view-bump">{formatPeso(total)}</strong>
      </button>
      )}

      {chooser ? (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) setChooser(null);
          }}
        >
          <div className="modal-card modal-card-sm" role="dialog" aria-modal="true" aria-labelledby="online-variant-title">
            <div className="modal-header">
              <div>
                <h2 id="online-variant-title">{chooser.name}</h2>
                <p className="muted">Pick one</p>
              </div>
              <button type="button" className="modal-close" onClick={() => setChooser(null)} aria-label="Close">
                ×
              </button>
            </div>
            <div className="variant-picker-list">
              {chooser.variants.map((variant) => (
                <button
                  key={variant.id}
                  type="button"
                  className="variant-picker-btn"
                  onClick={() => {
                    onAdd(chooser, variant);
                    setChooser(null);
                  }}
                >
                  <strong>{variant.name}</strong>
                  <span className="variant-picker-price">{formatPeso(variant.price)}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function onlinePriceLabel(product) {
  const variants = product.variants || [];
  if (variants.length > 1) {
    const lowest = Math.min(...variants.map((v) => Number(v.price)));
    return `from ${formatPeso(lowest)}`;
  }
  return formatPeso(variants.length === 1 ? variants[0].price : product.price);
}

const FLOW_LABELS = ["Cart", "Checkout", "Upload", "Receipt"];

/** Four-step progress bar used on the cart, checkout and upload screens. */
function FlowSteps({ current }) {
  return (
    <ol className="oc-steps" aria-label="Order progress">
      {FLOW_LABELS.map((label, index) => (
        <li
          key={label}
          className={index < current ? "is-done" : index === current ? "is-current" : ""}
          aria-current={index === current ? "step" : undefined}
        >
          <span className="oc-step-bar" aria-hidden="true" />
          <span className="oc-step-label">{label}</span>
        </li>
      ))}
    </ol>
  );
}

/** Page title, "Step n of 4" and the progress bar. current is 0-based. */
function CheckoutProgress({ current, title }) {
  return (
    <div className="oc-head">
      <div className="oc-title-row">
        <h2>{title}</h2>
        <span className="oc-step-count">Step {current + 1} of 4</span>
      </div>
      <FlowSteps current={current} />
    </div>
  );
}

/** Fixed bar at the bottom of a flow screen, above the page content. */
function StickyBar({ children }) {
  return (
    <div className="oc-sticky">
      <div className="oc-sticky-inner">{children}</div>
    </div>
  );
}

function LinePhoto({ src }) {
  if (src) return <img src={src} alt="" className="oc-thumb" />;
  return <span className="oc-thumb oc-thumb--empty" aria-hidden="true" />;
}

/** Quantity buttons for one cart line on the cart page. */
function QtyControl({ line, onChange }) {
  const label = line.variantName ? `${line.productName} (${line.variantName})` : line.productName;
  return (
    <div className="oc-qty" role="group" aria-label={`Quantity of ${label}`}>
      <button type="button" onClick={() => onChange(line.key, -1)} aria-label={`Remove one ${label}`}>
        −
      </button>
      <span aria-live="polite">{line.quantity}</span>
      <button type="button" onClick={() => onChange(line.key, 1)} aria-label={`Add one ${label}`}>
        +
      </button>
    </div>
  );
}

/** Full-screen cart shown from the "View cart" bar on phones. */
function CartStep({ cart, products, total, itemCount, shopName, address, onChange, onBack, onReview }) {
  // Lines saved before photos or categories were stored have neither, so look them up from the menu.
  const productFor = (line) => products.find((product) => product.id === line.productId);
  return (
    <section className="oc-page" aria-label="Your cart">
      <CheckoutProgress current={0} title="Cart" />

      <div className="oc-pickup">
        Pickup at <strong>{address || shopName || "the stall"}</strong>
      </div>

      <ul className="oc-card oc-lines">
        {groupCart(cart).map((group) => {
          const first = group.lines[0];
          const product = productFor(first);
          const photo = first.imageUrl || product?.image_url || "";
          const category = first.category || product?.category || "";
          const hasVariants = group.lines.some((line) => line.variantName);
          if (!hasVariants) {
            const line = first;
            return (
              <li key={line.key} className="oc-line">
                <LinePhoto src={photo} />
                <div className="oc-line-info">
                  {category && category.trim().toLowerCase() !== "food" ? <span className="oc-cat">{category}</span> : null}
                  <strong className="oc-name">{line.productName}</strong>
                  
                </div>
                <strong className="oc-line-price">{formatPeso(line.unitPrice * line.quantity)}</strong>
                <QtyControl line={line} onChange={onChange} />
              </li>
            );
          }
          return (
            <li key={`group-${group.productId}`} className="oc-group">
              <LinePhoto src={photo} />
              <div className="oc-group-body">
                {category && category.trim().toLowerCase() !== "food" ? <span className="oc-cat">{category}</span> : null}
                <strong className="oc-name">{first.productName}</strong>
                <ul className="oc-sublines">
                  {group.lines.map((line) => (
                    <li key={line.key} className="oc-subline">
                      <div className="oc-line-info">
                        <span className="oc-variant">{line.variantName}</span>
                        <strong className="oc-line-price">{formatPeso(line.unitPrice * line.quantity)}</strong>
                      </div>
                      <QtyControl line={line} onChange={onChange} />
                    </li>
                  ))}
                </ul>
              </div>
            </li>
          );
        })}
      </ul>

      <button type="button" className="oc-link" onClick={onBack}>
        + Add more items
      </button>

      <StickyBar>
        <div className="oc-total-row">
          <span>
            Total <span className="oc-muted">({itemCount} {itemCount === 1 ? "item" : "items"})</span>
          </span>
          <strong className="oc-amount">{formatPeso(total)}</strong>
        </div>
        <button type="button" className="online-btn oc-cta" onClick={onReview} disabled={cart.length === 0}>
          Review payment →
        </button>
      </StickyBar>
    </section>
  );
}

function PayStep({ payment, total, qrSaved, customer, onCustomerChange, onBack, onSaved, onPaid }) {
  const [errors, setErrors] = useState({});

  function update(field, value) {
    onCustomerChange({ ...customer, [field]: value });
    if (errors[field]) setErrors({ ...errors, [field]: "" });
  }

  // The details are checked here, right before the customer is sent to upload the receipt.
  function handlePaid() {
    const next = {};
    if (customer.name.trim().length < 2) next.name = "Please enter your name.";
    if (!EMAIL_RE.test(customer.email.trim())) next.email = "Please enter a valid email address.";
    setErrors(next);
    if (Object.keys(next).length === 0) onPaid();
  }

  // Show only the QR code itself, even if the stored image is a whole screenshot of the GCash page.
  const [qr, setQr] = useState({ url: payment.qr_url, file: null });
  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    setQr({ url: payment.qr_url, file: null });
    if (!payment.qr_url) return undefined;
    (async () => {
      try {
        const response = await fetch(payment.qr_url);
        if (!response.ok) return;
        const blob = await response.blob();
        const cropped = await cropToQr(new File([blob], "qr", { type: blob.type }));
        if (cancelled || !cropped) return;
        objectUrl = URL.createObjectURL(cropped);
        setQr({ url: objectUrl, file: cropped });
      } catch {
        // Keep showing the stored image if it can't be cropped.
      }
    })();
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [payment.qr_url]);

  async function saveQr() {
    if (!payment.qr_url) return;
    try {
      // Save from a local copy: Safari ignores the download attribute for links it can't read directly.
      let blob = qr.file;
      if (!blob) {
        const response = await fetch(payment.qr_url);
        if (!response.ok) throw new Error("QR download failed");
        blob = await response.blob();
      }
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = "shop-payment-qr.jpg";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch {
      // Fallback: open the image so it can be saved by pressing and holding it.
      window.open(payment.qr_url, "_blank", "noopener");
    }
    onSaved();
  }

  return (
    <section className="oc-page online-pay">
      <CheckoutProgress current={1} title="Checkout" />

      <div className="oc-card">
        <h3 className="oc-card-title">Your details</h3>
        <Field label="Name" error={errors.name}>
          <input
            autoComplete="name"
            autoCapitalize="words"
            value={customer.name}
            onChange={(e) => update("name", capitalizeWords(e.target.value))}
            aria-invalid={Boolean(errors.name)}
          />
        </Field>
        <Field label="Email address" error={errors.email}>
          <input
            type="email"
            autoComplete="email"
            inputMode="email"
            value={customer.email}
            onChange={(e) => update("email", e.target.value)}
            aria-invalid={Boolean(errors.email)}
          />
        </Field>
        <p className="oc-note">We'll email your order confirmation, payment updates and pickup notice.</p>
        <p className="oc-note">
          By placing an order, you agree to our{" "}
          <a href="/privacy" target="_blank" rel="noopener">
            Privacy Policy
          </a>
          .
        </p>
      </div>

      <div className="oc-card oc-pay-card">
        <div className="oc-total-row">
          <span className="oc-muted">Total to pay</span>
          <strong className="oc-amount">{formatPeso(total)}</strong>
        </div>
        {payment.qr_url ? (
          <img src={qr.url} alt="Shop payment QR code" className="oc-qr" />
        ) : (
          <p className="online-error">The payment code is not available yet. Please ask the shop for help.</p>
        )}
        {payment.account_name ? (
          <p className="oc-center">
            Account name: <strong>{payment.account_name}</strong>
          </p>
        ) : null}
        <p className="oc-center oc-muted">Open GCash, Maya, or your banking app and pay exactly {formatPeso(total)}.</p>
        {payment.instructions ? <p className="oc-center oc-muted">{payment.instructions}</p> : null}
        <button
          type="button"
          className={`online-btn online-btn--ghost oc-wide ${qrSaved ? "is-saved" : ""}`}
          onClick={saveQr}
          disabled={!payment.qr_url}
          aria-live="polite"
        >
          {qrSaved ? "✓ QR code saved" : "Save QR Code"}
        </button>
        {qrSaved ? (
          <p className="oc-center oc-saved-note" role="status">
            The QR code is saved. Pay in your app, then tap “I've paid”.
          </p>
        ) : null}
      </div>

      <StickyBar>
        <button
          type="button"
          className="online-btn oc-cta"
          onClick={handlePaid}
          disabled={!qrSaved}
          title={qrSaved ? undefined : "Save the QR code first"}
        >
          I've paid →
        </button>
        <div className="oc-foot-row">
          <button type="button" className="oc-back" onClick={onBack}>← Back</button>
          {!qrSaved ? <span className="oc-muted">Save the QR first</span> : null}
        </div>
      </StickyBar>
    </section>
  );
}

// Most screenshots one order can carry (the first payment plus top-ups for a short payment).
const MAX_RECEIPTS = 3;

function ReceiptStep({ cart, total, customer, attemptKey, onBack, onSubmitted }) {
  const [shots, setShots] = useState([]); // { id, file, url }
  const [viewingId, setViewingId] = useState(null);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);
  const inputRef = useRef(null);
  const shotsRef = useRef([]);
  shotsRef.current = shots;

  // Free the preview images when the customer leaves this step.
  useEffect(() => () => shotsRef.current.forEach((shot) => URL.revokeObjectURL(shot.url)), []);

  const viewing = shots.find((shot) => shot.id === viewingId) || null;

  async function chooseFile(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    if (shots.length >= MAX_RECEIPTS) {
      setError(`You can send up to ${MAX_RECEIPTS} screenshots for one order.`);
      return;
    }
    const { file, error: problem } = await prepareReceipt(picked);
    if (problem) {
      setError(problem);
      return;
    }
    setError("");
    setShots((list) =>
      list.length >= MAX_RECEIPTS ? list : [...list, { id: newId(), file, url: URL.createObjectURL(file) }],
    );
  }

  function removeShot(id) {
    const gone = shots.find((shot) => shot.id === id);
    if (gone) URL.revokeObjectURL(gone.url);
    setShots((list) => list.filter((shot) => shot.id !== id));
    setViewingId(null);
    setError("");
  }

  async function submit() {
    // Guard against double taps: a second click while one request is running does nothing.
    if (inFlight.current || shots.length === 0) return;
    inFlight.current = true;
    setSubmitting(true);
    setError("");
    try {
      const form = new FormData();
      form.append("name", customer.name.trim());
      form.append("email", customer.email.trim());
      form.append(
        "items",
        JSON.stringify(cart.map((line) => ({
          product_id: line.productId,
          variant_id: line.variantId,
          quantity: line.quantity,
        }))),
      );
      shots.forEach((shot) => form.append("receipt", shot.file, shot.file.name));
      const order = await submitOnlineOrder({ idempotencyKey: attemptKey, form });
      onSubmitted(order);
    } catch (err) {
      setError(err.message);
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  }

  return (
    <section className="oc-page online-receipt">
      <CheckoutProgress current={2} title="Upload receipt" />
      <p className="oc-lead">
        Upload a screenshot of your successful <strong className="oc-nowrap">{formatPeso(total)}</strong> payment.
        <span className="oc-lead-sub">We'll handle the verification.</span>
      </p>

      {shots.length > 0 ? (
        <div className="oc-shots">
          {shots.map((shot, index) => (
            <div className="oc-card oc-uploaded" key={shot.id}>
              <button
                type="button"
                className="oc-shot-button"
                onClick={() => setViewingId(shot.id)}
                aria-label={`View payment screenshot ${index + 1}`}
              >
                <img src={shot.url} alt={`Your payment screenshot ${index + 1}`} />
              </button>
              <button type="button" className="oc-back" onClick={() => removeShot(shot.id)} disabled={submitting}>
                Remove
              </button>
            </div>
          ))}
          {shots.length < MAX_RECEIPTS ? (
            <>
              <button type="button" className="oc-add-shot" onClick={() => inputRef.current?.click()} disabled={submitting}>
                + Add another screenshot
              </button>
              <p className="oc-muted oc-add-hint">Only add another if your first payment was short and you paid the rest.</p>
            </>
          ) : null}
        </div>
      ) : (
        <button type="button" className="oc-dropzone" onClick={() => inputRef.current?.click()}>
          <span className="oc-plus" aria-hidden="true">+</span>
          <strong>Choose payment screenshot</strong>
          <span className="oc-muted">Make sure the amount and reference number are visible.</span>
        </button>
      )}
      {viewing ? <ScreenshotViewer src={viewing.url} alt="Your payment screenshot" onClose={() => setViewingId(null)} /> : null}
      <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" onChange={chooseFile} hidden />

      {error ? <p className="online-error" role="alert">{error}</p> : null}

      {shots.length > 0 ? (
        <label className="oc-confirm">
          <input type="checkbox" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />
          <span>I confirm these screenshots are my true, successful payment.</span>
        </label>
      ) : null}

      <StickyBar>
        <button type="button" className="online-btn oc-cta" onClick={submit} disabled={shots.length === 0 || !confirmed || submitting}>
          {submitting ? (
            <>
              <span className="spinner" aria-hidden="true" /> Sending...
            </>
          ) : (
            "Submit order"
          )}
        </button>
        <div className="oc-foot-row">
          <button type="button" className="oc-back" onClick={onBack} disabled={submitting}>← Back to payment</button>
        </div>
      </StickyBar>
    </section>
  );
}

const TRACK_REFRESH_MS = 3000;
const DONE_STATES = ["completed", "cancelled"];

function TrackPage({ token, navigate }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const active = Boolean(data) && !DONE_STATES.includes(data.state);

  const load = useCallback(async () => {
    try {
      setData(await fetchOnlineTrack(token));
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  // Keep the status fresh while the order is still moving.
  useEffect(() => {
    if (!active) return undefined;
    return pollWhileVisible(load, TRACK_REFRESH_MS);
  }, [active, load]);

  return (
    <main className="online-shell">
      <header className="online-header">
        <button type="button" className="online-brand" onClick={() => navigate("/order")}>
          <img src={logoImg} alt="" className="online-brand-logo" />
          <span>{data?.shop?.name || "Hotdog ni Besh"}</span>
        </button>
      </header>
      <div className="online-body">
        {loading && !data ? (
          <section className="online-card online-loading">
            <span className="spinner spinner-lg" aria-hidden="true" />
            <p>Loading your order...</p>
          </section>
        ) : null}

        {error && !data ? (
          <section className="online-card">
            <p className="online-error" role="alert">{error}</p>
            <button type="button" className="online-btn" onClick={load}>Try again</button>
          </section>
        ) : null}

        {data ? <OrderStatus data={data} token={token} onRefresh={load} /> : null}
        <StickyBar>
          <button type="button" className="online-btn online-btn--ghost oc-wide" onClick={() => navigate("/order")}>
            ← Back to menu
          </button>
        </StickyBar>
      </div>
    </main>
  );
}

function OrderStatus({ data, token, onRefresh }) {
  const [showReceipt, setShowReceipt] = useState(false);
  const headline = {
    in_progress: data.progress_step <= 1
      ? "Your order has been received!"
      : "Your order is moving along",
    rejected: "We couldn't verify your payment",
    cancelled: "This order was cancelled",
    completed: "Thank you for your order!",
  }[data.state];

  return (
    <>
      <section className="oc-card oc-status">
        <div className="oc-eyebrow">
          <span>Order {data.order_number}</span>
          {data.state === "in_progress" || data.state === "completed" ? (
            <span className="oc-step-count">
              Step {Math.min(data.progress_step + 1, PROGRESS_LABELS.length)} of {PROGRESS_LABELS.length}
            </span>
          ) : null}
        </div>
        <h2>{headline}</h2>
        {data.state === "in_progress" && data.progress_step <= 1 ? (
          <p>
            We're checking your payment. We'll send you an email once your order is confirmed and ready for pickup.
          </p>
        ) : null}
        {data.state === "in_progress" && data.progress_step === 2 ? (
          <p>Your payment is confirmed and your order is being prepared.</p>
        ) : null}
        {data.state === "in_progress" && data.progress_step === 3 ? (
          <p>Your order is ready. Please collect it at the shop.</p>
        ) : null}
        {data.state === "completed" ? <p>We hope you enjoyed your food. See you again soon!</p> : null}
        {data.state === "cancelled" ? (
          <p>Please contact the shop if you have questions about this order.</p>
        ) : null}

        {data.state !== "rejected" && data.state !== "cancelled" ? (
          <ProgressList current={data.progress_step} />
        ) : null}

        {data.state === "rejected" ? (
          <ResubmitReceipt
            token={token}
            reason={data.rejection_reason}
            canResubmit={data.can_resubmit}
            onSent={onRefresh}
          />
        ) : null}
      </section>

      <button
        type="button"
        className="online-btn online-btn--ghost oc-wide"
        onClick={() => setShowReceipt((open) => !open)}
        aria-expanded={showReceipt}
      >
        {showReceipt ? "Hide receipt" : "View receipt"}
      </button>

      {showReceipt ? (
        <section className="oc-card oc-receipt" aria-label="Receipt">
          <h3 className="oc-receipt-title">Receipt</h3>
          <p className="oc-receipt-note">Show this receipt to the cashier.</p>
          <dl className="oc-receipt-meta">
            <div>
              <dt>Name</dt>
              <dd>{data.customer_name}</dd>
            </div>
            <div>
              <dt>Payment method</dt>
              <dd>QR Payment</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>
                <span className={`oc-paid-chip ${data.payment_status === "verified" ? "is-paid" : ""}`}>
                  {data.payment_status === "verified"
                    ? "Paid"
                    : data.payment_status === "rejected"
                      ? "Payment not accepted"
                      : "Waiting for payment check"}
                </span>
              </dd>
            </div>
          </dl>
          <ul className="online-summary">
            {data.items.map((item, index) => (
              <li key={index}>
                <span>
                  {item.quantity} × {item.product_name}
                  {item.variant_name ? ` (${item.variant_name})` : ""}
                </span>
                <span>{formatPeso(item.line_total)}</span>
              </li>
            ))}
          </ul>
          <div className="oc-total-row oc-total-line">
            <span>Total</span>
            <strong className="oc-amount">{formatPeso(data.total_amount)}</strong>
          </div>
          <p className="oc-muted oc-receipt-date">
            {new Date(data.created_at).toLocaleString("en-PH", { timeZone: "Asia/Manila", dateStyle: "medium", timeStyle: "short" })}
          </p>
        </section>
      ) : null}

      <p className="oc-muted oc-footnote">This page updates by itself while your order is in progress.</p>
    </>
  );
}

function ResubmitReceipt({ token, reason, canResubmit, onSent }) {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [viewing, setViewing] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  async function chooseFile(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    const { file: prepared, error: problem } = await prepareReceipt(picked);
    if (problem) {
      setError(problem);
      return;
    }
    setError("");
    setFile(prepared);
  }

  async function send() {
    if (!file || sending) return;
    setSending(true);
    setError("");
    try {
      await resubmitOnlineReceipt(token, file);
      setFile(null);
      onSent();
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="online-resubmit">
      <p className="online-error">Reason: {reason || "The payment could not be verified."}</p>
      {canResubmit ? (
        <>
          <p className="online-muted">Please send a clear screenshot of your successful GCash payment.</p>
          {file ? (
            <button type="button" className="online-file-name" onClick={() => setViewing(true)}>
              {file.name}
            </button>
          ) : null}
          {viewing && previewUrl ? (
            <ScreenshotViewer src={previewUrl} alt="Your new payment screenshot" onClose={() => setViewing(false)} />
          ) : null}
          <div className="online-actions">
            <button type="button" className="online-btn online-btn--ghost" onClick={() => inputRef.current?.click()} disabled={sending}>
              {file ? "Choose another" : "Choose screenshot"}
            </button>
            <button type="button" className="online-btn" onClick={send} disabled={!file || sending}>
              {sending ? "Sending..." : "Send new receipt"}
            </button>
          </div>
          <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" onChange={chooseFile} hidden />
        </>
      ) : (
        <p className="online-muted">You've used all your receipt attempts. Please contact the shop for help.</p>
      )}
      {error ? <p className="online-error" role="alert">{error}</p> : null}
    </div>
  );
}

function ProgressList({ current }) {
  return (
    <ol className="oc-timeline" aria-label="Order progress">
      {PROGRESS_LABELS.map((label, index) => {
        const state = index < current ? "is-done" : index === current ? "is-current" : "";
        return (
          <li key={label} className={state}>
            <span className="oc-dot" aria-hidden="true">{index < current ? "✓" : ""}</span>
            <div className="oc-stage">
              <strong>{label}</strong>
              {index === 1 && index === current ? <span className="oc-muted">Usually under 5 minutes</span> : null}
              {index === PROGRESS_LABELS.length - 1 && index === current ? <span className="oc-muted">Please collect your order at the shop.</span> : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** Full-size view of the uploaded screenshot. */
function ScreenshotViewer({ src, alt, onClose }) {
  return (
    <div className="online-viewer" role="dialog" aria-modal="true" aria-label={alt} onClick={onClose}>
      <button type="button" className="online-btn online-btn--ghost online-viewer-close" onClick={onClose}>
        Close
      </button>
      <img src={src} alt={alt} className="online-viewer-img" />
    </div>
  );
}

function Field({ label, error, children }) {
  return (
    <label className="online-field">
      <span>{label}</span>
      {children}
      {error ? <span className="online-error" role="alert">{error}</span> : null}
    </label>
  );
}
