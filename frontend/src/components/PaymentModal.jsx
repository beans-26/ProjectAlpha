import { useEffect, useRef, useState } from "react";
import { ApiError, submitCheckout } from "../api/auth.js";

function newCheckoutKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

export default function PaymentModal({ isOpen, cartItems, totalAmount, onClose, onConfirmed }) {
  const cashInputRef = useRef(null);
  // One key per payment attempt: retries reuse it so the order is never created twice.
  const checkoutKeyRef = useRef(newCheckoutKey());
  const inFlightRef = useRef(false);
  const [customerName, setCustomerName] = useState("");
  const [amountTendered, setAmountTendered] = useState("");
  const [confirmingStep, setConfirmingStep] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    checkoutKeyRef.current = newCheckoutKey();
    setCustomerName("");
    setAmountTendered("0");
    setConfirmingStep(false);
    setError("");
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape" && !submitting) {
        if (confirmingStep) {
          setConfirmingStep(false);
        } else {
          onClose();
        }
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, submitting, confirmingStep, onClose]);

  if (!isOpen) return null;

  const isCustomerNameValid =
    customerName.trim().length > 0 &&
    /^[a-zA-Z\s.'-]+$/.test(customerName.trim()) &&
    /[a-zA-Z]/.test(customerName.trim());
  const parsedTendered = Number(amountTendered);
  const isCashValid =
    amountTendered !== "" &&
    !Number.isNaN(parsedTendered) &&
    parsedTendered >= Number(totalAmount.toFixed(2));
  const changeAmount = !Number.isNaN(parsedTendered)
    ? Math.max(0, parsedTendered - totalAmount)
    : 0;
  const shortfall =
    !Number.isNaN(parsedTendered) && parsedTendered < totalAmount
      ? totalAmount - parsedTendered
      : 0;

  const quickCashAmounts = Array.from(
    new Set(
      [
        Number(totalAmount.toFixed(2)),
        Math.ceil(totalAmount / 10) * 10,
        20,
        50,
        100,
        200,
        500,
        1000,
      ].filter((amt) => amt >= totalAmount && amt > 0)
    )
  ).slice(0, 5);

  const itemCount = cartItems.reduce((sum, item) => sum + item.quantity, 0);

  async function handleConfirm(event) {
    event.preventDefault();
    setError("");

    if (!isCustomerNameValid) {
      setError("Please enter a valid customer name (letters only).");
      return;
    }

    if (!isCashValid) {
      setError("Cash received must be at least the total amount.");
      return;
    }

    if (!confirmingStep) {
      setConfirmingStep(true);
      return;
    }

    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setSubmitting(true);
    try {
      const receipt = await submitCheckout({
        items: cartItems.map((item) => ({
          product_id: item.product.id,
          ...(item.variant ? { variant_id: item.variant.id } : {}),
          quantity: item.quantity,
        })),
        paymentMethod: "cash",
        amountTendered: parsedTendered.toFixed(2),
        customerName,
        idempotencyKey: checkoutKeyRef.current,
      });
      onConfirmed(receipt);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        // The order may or may not have been saved. Retrying is safe: the same
        // key returns the original receipt instead of charging twice.
        setError(
          "Connection problem: we couldn't confirm this order. Tap Confirm again. " +
            "If it already went through, you'll get the same receipt, not a second charge."
        );
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Payment confirmation failed. Please try again.");
      }
    } finally {
      inFlightRef.current = false;
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose();
      }}
    >
      <section
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="payment-modal-title"
      >
        <div className="modal-header">
          <div>
            <h2 id="payment-modal-title">
              {confirmingStep ? "Confirm Cash Received" : "Complete Payment"}
            </h2>
            <p className="muted">
              {itemCount} {itemCount === 1 ? "item" : "items"} in current order
            </p>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close payment modal"
          >
            ×
          </button>
        </div>

        <form className="auth-form" onSubmit={handleConfirm} noValidate>
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}

          {confirmingStep ? (
            <>
              <div className="payment-summary-banner">
                <div>
                  <strong>
                    Did you receive {formatCurrency(parsedTendered)} in cash?
                  </strong>
                  <p className="muted" style={{ margin: "4px 0 0", fontSize: "0.85rem" }}>
                    Please verify you have the cash in hand before finalizing this order.
                  </p>
                </div>
              </div>

              <div className="change-readout">
                <div>
                  <span className="stat-label">Change Due</span>
                  <strong className="change-value stat-value-success">
                    {formatCurrency(changeAmount)}
                  </strong>
                </div>
                <div className="change-breakdown">
                  {customerName.trim() && (
                    <span>Customer: {customerName.trim()}</span>
                  )}
                  <span>Order Total: {formatCurrency(totalAmount)}</span>
                  <span>Cash Received: {formatCurrency(parsedTendered)}</span>
                </div>
              </div>

              <div className="modal-footer">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setError("");
                    setConfirmingStep(false);
                  }}
                  disabled={submitting}
                >
                  Go Back
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={submitting}
                  autoFocus
                >
                  {submitting ? "Processing..." : "Yes, Payment Received"}
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="payment-summary-banner">
                <span className="stat-label">Total Due</span>
                <strong className="payment-total-value">
                  {formatCurrency(totalAmount)}
                </strong>
              </div>

              <div className="cash-payment-panel">
                <div className="field">
                  <label htmlFor="customer-name-input" className="field-label">
                    Customer Name
                  </label>
                  <input
                    id="customer-name-input"
                    type="text"
                    className="input"
                    autoCapitalize="words"
                    value={customerName}
                    onChange={(e) => {
                      const cleaned = e.target.value
                        .replace(/[^a-zA-Z\s.'-]/g, "")
                        .replace(/(^|\s)([a-z])/g, (_, space, ch) => `${space}${ch.toUpperCase()}`);
                      setCustomerName(cleaned);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        cashInputRef.current?.focus();
                      }
                    }}
                    enterKeyHint="next"
                    placeholder="e.g. Juan Dela Cruz"
                    disabled={submitting}
                    required
                    autoFocus
                  />
                </div>

                <div className="field">
                  <label htmlFor="cash-tendered-input" className="field-label">
                    Cash Received (PHP)
                  </label>
                  <input
                    ref={cashInputRef}
                    id="cash-tendered-input"
                    type="text"
                    inputMode="decimal"
                    pattern="[0-9]*[.]?[0-9]*"
                    autoComplete="off"
                    className={`input ${!isCashValid && amountTendered !== "" && amountTendered !== "0" ? "has-error" : ""}`}
                    value={amountTendered}
                    onChange={(e) => {
                      const cleaned = e.target.value
                        .replace(/[^0-9.]/g, "")
                        .replace(/(\..*)\./g, "$1");
                      setAmountTendered(cleaned);
                    }}
                    onFocus={(e) => e.target.select()}
                    disabled={submitting}
                  />
                </div>

                <div className="quick-cash-row" aria-label="Quick cash presets">
                  {quickCashAmounts.map((amt) => (
                    <button
                      key={amt}
                      type="button"
                      className="btn-mini"
                      onClick={() => setAmountTendered(amt.toFixed(2))}
                      disabled={submitting}
                    >
                      {amt === Number(totalAmount.toFixed(2))
                        ? `Exact (${formatCurrency(amt)})`
                        : formatCurrency(amt)}
                    </button>
                  ))}
                </div>

                <div className="change-readout">
                  <div>
                    <span className="stat-label">
                      {shortfall > 0 ? "Remaining Shortfall" : "Change Due"}
                    </span>
                    <strong
                      className={`change-value ${
                        shortfall > 0 ? "stat-value-danger" : "stat-value-success"
                      }`}
                    >
                      {shortfall > 0
                        ? `-${formatCurrency(shortfall)}`
                        : formatCurrency(changeAmount)}
                    </strong>
                  </div>
                  <div className="change-breakdown">
                    <span>Order Total: {formatCurrency(totalAmount)}</span>
                    <span>
                      Tendered:{" "}
                      {amountTendered === "" || Number.isNaN(parsedTendered)
                        ? formatCurrency(0)
                        : formatCurrency(parsedTendered)}
                    </span>
                  </div>
                </div>
              </div>

              <div className="modal-footer">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={onClose}
                  disabled={submitting}
                >
                  Back to Order
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={submitting || !isCustomerNameValid || !isCashValid}
                >
                  Confirm Payment
                </button>
              </div>
            </>
          )}
        </form>
      </section>
    </div>
  );
}
