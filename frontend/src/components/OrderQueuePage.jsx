import { useCallback, useEffect, useState } from "react";
import { fetchOrderQueue, updateOrderQueueStatus } from "../api/auth.js";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function formatOrderTime(value) {
  if (!value) return "";
  return new Date(value).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getStatusBadgeClass(queueStatus) {
  if (queueStatus === "served") return "tag tag-neutral";
  return "tag tag-warning";
}

function getStatusLabel(order) {
  if (order.queue_status === "served") return "Served";
  return "Preparing";
}

export default function OrderQueuePage() {
  const [filter, setFilter] = useState("active");
  const [orders, setOrders] = useState([]);
  const [counts, setCounts] = useState({ preparing: 0, ready: 0, served_today: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  const loadQueue = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    setError("");
    try {
      const data = await fetchOrderQueue({ status: filter });
      const nextCounts = data.counts || { preparing: 0, ready: 0, served_today: 0 };
      setOrders(data.orders || []);
      setCounts(nextCounts);
      window.dispatchEvent(
        new CustomEvent("order-queue-counts", { detail: nextCounts })
      );
    } catch (err) {
      setError(err.message || "Failed to load order queue.");
    } finally {
      if (!silent) setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    loadQueue();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadQueue({ silent: true });
      }
    }, 10000);
    return () => clearInterval(intervalId);
  }, [loadQueue]);

  async function handleStatusChange(order, nextStatus) {
    setBusyId(order.id);
    setError("");
    try {
      const updated = await updateOrderQueueStatus(order.id, nextStatus);
      window.dispatchEvent(
        new CustomEvent("order-queue-notify", {
          detail: { type: nextStatus, order: updated },
        })
      );
      await loadQueue({ silent: true });
    } catch (err) {
      setError(err.message || "Failed to update order status.");
    } finally {
      setBusyId(null);
    }
  }

  const activeTotal = (counts.preparing || 0) + (counts.ready || 0);

  return (
    <section className="panel" aria-label="Order Queue">
      <div className="panel-header queue-header">
        <div>
          <h2>Order Queue</h2>
          <p className="muted">
            Track pending orders and mark them as served
          </p>
        </div>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={() => loadQueue()}
          disabled={loading}
        >
          Refresh
        </button>
      </div>

      <div className="queue-filter-bar" role="tablist" aria-label="Queue status filter">
        <button
          type="button"
          role="tab"
          aria-selected={filter === "active"}
          className={`queue-filter-pill ${filter === "active" ? "is-active" : ""}`}
          onClick={() => setFilter("active")}
        >
          Pending ({activeTotal})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={filter === "served"}
          className={`queue-filter-pill ${filter === "served" ? "is-active" : ""}`}
          onClick={() => setFilter("served")}
        >
          Served Today ({counts.served_today || 0})
        </button>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <div className="loading-state">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <p>Loading order queue...</p>
        </div>
      ) : orders.length === 0 ? (
        <div className="empty-catalog">
          <p className="muted">
            {filter === "served"
              ? "No orders served today yet."
              : "No orders in this queue right now."}
          </p>
        </div>
      ) : (
        <div className="queue-grid">
          {orders.map((order) => {
            const isBusy = busyId === order.id;
            const items = order.items || [];
            return (
              <article
                key={order.id}
                className={`queue-card ${order.queue_status === "ready" ? "is-ready" : ""}`}
              >
                <div className="queue-card-top">
                  <div>
                    <strong className="queue-ref">{order.reference}</strong>
                    <span className="queue-time">
                      {formatOrderTime(order.created_at)}
                    </span>
                  </div>
                  <span className={getStatusBadgeClass(order.queue_status)}>
                    {getStatusLabel(order)}
                  </span>
                </div>

                <div className="queue-customer-row">
                  <span className="muted">Customer</span>
                  <strong>{order.customer_name || "Walk-in Customer"}</strong>
                </div>

                <ul className="queue-items-list">
                  {items.map((item) => (
                    <li
                      key={item.id || `${item.product_id}-${item.variant_name || "base"}`}
                      className="queue-item-row"
                    >
                      <span>
                        <strong>{item.quantity}×</strong> {item.product_name}
                        {item.variant_name ? ` (${item.variant_name})` : ""}
                      </span>
                      <span className="muted">{formatCurrency(item.line_total)}</span>
                    </li>
                  ))}
                </ul>

                <div className="queue-card-footer">
                  <span className="queue-total">
                    Total: <strong>{formatCurrency(order.total_amount)}</strong>
                  </span>

                  {(order.queue_status === "preparing" || order.queue_status === "ready") && (
                    <button
                      type="button"
                      className="btn btn-success btn-sm"
                      disabled={isBusy}
                      onClick={() => handleStatusChange(order, "served")}
                    >
                      {isBusy ? "Updating..." : "Served"}
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
