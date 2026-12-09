import { useCallback, useEffect, useState } from "react";
import {
  fetchOnlineReceiptUrl,
  fetchOnlineStaffOrders,
  rejectOnlineStaffOrder,
  verifyOnlineStaffOrder,
} from "../api/auth.js";
import { formatPeso } from "../utils/money.js";
import "./OnlineOrdersPage.css";

const REFRESH_MS = 20000;

function formatWhen(value) {
  if (!value) return "";
  return new Date(value).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Online orders waiting for the payment check. Tap one to open its payment check as a popup. */
export default function OnlineOrdersPage() {
  const [list, setList] = useState({ orders: [] });
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setList(await fetchOnlineStaffOrders("pending"));
      setError("");
    } catch (err) {
      setError(err.message || "Couldn't load online orders.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  const selected = list.orders.find((order) => order.id === selectedId) || null;

  // Close with Escape, and stop the page behind the popup from scrolling.
  useEffect(() => {
    if (!selected) return undefined;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKey(event) {
      if (event.key === "Escape") setSelectedId(null);
    }
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previous;
      window.removeEventListener("keydown", onKey);
    };
  }, [selected]);

  // After a verify or reject the order leaves the list; tell the sidebar badge to refresh too.
  const afterAction = useCallback(() => {
    setSelectedId(null);
    load();
    window.dispatchEvent(new Event("online-orders-updated"));
  }, [load]);

  return (
    <div className="oo-page">
      <div className="oo-page-head">
        <h2>Online Orders</h2>
        <p className="muted">Waiting for payment check</p>
      </div>

      {error ? <div className="alert alert-error" role="alert">{error}</div> : null}

      {loading && list.orders.length === 0 ? (
        <p className="muted oo-empty">Loading orders...</p>
      ) : list.orders.length === 0 ? (
        <section className="panel">
          <p className="muted oo-empty">No payments waiting for a check.</p>
        </section>
      ) : (
        <ul className="oo-list oo-list-grid">
          {list.orders.map((order) => (
            <li key={order.id}>
              <button type="button" className="oo-row" onClick={() => setSelectedId(order.id)}>
                <span className="oo-row-main">
                  <strong>{order.order_number || `Order #${order.id}`}</strong>
                  <span>{order.customer_name}</span>
                </span>
                <span className="oo-row-side">
                  <strong>{formatPeso(Number(order.total_amount))}</strong>
                  <span className="muted">{formatWhen(order.created_at)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {selected ? (
        <div
          className="oo-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={selected.order_number || `Order ${selected.id}`}
          onClick={(event) => {
            if (event.target === event.currentTarget) setSelectedId(null);
          }}
        >
          <div className="oo-modal">
            <button type="button" className="oo-modal-close" onClick={() => setSelectedId(null)} aria-label="Close">
              ×
            </button>
            <OrderDetail key={selected.id} order={selected} onVerified={afterAction} onRejected={afterAction} />
          </div>
        </div>
      ) : null}
    </div>
  );
}

function OrderDetail({ order, onVerified, onRejected }) {
  // "confirm" or "reject" while the cashier is asked to double-check, otherwise null.
  const [confirming, setConfirming] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState({ type: "", text: "" });
  const [viewer, setViewer] = useState(null);

  useEffect(() => {
    return () => {
      if (viewer) URL.revokeObjectURL(viewer.url);
    };
  }, [viewer]);

  async function verify() {
    setBusy(true);
    setNotice({ type: "", text: "" });
    try {
      await verifyOnlineStaffOrder(order.id);
      onVerified();
    } catch (err) {
      setConfirming(null);
      setNotice({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function reject() {
    setBusy(true);
    setNotice({ type: "", text: "" });
    try {
      await rejectOnlineStaffOrder(order.id);
      onRejected();
    } catch (err) {
      setConfirming(null);
      setNotice({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function showReceipt(receipt) {
    setBusy(true);
    try {
      const url = await fetchOnlineReceiptUrl(order.id, receipt.sequence);
      setViewer({ url, label: `Payment screenshot ${receipt.sequence}` });
    } catch (err) {
      setNotice({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  }

  function closeViewer() {
    if (viewer) URL.revokeObjectURL(viewer.url);
    setViewer(null);
  }

  const canVerify = !busy;

  return (
    <div className="oo-detail">
      <header className="oo-head">
        <div>
          <h2>{order.order_number || `Order #${order.id}`}</h2>
          <p className="muted">Placed {formatWhen(order.created_at)}</p>
        </div>
      </header>

      <div className="oo-amount">
        <span className="muted">Amount to check</span>
        <strong>{formatPeso(Number(order.total_amount))}</strong>
      </div>

      <dl className="oo-facts">
        <div>
          <dt>Customer</dt>
          <dd>{order.customer_name}</dd>
        </div>
      </dl>

      <h3 className="oo-subhead">Items</h3>
      <ul className="oo-items">
        {order.items.map((item, index) => (
          <li key={index}>
            <span>
              {item.quantity} × {item.name}
              {item.variant ? ` (${item.variant})` : ""}
            </span>
            <span>{formatPeso(Number(item.line_total))}</span>
          </li>
        ))}
      </ul>

      <h3 className="oo-subhead">Payment screenshot</h3>
      {order.receipts.length === 0 ? (
        <p className="muted">No screenshot was uploaded.</p>
      ) : (
        <ul className="oo-receipts">
          {order.receipts.map((receipt) => (
            <li key={receipt.sequence}>
              <button
                type="button"
                className="oo-receipt-link"
                disabled={!receipt.available || busy}
                onClick={() => showReceipt(receipt)}
              >
                <span className="oo-receipt-text">
                  {receipt.available ? `Screenshot ${receipt.sequence}` : `Screenshot ${receipt.sequence} (removed)`}
                  <span className="muted"> · sent {formatWhen(receipt.submitted_at)}</span>
                </span>
                {receipt.available ? (
                  <span className="oo-view-chip" aria-hidden="true">
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z" />
                      <circle cx="12" cy="12" r="3" />
                    </svg>
                    View
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="oo-action-box">
        <p className="oo-reminder">
          Check your GCash account first. Confirm this amount arrived before you confirm the payment.
        </p>

        {confirming ? (
          <div className="oo-confirm-backdrop">
          <div className="oo-confirm" role="alertdialog" aria-modal="true" aria-label="Please confirm">
            <strong>
              {confirming === "confirm"
                ? `Confirm the ${formatPeso(Number(order.total_amount))} payment?`
                : "Reject this payment?"}
            </strong>
            <span className="muted">
              {confirming === "confirm"
                ? "The customer will get an email and the order goes to the Order Queue."
                : "The customer will get an email and can send a new screenshot."}
            </span>
            <div className="oo-row-buttons">
              <button type="button" className="btn btn-secondary" onClick={() => setConfirming(null)} disabled={busy}>
                Go back
              </button>
              <button
                type="button"
                className={confirming === "confirm" ? "btn btn-primary" : "btn btn-danger"}
                onClick={confirming === "confirm" ? verify : reject}
                disabled={busy}
              >
                {busy ? "Working..." : confirming === "confirm" ? "Yes, confirm payment" : "Yes, reject payment"}
              </button>
            </div>
          </div>
          </div>
        ) : null}

        <button type="button" className="btn btn-primary oo-wide" onClick={() => setConfirming("confirm")} disabled={!canVerify}>
          Confirm payment
        </button>

        <button type="button" className="btn btn-secondary oo-wide" onClick={() => setConfirming("reject")} disabled={busy}>
          Reject payment
        </button>
      </div>

      {notice.text ? (
        <p className={notice.type === "error" ? "alert alert-error" : "alert alert-info"} role="status">
          {notice.text}
        </p>
      ) : null}

      {viewer ? (
        <div className="oo-viewer" role="dialog" aria-modal="true" aria-label={viewer.label} onClick={closeViewer}>
          <button type="button" className="btn btn-secondary oo-viewer-close" onClick={closeViewer}>
            Close
          </button>
          <img src={viewer.url} alt={viewer.label} className="oo-viewer-img" />
        </div>
      ) : null}
    </div>
  );
}
