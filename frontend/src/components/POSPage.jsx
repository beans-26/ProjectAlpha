import { useCallback, useEffect, useState } from "react";
import { fetchOrderQueue, fetchProducts } from "../api/auth.js";
import PaymentModal from "./PaymentModal.jsx";
import ReceiptPage from "./ReceiptPage.jsx";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

const POS_CART_STORAGE_KEY = "hotdog_pos_cart";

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

export default function POSPage({ onCheckQueue }) {
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [cart, setCart] = useState(() => loadSavedCart());
  const [variantPickerProduct, setVariantPickerProduct] = useState(null);
  const [paymentOpen, setPaymentOpen] = useState(false);
  const [completedReceipt, setCompletedReceipt] = useState(null);
  const [cartInView, setCartInView] = useState(false);
  const [pendingQueueCount, setPendingQueueCount] = useState(0);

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
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        refreshPendingQueue();
      }
    }, 5000);
    function handleCounts(event) {
      const counts = event.detail || {};
      setPendingQueueCount((counts.preparing || 0) + (counts.ready || 0));
    }
    window.addEventListener("order-queue-counts", handleCounts);
    window.addEventListener("order-queue-updated", refreshPendingQueue);
    return () => {
      clearInterval(intervalId);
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
  }, [cart.length, completedReceipt]);

  const loadAvailableProducts = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchProducts({
        show: "available",
      });
      setProducts(data.products || []);
    } catch (err) {
      setError(err.message || "Failed to load available products.");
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
          item.key === key
            ? { ...item, quantity: item.quantity + 1 }
            : item
        );
      }
      return [
        ...prev,
        {
          key,
          product,
          variant,
          unitPrice,
          quantity: 1,
        },
      ];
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

  function updateQuantity(itemKey, delta) {
    setCart((prev) =>
      prev
        .map((item) =>
          item.key === itemKey
            ? { ...item, quantity: item.quantity + delta }
            : item
        )
        .filter((item) => item.quantity > 0)
    );
  }

  function removeFromCart(itemKey) {
    setCart((prev) => prev.filter((item) => item.key !== itemKey));
  }

  function clearCart() {
    setCart([]);
  }

  const cartQuantityMap = new Map();
  for (const item of cart) {
    cartQuantityMap.set(
      item.product.id,
      (cartQuantityMap.get(item.product.id) || 0) + item.quantity
    );
  }
  const totalItems = cart.reduce((sum, item) => sum + item.quantity, 0);
  const subtotal = cart.reduce(
    (sum, item) => sum + item.unitPrice * item.quantity,
    0
  );
  const total = subtotal;

  function handlePaymentConfirmed(receipt) {
    setPaymentOpen(false);
    setCart([]);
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
      <section className="panel pos-catalog-panel" aria-label="Available products">
        <div className="panel-header pos-catalog-header">
          <div className="pos-catalog-heading">
            <h2>New Sale</h2>
            <p className="muted">
              Select available products to add them to the current order
            </p>
          </div>
          <span className="pos-count-pill">
            {products.length} available
          </span>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        {loading ? (
          <div className="loading-state">
            <span className="spinner spinner-lg" aria-hidden="true" />
            <p>Loading available products...</p>
          </div>
        ) : products.length === 0 ? (
          <div className="empty-catalog">
            <p className="muted">
              No available products in the catalog.
            </p>
          </div>
        ) : (
          <div className="pos-product-grid">
            {products.map((product) => {
              const qtyInCart = cartQuantityMap.get(product.id) || 0;
              return (
                <article key={product.id} className="pos-product-card">
                  <div className="pos-product-media">
                    {product.image_url ? (
                      <img
                        src={product.image_url}
                        alt={product.name}
                        className="product-card-img"
                      />
                    ) : (
                      <div className="product-card-placeholder" aria-hidden="true">
                        <svg
                          viewBox="0 0 24 24"
                          width="28"
                          height="28"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.6"
                        >
                          <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
                        </svg>
                      </div>
                    )}
                    {qtyInCart > 0 && (
                      <span className="pos-in-cart-badge">{qtyInCart} in order</span>
                    )}
                  </div>

                  <div className="pos-product-body">
                    <div className="product-title-row">
                      <h3 className="product-title">{product.name}</h3>
                      <strong className="product-price">
                        {formatCurrency(product.price)}
                      </strong>
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm pos-add-btn"
                      onClick={() => addToCart(product)}
                    >
                      + Add
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <aside
        id="pos-cart-panel"
        className="panel pos-cart-panel"
        aria-label="Current order"
      >
        <div className="panel-header">
          <div>
            <h2>Current Order</h2>
            <p className="muted">
              {totalItems} {totalItems === 1 ? "item" : "items"} selected
            </p>
          </div>
          {cart.length > 0 && (
            <button
              type="button"
              className="btn-mini btn-mini-danger"
              onClick={clearCart}
            >
              Clear
            </button>
          )}
        </div>

        {cart.length === 0 ? (
          <div className="cart-empty">
            <p className="muted">
              Your order is empty. Click <strong>+ Add</strong> on any available
              product to begin.
            </p>
          </div>
        ) : (
          <ul className="cart-list">
            {cart.map(({ key, product, variant, unitPrice, quantity }) => {
              const displayTitle = variant
                ? `${product.name} (${variant.name})`
                : product.name;
              return (
                <li key={key} className="cart-item">
                  <div className="cart-item-info">
                    <strong>{displayTitle}</strong>
                    <span>{formatCurrency(unitPrice)} each</span>
                  </div>

                  <div className="cart-item-controls">
                    <div className="qty-stepper">
                      <button
                        type="button"
                        className="qty-btn"
                        onClick={() => updateQuantity(key, -1)}
                        aria-label={`Decrease ${displayTitle} quantity`}
                      >
                        −
                      </button>
                      <span className="qty-value">{quantity}</span>
                      <button
                        type="button"
                        className="qty-btn"
                        onClick={() => updateQuantity(key, 1)}
                        aria-label={`Increase ${displayTitle} quantity`}
                      >
                        +
                      </button>
                    </div>

                    <strong className="cart-line-total">
                      {formatCurrency(unitPrice * quantity)}
                    </strong>

                    <button
                      type="button"
                      className="cart-remove-btn"
                      onClick={() => removeFromCart(key)}
                      aria-label={`Remove ${displayTitle} from order`}
                      title="Remove item"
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
          <div className="cart-summary-row">
            <span>Subtotal</span>
            <span>{formatCurrency(subtotal)}</span>
          </div>
          <div className="cart-summary-row cart-summary-total">
            <strong>Total</strong>
            <strong>{formatCurrency(total)}</strong>
          </div>
          <button
            id="pos-cart-checkout-btn"
            type="button"
            className="btn btn-primary cart-checkout-btn"
            disabled={cart.length === 0}
            onClick={() => setPaymentOpen(true)}
          >
            Proceed to Payment · {formatCurrency(total)}
          </button>
        </div>
      </aside>

      {cart.length > 0 && !cartInView && (
        <div className="pos-mobile-cart-bar" role="region" aria-label="Quick order summary">
          <div className="pos-mobile-cart-info">
            <span className="pos-mobile-cart-count">
              {totalItems} {totalItems === 1 ? "item" : "items"}
            </span>
            <strong className="pos-mobile-cart-total">
              {formatCurrency(total)}
            </strong>
          </div>
          <div className="pos-mobile-cart-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                document
                  .getElementById("pos-cart-panel")
                  ?.scrollIntoView({ behavior: "smooth", block: "start" });
              }}
            >
              View Order
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setPaymentOpen(true)}
            >
              Pay {formatCurrency(total)}
            </button>
          </div>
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
          role="dialog"
          aria-modal="true"
          aria-labelledby="variant-picker-title"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setVariantPickerProduct(null);
            }
          }}
        >
          <div className="modal-card modal-card-sm">
            <div className="modal-header">
              <div>
                <h2 id="variant-picker-title">{variantPickerProduct.name}</h2>
                <p className="muted">Choose a flavor or option</p>
              </div>
              <button
                type="button"
                className="modal-close"
                onClick={() => setVariantPickerProduct(null)}
                aria-label="Close variant picker"
              >
                ×
              </button>
            </div>
            <div className="variant-picker-list">
              {(variantPickerProduct.variants || []).map((variant) => (
                <button
                  key={variant.id}
                  type="button"
                  className="variant-picker-btn"
                  onClick={() => {
                    commitToCart(variantPickerProduct, variant);
                    setVariantPickerProduct(null);
                  }}
                >
                  <strong>{variant.name}</strong>
                  <span>{formatCurrency(variant.price)}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
