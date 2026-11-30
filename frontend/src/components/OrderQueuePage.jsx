import { SkeletonList } from "./Skeleton.jsx";
import { useCallback, useEffect, useState } from "react";
import { fetchOrderQueue, updateOrderQueueStatus } from "../api/auth.js";
import TransactionDetailsPage from "./TransactionDetailsPage.jsx";

const MAX_PREVIEW_ITEMS = 1;

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function formatOrderTime(value) {
  if (!value) return "";
  return new Date(value).toLocaleTimeString("en-PH", {
    timeZone: "Asia/Manila",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });
}

function formatTicketNumber(reference) {
  if (!reference) return "Order";
  const parts = String(reference).split("-");
  const code = parts[parts.length - 1] || reference;
  return `${code}`;
}

export default function OrderQueuePage() {
  const [filter, setFilter] = useState("active");
  const [orders, setOrders] = useState([]);
  const [counts, setCounts] = useState({ preparing: 0, ready: 0, served_today: 0 });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [selectedOrder, setSelectedOrder] = useState(null);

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
    }, 5000);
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
      setSelectedOrder(null);
      await loadQueue({ silent: true });
    } catch (err) {
      setError(err.message || "Failed to update order status.");
    } finally {
      setBusyId(null);
    }
  }

  const activeTotal = (counts.preparing || 0) + (counts.ready || 0);

  if (selectedOrder) {
    const canServe =
      selectedOrder.queue_status === "preparing" ||
      selectedOrder.queue_status === "ready";
    return (
      <TransactionDetailsPage
        transaction={selectedOrder}
        onBack={() => setSelectedOrder(null)}
        onServe={canServe ? () => handleStatusChange(selectedOrder, "served") : undefined}
        serving={busyId === selectedOrder.id}
      />
    );
  }

  return (
    <section className="panel" aria-label="Order Queue">
      <div className="queue-panel-header">
        <div className="queue-panel-top">
          <h2>Order Queue</h2>
          <div className="queue-filter-bar" role="tablist" aria-label="Queue status filter">


          </div>
        </div>
        <p className="muted">
          Track pending orders and mark them as served
        </p>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading ? (
        <SkeletonList count={4} label="Loading order queue" />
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
                className="queue-card"
                onClick={() => setSelectedOrder(order)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setSelectedOrder(order);
                  }
                }}
              >
                <div className="queue-card-top">
                  <div className="queue-time-row">
                    <strong className="queue-ref">
                      {formatTicketNumber(order.reference)}
                    </strong>
                    <span className="queue-time">
                      {formatOrderTime(order.created_at)}
                    </span>
                    <span
                      className={`tag queue-status-chip ${
                        order.queue_status === "preparing" ? "tag-warning" : "tag-active"
                      }`}
                    >
                      {order.queue_status === "preparing"
                        ? "Preparing"
                        : order.queue_status === "ready"
                          ? "Ready"
                          : "Served"}
                    </span>
                  </div>
                </div>

                <div className="queue-summary-line">
                  <span className="queue-customer-inline">
                    <span className="muted">Customer:</span>{" "}
                    <strong>{order.customer_name || "Walk-in"}</strong>
                  </span>
                  {items[0] && (
                    <span className="queue-item-inline">
                      <strong>{items[0].quantity}×</strong> {items[0].product_name}
                      {items[0].variant_name ? ` (${items[0].variant_name})` : ""}
                      {items.length > MAX_PREVIEW_ITEMS && (
                        <span className="queue-more-items">
                          {" "}+{items.length - MAX_PREVIEW_ITEMS} more
                        </span>
                      )}
                    </span>
                  )}
                </div>

                <div className="queue-card-footer">
                  <span className="queue-total">
                    Total: <strong>{formatCurrency(order.total_amount)}</strong>
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm queue-serve-btn"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedOrder(order);
                    }}
                  >
                    View Details
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
