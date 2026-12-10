import { useEffect, useRef, useState } from "react";
import { ApiError, submitCheckout } from "../api/auth.js";
import { formatPeso } from "../utils/money.js";
import useFocusTrap from "../utils/useFocusTrap.js";

function newCheckoutKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export default function PaymentModal({ isOpen, cartItems, totalAmount, onClose, onConfirmed }) {
  const dialogRef = useRef(null);
  const cashInputRef = useRef(null);
  // One key per payment attempt: retries reuse it so the order is never created twice.
  const checkoutKeyRef = useRef(newCheckoutKey());
  const inFlightRef = useRef(false);
  const [customerName, setCustomerName] = useState("");
  const [amountTendered, setAmountTendered] = useState("");
  // "cash": the cashier types the amount received. "qr": the customer paid on GCash and the cashier confirms it arrived.
  const [method, setMethod] = useState("cash");
  // Intentional second step: the cashier confirms the cash is in hand before the order is saved.
  const [confirmingStep, setConfirmingStep] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useFocusTrap(dialogRef, isOpen);

  useEffect(() => {
    if (!isOpen) return;
    checkoutKeyRef.current = newCheckoutKey();
    setCustomerName("");
    setAmountTendered("");
    setMethod("cash");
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
  const hasCash = amountTendered !== "";
  const parsedTendered = Number(amountTendered);
  const isCashValid =
    hasCash &&
    !Number.isNaN(parsedTendered) &&
    parsedTendered >= Number(totalAmount.toFixed(2));
  const isCash = method === "cash";
  const canSubmit = isCustomerNameValid && (!isCash || isCashValid);
  const changeAmount = isCashValid ? Math.max(0, parsedTendered - totalAmount) : 0;
  const stillNeeded =
    hasCash && !Number.isNaN(parsedTendered) && parsedTendered < totalAmount
      ? totalAmount - parsedTendered
      : 0;

  const exactAmount = Number(totalAmount.toFixed(2));
  const quickCashAmounts = Array.from(
    new Set(
      [exactAmount, Math.ceil(totalAmount / 10) * 10, 20, 50, 100, 200, 500, 1000].filter(
        (amt) => amt >= totalAmount && amt > 0
      )
    )
  ).slice(0, 5);

  const itemCount = cartItems.reduce((sum, item) => sum + item.quantity, 0);

  let readout = { tone: "is-empty", label: "Change", value: "—" };
  if (isCashValid) {
    readout = { tone: "is-change", label: "Change", value: formatPeso(changeAmount) };
  } else if (stillNeeded > 0) {
    readout = { tone: "is-short", label: "Still needed", value: formatPeso(stillNeeded) };
  }

  async function handleConfirm(event) {
    event.preventDefault();
    setError("");

    if (!isCustomerNameValid) {
      setError("Please enter a valid customer name (letters only).");
      return;
    }

    if (isCash && !isCashValid) {
      setError("Cash received must be at least the total.");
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
        paymentMethod: method,
        amountTendered: isCash ? parsedTendered.toFixed(2) : undefined,
        customerName,
        idempotencyKey: checkoutKeyRef.current,
      });
      onConfirmed(receipt);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) {
        // The order may or may not have been saved. Retrying is safe: the same
        // key returns the original receipt instead of charging twice.
        setError(
          "Connection problem: we couldn't confirm this order. Tap Yes, Payment Received again. " +
            "If it already went through, you'll get the same receipt, not a second charge."
        );
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Couldn't save the order. Tap Yes, Payment Received again.");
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
        ref={dialogRef}
        className="modal-card pay-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="payment-modal-title"
      >
        <div className="modal-header">
          <div>
            <h2 id="payment-modal-title">
              {confirmingStep ? (isCash ? "Confirm cash received" : "Confirm GCash payment") : "Take payment"}
            </h2>
            <p className="muted">
              {itemCount} {itemCount === 1 ? "item" : "items"}
            </p>
          </div>
          <button
            type="button"
            className="modal-close"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close payment"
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
                    {isCash
                      ? `Did you receive ${formatPeso(parsedTendered)} in cash?`
                      : `Did you receive ${formatPeso(totalAmount)} on GCash?`}
                  </strong>
                  <p className="muted" style={{ margin: "4px 0 0", fontSize: "0.85rem" }}>
                    {isCash
                      ? "Please verify you have the cash in hand before finalizing this order."
                      : "Check the payment arrived in your GCash app before finalizing this order."}
                  </p>
                </div>
              </div>

              {isCash ? (
                <div className="pay-readout is-change">
                  <span className="pay-readout-label">Change</span>
                  <strong className="pay-readout-value">{formatPeso(changeAmount)}</strong>
                </div>
              ) : null}

              <div className="pay-confirm-details">
                <span>Customer: {customerName.trim()}</span>
                <span>Total: {formatPeso(totalAmount)}</span>
                {isCash ? (
                  <span>Cash received: {formatPeso(parsedTendered)}</span>
                ) : (
                  <span>Paid with: GCash</span>
                )}
              </div>

              <div className="pay-footer">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setError("");
                    setConfirmingStep(false);
                  }}
                  disabled={submitting}
                >
                  Go back
                </button>
                <button
                  type="submit"
                  className="btn cart-checkout-btn pay-submit"
                  disabled={submitting}
                  autoFocus
                >
                  {submitting ? "Saving order…" : "Yes, Payment Received"}
                </button>
              </div>
            </>
          ) : (
          <>
          <div className="payment-summary-banner">
            <span className="pay-total-label">Total</span>
            <strong className="payment-total-value">{formatPeso(totalAmount)}</strong>
          </div>

          <div className="payment-method-grid payment-method-grid--compact" role="group" aria-label="Payment method">
            <button
              type="button"
              className={`payment-method-btn ${isCash ? "is-active" : ""}`}
              aria-pressed={isCash}
              onClick={() => {
                setError("");
                setMethod("cash");
              }}
              disabled={submitting}
            >
              <span className="payment-method-title">Cash</span>
            </button>
            <button
              type="button"
              className={`payment-method-btn ${!isCash ? "is-active" : ""}`}
              aria-pressed={!isCash}
              onClick={() => {
                setError("");
                setMethod("qr");
              }}
              disabled={submitting}
            >
              <span className="payment-method-title">GCash</span>
            </button>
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

            {isCash ? (
              <>
              <div className="field">
                <label htmlFor="cash-tendered-input" className="field-label">
                  Cash received
                </label>
                <input
                  ref={cashInputRef}
                  id="cash-tendered-input"
                  type="text"
                  inputMode="decimal"
                  pattern="[0-9]*[.]?[0-9]*"
                  autoComplete="off"
                  enterKeyHint="done"
                  placeholder="₱0"
                  className={`input pay-cash-input ${stillNeeded > 0 ? "has-error" : ""}`}
                  value={amountTendered}
                  aria-describedby="pay-readout"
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

              <div className="quick-cash-row" role="group" aria-label="Cash amounts">
                {quickCashAmounts.map((amt) => {
                  const selected = isCashValid && parsedTendered === amt;
                  return (
                    <button
                      key={amt}
                      type="button"
                      className={`btn-mini ${selected ? "is-active" : ""}`}
                      aria-pressed={selected}
                      onClick={() => setAmountTendered(String(amt))}
                      disabled={submitting}
                    >
                      {amt === exactAmount ? `Exact ${formatPeso(amt)}` : formatPeso(amt)}
                    </button>
                  );
                })}
              </div>

              <div id="pay-readout" className={`pay-readout ${readout.tone}`} aria-live="polite">
                <span className="pay-readout-label">{readout.label}</span>
                <strong className="pay-readout-value">{readout.value}</strong>
              </div>
              </>
            ) : (
            <p className="pay-gcash-note muted">
              Ask the customer to show the GCash payment. Check that {formatPeso(totalAmount)} arrived in your
              GCash app, then confirm below.
            </p>
            )}
          </div>

          <div className="pay-footer">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={onClose}
              disabled={submitting}
            >
              Back
            </button>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={submitting || !canSubmit}
            >
              {isCash ? "Confirm Payment" : "Confirm GCash Payment"}
            </button>
          </div>
          </>
          )}
        </form>
      </section>
    </div>
  );
}
