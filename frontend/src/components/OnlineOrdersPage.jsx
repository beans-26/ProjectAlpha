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
const GCASH_PACKAGE = "com.globe.gcash.android";
const GCASH_PLAY_URL = `https://play.google.com/store/apps/details?id=${GCASH_PACKAGE}`;

function formatWhen(value) {
  if (!value) return "";
  return new Date(value).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Opens the GCash app. If it does not open, sends the cashier to the Play Store. */
function openGcash() {
  window.location.href = "gcash://";
  setTimeout(() => {
    if (!document.hidden) window.open(GCASH_PLAY_URL, "_blank", "noopener");
  }, 1200);
}

/** Online orders waiting for the payment check. Once verified, an order moves to the Order Queue. */
export default function OnlineOrdersPage() {
  const [list, setList] = useState({ orders: [] });
  const [selected, setSelected] = useState(null);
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

  return (
    <div className="oo-layout">
      <section className="panel oo-list-panel" aria-label="Online orders">
        <div className="panel-header">
          <div>
            <h2>Online Orders</h2>
            <p className="muted">Waiting for payment check</p>
          </div>
        </div>

        {error ? <div className="alert alert-error" role="alert">{error}</div> : null}

        {loading && list.orders.length === 0 ? (
          <p className="muted oo-empty">Loading orders...</p>
        ) : list.orders.length === 0 ? (
          <p className="muted oo-empty">No payments waiting for a check.</p>
        ) : (
          <ul className="oo-list">
            {list.orders.map((order) => (
              <li key={order.id}>
                <button
                  type="button"
                  className={`oo-row ${selected?.id === order.id ? "is-selected" : ""}`}
                  onClick={() => setSelected(order)}
                >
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
      </section>

      <section className="panel oo-detail-panel" aria-label="Order details">
        {selected ? (
          <OrderDetail
            key={selected.id}
            order={selected}
            onVerified={() => {
              setSelected(null);
              load();
              window.dispatchEvent(new Event("online-orders-updated"));
            }}
            onRejected={() => {
              setSelected(null);
              load();
              window.dispatchEvent(new Event("online-orders-updated"));
            }}
          />
        ) : (
          <p className="muted oo-empty">Choose an order to see its payment screenshot and details.</p>
        )}
      </section>
    </div>
  );
}

function OrderDetail({ order, onVerified, onRejected }) {
  const [reference, setReference] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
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
      await verifyOnlineStaffOrder(order.id, reference);
      onVerified();
    } catch (err) {
      setNotice({ type: "error", text: err.message });
    } finally {
      setBusy(false);
    }
  }

  async function reject() {
    setBusy(true);
    setNotice({ type: "", text: "" });
    try {
      await rejectOnlineStaffOrder(order.id, reason);
      onRejected();
    } catch (err) {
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

  const canVerify = reference.trim().length > 0 && !busy;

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
        <div>
          <dt>Email</dt>
          <dd><a href={`mailto:${order.customer_email}`}>{order.customer_email}</a></dd>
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
                {receipt.available ? `Screenshot ${receipt.sequence}` : `Screenshot ${receipt.sequence} (removed)`}
                <span className="muted"> · sent {formatWhen(receipt.submitted_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="oo-action-box">
        <p className="oo-reminder">
          Check your GCash account first. Confirm this amount arrived before you verify.
        </p>
        <button type="button" className="btn btn-secondary btn-sm" onClick={openGcash}>
          Open GCash
        </button>

        <label className="field-label" htmlFor="oo-reference">GCash reference number</label>
        <input
          id="oo-reference"
          className="input"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          placeholder="As shown in the screenshot"
          autoComplete="off"
        />

        <button type="button" className="btn btn-primary oo-wide" onClick={verify} disabled={!canVerify}>
          Verify payment
        </button>

        {rejecting ? (
          <div className="oo-reject">
            <label className="field-label" htmlFor="oo-reason">Reason the customer will see</label>
            <textarea
              id="oo-reason"
              className="input"
              rows={2}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="For example: the amount does not match"
            />
            <div className="oo-row-buttons">
              <button type="button" className="btn btn-secondary" onClick={() => setRejecting(false)} disabled={busy}>
                Cancel
              </button>
              <button type="button" className="btn btn-danger" onClick={reject} disabled={busy || !reason.trim()}>
                Reject payment
              </button>
            </div>
          </div>
        ) : (
          <button type="button" className="btn btn-secondary oo-wide" onClick={() => setRejecting(true)} disabled={busy}>
            Reject payment
          </button>
        )}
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
