import { SkeletonProductGrid } from "./Skeleton.jsx";
import { useCallback, useEffect, useRef, useState } from "react";
import { fetchOrderQueue, fetchProducts } from "../api/auth.js";
import PaymentModal from "./PaymentModal.jsx";
import ReceiptPage from "./ReceiptPage.jsx";
import { formatPeso } from "../utils/money.js";
import useFocusTrap from "../utils/useFocusTrap.js";

const POS_CART_STORAGE_KEY = "hotdog_pos_cart";
const UNDO_MS = 6000;

function loadSavedCart() {
  try {
    const raw = sessionStorage.getItem(POS_CART_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function lineTitle(product, variant) {
  return variant ? `${product.name} (${variant.name})` : product.name;
}

/** The single cart key a product adds to, or null when the cashier must pick a variant. */
function directKey(product) {
  const variants = product.variants || [];
  if (variants.length > 1) return null;
  return variants.length === 1 ? `${product.id}-${variants[0].id}` : `${product.id}-base`;
}

function cardPriceLabel(product) {
  const variants = product.variants || [];
  if (variants.length > 1) {
    const lowest = Math.min(...variants.map((v) => Number(v.price)));
    return `from ${formatPeso(lowest)}`;
  }
  return formatPeso(variants.length === 1 ? variants[0].price : product.price);
}

/** Re-prices the cart against the latest menu and flags items that are no longer sold. */
function reconcileCart(cart, products) {
  const byId = new Map(products.map((p) => [p.id, p]));
  const notes = [];
  const next = cart.map((item) => {
    const fresh = byId.get(item.product.id);
    const title = lineTitle(item.product, item.variant);
    if (!fresh) {
      if (!item.unavailable) notes.push(`${title} is no longer available.`);
      return { ...item, unavailable: true };
    }
    let freshVariant = null;
    if (item.variant) {
      freshVariant = (fresh.variants || []).find((v) => v.id === item.variant.id) || null;
      if (!freshVariant) {
        if (!item.unavailable) notes.push(`${title} is no longer available.`);
        return { ...item, product: fresh, unavailable: true };
      }
    }
    const price = Number(freshVariant ? freshVariant.price : fresh.price);
    if (price !== Number(item.unitPrice)) {
      notes.push(`${title} is now ${formatPeso(price)} (was ${formatPeso(item.unitPrice)}).`);
    }
    return { ...item, product: fresh, variant: freshVariant, unitPrice: price, unavailable: false };
  });
  return { next, notes };
}

export default function POSPage({ onCheckQueue }) {
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [category, setCategory] = useState("all");

  const [cart, setCart] = useState(() => loadSavedCart());
  const cartRef = useRef(cart);
  const [priceNotes, setPriceNotes] = useState([]);
  const [undo, setUndo] = useState(null);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [variantPickerProduct, setVariantPickerProduct] = useState(null);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [completedReceipt, setCompletedReceipt] = useState(null);
  const [cartInView, setCartInView] = useState(false);
  const [, setPendingQueueCount] = useState(0);
  const variantCardRef = useRef(null);

  useFocusTrap(variantCardRef, Boolean(variantPickerProduct));

  useEffect(() => {
    cartRef.current = cart;
  }, [cart]);

  const refreshPendingQueue = useCallback(async () => {
    try {
      const data = await fetchOrderQueue({ status: "active" });
      const counts = data?.counts || {};
      setPendingQueueCount((counts.preparing || 0) + (counts.ready || 0));
    } catch {
      // Ignore transient errors
    }
  }, []);

  useEffect(() => {
    refreshPendingQueue();
    // No interval here: the sidebar polls the queue and broadcasts "order-queue-counts".
    function handleCounts(event) {
      const counts = event.detail || {};
      setPendingQueueCount((counts.preparing || 0) + (counts.ready || 0));
    }
    window.addEventListener("order-queue-counts", handleCounts);
    window.addEventListener("order-queue-updated", refreshPendingQueue);
    return () => {
      window.removeEventListener("order-queue-counts", handleCounts);
      window.removeEventListener("order-queue-updated", refreshPendingQueue);
    };
  }, [refreshPendingQueue]);

  useEffect(() => {
    try {
      if (cart.length > 0) {
        sessionStorage.setItem(POS_CART_STORAGE_KEY, JSON.stringify(cart));
      } else {
        sessionStorage.removeItem(POS_CART_STORAGE_KEY);
      }
    } catch {
      // Ignore storage quota errors
    }
    if (cart.length === 0) setSheetOpen(false);
  }, [cart]);

  useEffect(() => {
    const target = document.getElementById("pos-cart-checkout-btn");
    if (!target || typeof IntersectionObserver === "undefined") return undefined;

    const observer = new IntersectionObserver(
      ([entry]) => {
        setCartInView(entry.isIntersecting);
      },
      { threshold: 0.25 }
    );
    observer.observe(target);
    return () => observer.disconnect();
  }, [cart.length, completedReceipt, sheetOpen]);

  useEffect(() => {
    if (!undo) return undefined;
    const timer = setTimeout(() => setUndo(null), UNDO_MS);
    return () => clearTimeout(timer);
  }, [undo]);

  useEffect(() => {
    if (!sheetOpen && !variantPickerProduct) return undefined;
    function handleKeyDown(event) {
      if (event.key !== "Escape" || paymentOpen) return;
      if (variantPickerProduct) setVariantPickerProduct(null);
      else setSheetOpen(false);
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [sheetOpen, variantPickerProduct, paymentOpen]);

  const loadAvailableProducts = useCallback(async () => {
    setLoading(true);
    setLoadFailed(false);
    try {
      const data = await fetchProducts({ show: "available" });
      const list = data.products || [];
      setProducts(list);
      if (cartRef.current.length > 0) {
        const { next, notes } = reconcileCart(cartRef.current, list);
        setCart(next);
        if (notes.length > 0) setPriceNotes(notes);
      }
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAvailableProducts();
  }, [loadAvailableProducts]);

  function commitToCart(product, variant = null) {
    const key = variant ? `${product.id}-${variant.id}` : `${product.id}-base`;
    const unitPrice = Number(variant ? variant.price : product.price);
    setCart((prev) => {
      const existing = prev.find((item) => item.key === key);
      if (existing) {
        return prev.map((item) =>
          item.key === key ? { ...item, quantity: item.quantity + 1 } : item
        );
      }
      return [...prev, { key, product, variant, unitPrice, quantity: 1 }];
    });
  }

  function addToCart(product) {
    const variants = product.variants || [];
    if (variants.length > 1) {
      setVariantPickerProduct(product);
      return;
    }
    commitToCart(product, variants.length === 1 ? variants[0] : null);
  }

  function changeCart(nextCart, message) {
    setUndo({ id: Date.now(), message, snapshot: cart });
    setCart(nextCart);
  }

  function updateQuantity(itemKey, delta) {
    const item = cart.find((entry) => entry.key === itemKey);
    if (!item) return;
    if (item.quantity + delta <= 0) {
      removeFromCart(itemKey);
      return;
    }
    setCart((prev) =>
      prev.map((entry) =>
        entry.key === itemKey ? { ...entry, quantity: entry.quantity + delta } : entry
      )
    );
  }

  function removeFromCart(itemKey) {
    const item = cart.find((entry) => entry.key === itemKey);
    if (!item) return;
    changeCart(
      cart.filter((entry) => entry.key !== itemKey),
      `Removed ${lineTitle(item.product, item.variant)}`
    );
  }

  function clearCart() {
    changeCart([], "Order cleared");
  }

  function undoLastChange() {
    if (!undo) return;
    setCart(undo.snapshot);
    setUndo(null);
  }

  function openPayment() {
    setSheetOpen(false);
    setPaymentOpen(true);
  }

  const cartQuantityMap = new Map();
  const cartKeyQuantity = new Map();
  for (const item of cart) {
    cartQuantityMap.set(item.product.id, (cartQuantityMap.get(item.product.id) || 0) + item.quantity);
    cartKeyQuantity.set(item.key, item.quantity);
  }
  const totalItems = cart.reduce((sum, item) => sum + item.quantity, 0);
  const total = cart.reduce((sum, item) => sum + item.unitPrice * item.quantity, 0);
  const hasUnavailable = cart.some((item) => item.unavailable);
  const canPay = cart.length > 0 && !hasUnavailable;

  const categories = Array.from(
    new Set(products.map((p) => (p.category || "").trim()).filter(Boolean))
  ).sort((a, b) => a.localeCompare(b));
  const showCategories = categories.length > 1;
  const visibleProducts =
    showCategories && category !== "all"
      ? products.filter((p) => (p.category || "").trim() === category)
      : products;

  function handlePaymentConfirmed(receipt) {
    setPaymentOpen(false);
    setCart([]);
    setUndo(null);
    setPriceNotes([]);
    setCompletedReceipt(receipt);
    loadAvailableProducts();
    window.dispatchEvent(new CustomEvent("order-queue-updated"));
  }

  if (completedReceipt) {
    return (
      <ReceiptPage
        receipt={completedReceipt}
        actionLabel="Start New Order"
        onNewOrder={() => setCompletedReceipt(null)}
        onCheckQueue={onCheckQueue}
      />
    );
  }

  return (
    <div className="pos-layout">
      <section className="panel pos-catalog-panel" aria-label="Menu">
        <div className="panel-header pos-catalog-header">
          <h2>Menu</h2>
        </div>

        {showCategories && !loadFailed && (
          <div className="pos-category-row" role="group" aria-label="Filter menu by category">
            {["all", ...categories].map((name) => (
              <button
                key={name}
                type="button"
                className={`category-pill ${category === name ? "is-active" : ""}`}
                aria-pressed={category === name}
                onClick={() => setCategory(name)}
              >
                {name === "all" ? "All" : name}
              </button>
            ))}
          </div>
        )}

        {loadFailed ? (
          <div className="alert alert-error pos-load-error" role="alert">
            <span>Couldn't load the menu. Check the connection, then try again.</span>
            <button type="button" className="btn btn-secondary btn-sm" onClick={loadAvailableProducts}>
              Try again
            </button>
          </div>
        ) : loading && products.length === 0 ? (
          <SkeletonProductGrid count={6} />
        ) : products.length === 0 ? (
          <div className="empty-catalog">
            <p className="muted">
              No menu items are available right now. Ask the manager to mark items as available.
            </p>
          </div>
        ) : (
          <div className="pos-product-grid">
            {visibleProducts.map((product) => {
              const qtyInCart = cartQuantityMap.get(product.id) || 0;
              const key = directKey(product);
              const keyQty = key ? cartKeyQuantity.get(key) || 0 : 0;
              const priceLabel = cardPriceLabel(product);
              return (
                <article
                  key={product.id}
                  className={`pos-product-card ${qtyInCart > 0 ? "is-in-order" : ""}`}
                >
                  <button
                    type="button"
                    className="pos-product-tap"
                    onClick={() => addToCart(product)}
                    aria-label={`Add ${product.name}, ${priceLabel}`}
                  >
                    <span className="pos-product-media">
                      {product.image_url ? (
                        <img
                          loading="lazy"
                          decoding="async"
                          src={product.image_url}
                          alt=""
                          className="product-card-img"
                        />
                      ) : (
                        <span className="product-card-placeholder" aria-hidden="true">
                          <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="1.6">
                            <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
                          </svg>
                        </span>
                      )}
                      {qtyInCart > 0 && (
                        <span className="pos-in-cart-badge">{qtyInCart} in order</span>
                      )}
                    </span>
                    <span className="pos-product-body">
                      <span className="product-title">{product.name}</span>
                      <span className="product-price">{priceLabel}</span>
                    </span>
                  </button>

                  <div className="pos-product-actions">
                    {key && keyQty > 0 ? (
                      <div className="qty-stepper pos-card-stepper">
                        <button
                          type="button"
                          className="qty-btn"
                          onClick={() => updateQuantity(key, -1)}
                          aria-label={`One less ${product.name}`}
                        >
                          −
                        </button>
                        <span className="qty-value" aria-live="polite">
                          {keyQty}
                        </span>
                        <button
                          type="button"
                          className="qty-btn"
                          onClick={() => addToCart(product)}
                          aria-label={`One more ${product.name}`}
                        >
                          +
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm pos-add-btn"
                        onClick={() => addToCart(product)}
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
        )}
      </section>

      {sheetOpen && (
        <div className="pos-sheet-backdrop" aria-hidden="true" onClick={() => setSheetOpen(false)} />
      )}

      <aside
        id="pos-cart-panel"
        className={`panel pos-cart-panel ${sheetOpen ? "is-open" : ""}`}
        aria-label="Current order"
      >
        <div className="panel-header">
          <div>
            <h2>Current order</h2>
            <p className="muted">
              {totalItems} {totalItems === 1 ? "item" : "items"}
            </p>
          </div>
          <div className="pos-cart-header-actions">
            {cart.length > 0 && (
              <button type="button" className="btn-mini btn-mini-danger" onClick={clearCart}>
                Clear
              </button>
            )}
            <button
              type="button"
              className="modal-close pos-sheet-close"
              onClick={() => setSheetOpen(false)}
              aria-label="Close order"
            >
              ×
            </button>
          </div>
        </div>

        {priceNotes.length > 0 && (
          <div className="pos-notice" role="status">
            <div>
              <strong>Menu changed since these items were added</strong>
              <ul>
                {priceNotes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            </div>
            <button type="button" className="btn-mini" onClick={() => setPriceNotes([])}>
              OK
            </button>
          </div>
        )}

        {cart.length === 0 ? (
          <div className="cart-empty">
            <p className="muted">Tap a menu item to add it.</p>
          </div>
        ) : (
          <ul className="cart-list">
            {cart.map(({ key, product, variant, unitPrice, quantity, unavailable }) => {
              const displayTitle = lineTitle(product, variant);
              return (
                <li key={key} className={`cart-item ${unavailable ? "is-unavailable" : ""}`}>
                  <div className="cart-item-info">
                    <strong>{displayTitle}</strong>
                    {unavailable ? (
                      <span className="cart-item-flag">No longer available. Remove it to continue.</span>
                    ) : (
                      <span>{formatPeso(unitPrice)} each</span>
                    )}
                  </div>

                  <div className="cart-item-controls">
                    <div className="qty-stepper">
                      <button
                        type="button"
                        className="qty-btn"
                        onClick={() => updateQuantity(key, -1)}
                        aria-label={`One less ${displayTitle}`}
                      >
                        −
                      </button>
                      <span className="qty-value">{quantity}</span>
                      <button
                        type="button"
                        className="qty-btn"
                        onClick={() => updateQuantity(key, 1)}
                        disabled={unavailable}
                        aria-label={`One more ${displayTitle}`}
                      >
                        +
                      </button>
                    </div>

                    <strong className="cart-line-total">{formatPeso(unitPrice * quantity)}</strong>

                    <button
                      type="button"
                      className="cart-remove-btn"
                      onClick={() => removeFromCart(key)}
                      aria-label={`Remove ${displayTitle}`}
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
            id="pos-cart-checkout-btn"
            type="button"
            className="btn btn-primary cart-checkout-btn"
            disabled={!canPay}
            onClick={openPayment}
          >
            Pay {formatPeso(total)}
          </button>
        </div>
      </aside>

      {cart.length > 0 && !cartInView && !sheetOpen && (
        <div className="pos-mobile-cart-bar" role="region" aria-label="Order summary">
          <div className="pos-mobile-cart-info">
            <span className="pos-mobile-cart-count">
              {totalItems} {totalItems === 1 ? "item" : "items"}
            </span>
            <strong className="pos-mobile-cart-total">{formatPeso(total)}</strong>
          </div>
          <div className="pos-mobile-cart-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setSheetOpen(true)}
            >
              View order
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={!canPay}
              onClick={openPayment}
            >
              Pay
            </button>
          </div>
        </div>
      )}

      {undo && (
        <div className="pos-undo-bar" role="status" key={undo.id}>
          <span>{undo.message}</span>
          <button type="button" className="pos-undo-btn" onClick={undoLastChange}>
            Undo
          </button>
        </div>
      )}

      <PaymentModal
        isOpen={paymentOpen}
        cartItems={cart}
        totalAmount={total}
        onClose={() => setPaymentOpen(false)}
        onConfirmed={handlePaymentConfirmed}
      />

      {variantPickerProduct && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(event) => {
            if (event.target === event.currentTarget) setVariantPickerProduct(null);
          }}
        >
          <div
            ref={variantCardRef}
            className="modal-card modal-card-sm"
            role="dialog"
            aria-modal="true"
            aria-labelledby="variant-picker-title"
          >
            <div className="modal-header">
              <div>
                <h2 id="variant-picker-title">{variantPickerProduct.name}</h2>
                <p className="muted">Pick one</p>
              </div>
              <button
                type="button"
                className="modal-close"
                onClick={() => setVariantPickerProduct(null)}
                aria-label="Close"
              >
                ×
              </button>
            </div>
            <div className="variant-picker-list">
              {(variantPickerProduct.variants || []).map((variant, index) => (
                <button
                  key={variant.id}
                  type="button"
                  autoFocus={index === 0}
                  className="variant-picker-btn"
                  onClick={() => {
                    commitToCart(variantPickerProduct, variant);
                    setVariantPickerProduct(null);
                  }}
                >
                  <strong>{variant.name}</strong>
                  <span className="variant-picker-price">{formatPeso(variant.price)}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
