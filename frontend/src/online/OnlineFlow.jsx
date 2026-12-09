import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fetchOnlineMenu, fetchOnlineTrack, resubmitOnlineReceipt, submitOnlineOrder } from "../api/online.js";
import logoImg from "../assets/logo.jpg";
import { formatPeso } from "../utils/money.js";
import "./online.css";

const CART_KEY = "online_checkout_v1";
const EMPTY_CUSTOMER = { name: "", email: "" };
const RECEIPT_TYPES = ["image/jpeg", "image/png", "image/webp"];
const RECEIPT_MAX_BYTES = 5 * 1024 * 1024;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const PROGRESS_LABELS = ["Order submitted", "Checking payment", "Preparing your order", "Ready for pickup", "Completed"];

/** Capital letter at the start of each word, as the customer types. */
function capitalizeWords(value) {
  return value.replace(/(^|\s)(\S)/g, (_, space, letter) => space + letter.toUpperCase());
}

function newId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, "");
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 12)}`;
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

/** Public entry point for /order and /track/<token>. Staff login is not involved. */
export default function OnlineFlow({ path, navigate }) {
  const trackMatch = path.match(/^\/track\/([^/]+)$/);
  if (trackMatch) {
    return <TrackPage token={decodeURIComponent(trackMatch[1])} navigate={navigate} />;
  }
  return <OrderFlow navigate={navigate} />;
}

function OrderFlow({ navigate }) {
  const saved = useMemo(() => loadSaved(), []);
  const [menu, setMenu] = useState(null);
  const [menuError, setMenuError] = useState("");
  const [step, setStep] = useState(saved?.step || "menu");
  const [cart, setCart] = useState(Array.isArray(saved?.cart) ? saved.cart : []);
  const [customer, setCustomer] = useState({ ...EMPTY_CUSTOMER, ...(saved?.customer || {}) });
  // The key is kept with the saved state, so a retry after a dropped connection
  // cannot create a second order.
  const [attemptKey, setAttemptKey] = useState(saved?.attemptKey || null);
  // I've paid only unlocks after the QR was saved. Kept with the saved state so it survives the trip to the payment app.
  const [qrSaved, setQrSaved] = useState(Boolean(saved?.qrSaved));

  useEffect(() => {
    saveState({ step, cart, customer, attemptKey, qrSaved });
  }, [step, cart, customer, attemptKey, qrSaved]);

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

  function addToCart(product, variant) {
    const key = `${product.id}-${variant ? variant.id : "base"}`;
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
            setAttemptKey((current) => current || newId());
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
        attemptKey={attemptKey}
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
    </main>
  );
}

function MenuStep({ menu, cart, total, itemCount, onAdd, onChange, onClear, onViewCart, onContinue }) {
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

  function jumpTo(index) {
    document.getElementById(`online-cat-${index}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <div className="pos-layout online-menu-layout">
      <section className="panel pos-catalog-panel" aria-label="Menu">
        <div className="panel-header pos-catalog-header">
          <h2>Menu</h2>
        </div>

        {groups.length > 1 ? (
          <nav className="online-tabs" aria-label="Menu categories">
            {groups.map(([category], index) => (
              <button key={category} type="button" className="online-tab" onClick={() => jumpTo(index)}>
                {category}
              </button>
            ))}
          </nav>
        ) : null}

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
            {cart.map((line) => {
              const title = line.variantName ? `${line.productName} (${line.variantName})` : line.productName;
              return (
                <li key={line.key} className="cart-item">
                  <div className="cart-item-info">
                    <strong>{title}</strong>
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

      {cart.length > 0 && (
        <button
          type="button"
          className="pos-mobile-cart-bar online-view-cart"
          onClick={onViewCart}
          aria-label={`View cart, ${itemCount} ${itemCount === 1 ? "item" : "items"}, ${formatPeso(total)}`}
        >
          <span className="online-view-count">{itemCount}</span>
          <span className="online-view-label">View cart</span>
          <strong className="online-view-total">{formatPeso(total)}</strong>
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
        {cart.map((line) => {
          const product = productFor(line);
          const photo = line.imageUrl || product?.image_url || "";
          const category = line.category || product?.category || "";
          return (
            <li key={line.key} className="oc-line">
              <LinePhoto src={photo} />
              <div className="oc-line-info">
                {category ? <span className="oc-cat">{category}</span> : null}
                <strong className="oc-name">
                  {line.productName}
                  {line.variantName ? <span className="oc-variant"> ({line.variantName})</span> : null}
                </strong>
                <span className="oc-muted">{formatPeso(line.unitPrice)} each</span>
              </div>
              <strong className="oc-line-price">{formatPeso(line.unitPrice * line.quantity)}</strong>
              <div className="oc-qty" role="group" aria-label={`Quantity of ${line.productName}`}>
                <button type="button" onClick={() => onChange(line.key, -1)} aria-label={`Remove one ${line.productName}`}>
                  −
                </button>
                <span aria-live="polite">{line.quantity}</span>
                <button type="button" onClick={() => onChange(line.key, 1)} aria-label={`Add one ${line.productName}`}>
                  +
                </button>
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

  function saveQr() {
    if (!payment.qr_url) return;
    const link = document.createElement("a");
    link.href = payment.qr_url;
    link.download = "shop-payment-qr.jpg";
    document.body.appendChild(link);
    link.click();
    link.remove();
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
      </div>

      <div className="oc-card oc-pay-card">
        <div className="oc-total-row">
          <span className="oc-muted">Total to pay</span>
          <strong className="oc-amount">{formatPeso(total)}</strong>
        </div>
        {payment.qr_url ? (
          <img src={payment.qr_url} alt="Shop payment QR code" className="oc-qr" />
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
        <button type="button" className="online-btn online-btn--ghost oc-wide" onClick={saveQr} disabled={!payment.qr_url}>
          Save QR Code
        </button>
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

function ReceiptStep({ cart, total, customer, attemptKey, onBack, onSubmitted }) {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [viewing, setViewing] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);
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

  function chooseFile(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    if (!RECEIPT_TYPES.includes(picked.type)) {
      setError("Please upload a screenshot in JPG, PNG or WebP format.");
      return;
    }
    if (picked.size > RECEIPT_MAX_BYTES) {
      setError("That screenshot is larger than 5 MB. Please choose a smaller one.");
      return;
    }
    setError("");
    setFile(picked);
  }

  async function submit() {
    // Guard against double taps: a second click while one request is running does nothing.
    if (inFlight.current || !file) return;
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
      form.append("receipt", file, file.name);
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
        Upload a screenshot of your successful payment of <strong>{formatPeso(total)}</strong>. We'll handle the verification.
      </p>

      {previewUrl ? (
        <div className="oc-card oc-uploaded">
          <button type="button" className="online-file-name" onClick={() => setViewing(true)}>
            {file?.name}
          </button>
          {viewing ? <ScreenshotViewer src={previewUrl} alt="Your payment screenshot" onClose={() => setViewing(false)} /> : null}
          <button type="button" className="oc-back" onClick={() => inputRef.current?.click()}>
            Replace screenshot
          </button>
        </div>
      ) : (
        <button type="button" className="oc-dropzone" onClick={() => inputRef.current?.click()}>
          <span className="oc-plus" aria-hidden="true">+</span>
          <strong>Choose payment screenshot</strong>
          <span className="oc-muted">Make sure the amount and reference number are visible.</span>
        </button>
      )}
      <input ref={inputRef} type="file" accept="image/jpeg,image/png,image/webp" onChange={chooseFile} hidden />

      {error ? <p className="online-error" role="alert">{error}</p> : null}

      <StickyBar>
        <button type="button" className="online-btn oc-cta" onClick={submit} disabled={!file || submitting}>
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

const TRACK_REFRESH_MS = 15000;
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
    const timer = setInterval(load, TRACK_REFRESH_MS);
    return () => clearInterval(timer);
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

        {data ? <OrderStatus data={data} onRefresh={load} /> : null}
        <StickyBar>
          <button type="button" className="online-btn online-btn--ghost oc-wide" onClick={() => navigate("/order")}>
            ← Back to menu
          </button>
        </StickyBar>
      </div>
    </main>
  );
}

function OrderStatus({ data, onRefresh }) {
  const headline = {
    in_progress: data.progress_step <= 1
      ? "Your order has been received!"
      : data.progress_step === 4 ? "Completed" : "Your order is moving along",
    rejected: "We couldn't verify your payment",
    cancelled: "This order was cancelled",
    completed: "Thank you for your order!",
  }[data.state];

  return (
    <>
      <section className="oc-card oc-status">
        <div className="oc-eyebrow">
          <span>Order {data.order_number}</span>
          <span className="oc-step-count">Step 4 of 4</span>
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
            token={data.tracking_token}
            reason={data.rejection_reason}
            canResubmit={data.can_resubmit}
            onSent={onRefresh}
          />
        ) : null}
      </section>

      <section className="oc-card">
        <h3 className="oc-card-title">Order summary</h3>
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
          <span>Total <span className="oc-muted">· pickup at the stall</span></span>
          <strong className="oc-amount">{formatPeso(data.total_amount)}</strong>
        </div>
      </section>

      {data.progress_step >= 3 && data.state === "in_progress" ? (
        <section className="oc-card">
          <h3 className="oc-card-title">Pickup</h3>
          <p><strong>{data.shop.name}</strong></p>
          {data.shop.address ? <p>{data.shop.address}</p> : null}
          {data.shop.hours ? <p className="online-muted">Hours: {data.shop.hours}</p> : null}
          {data.shop.pickup_instructions ? <p>{data.shop.pickup_instructions}</p> : null}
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

  function chooseFile(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    if (!RECEIPT_TYPES.includes(picked.type)) {
      setError("Please upload a screenshot in JPG, PNG or WebP format.");
      return;
    }
    if (picked.size > RECEIPT_MAX_BYTES) {
      setError("That screenshot is larger than 5 MB. Please choose a smaller one.");
      return;
    }
    setError("");
    setFile(picked);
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
