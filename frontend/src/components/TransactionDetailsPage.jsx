import { useState } from "react";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function formatCustomerName(name) {
  const cleaned = (name || "").trim();
  if (!cleaned) return "";
  return cleaned.replace(/(^|\s)([a-z])/g, (_, space, ch) => `${space}${ch.toUpperCase()}`);
}

function formatPaymentLabel(txn) {
  if (txn.payment_method_label) return txn.payment_method_label;
  if (txn.payment_method === "qr") return "QR Payment";
  if (txn.payment_method === "cash") return "Cash";
  if (txn.payment_method === "ewallet") return "E-Wallet";
  if (txn.payment_method === "card") return "Card";
  return txn.payment_method || "Cash";
}

export default function TransactionDetailsPage({
  transaction,
  onBack,
  onServe,
  serving = false,
}) {
  const [confirmingServe, setConfirmingServe] = useState(false);
  if (!transaction) return null;

  const items = transaction.items || [];
  const totalQuantity = items.reduce(
    (sum, item) => sum + Number(item.quantity || 0),
    0
  );
  const cashier = transaction.cashier_info || {
    username: transaction.cashier_display || "POS Register",
    full_name: transaction.cashier_display || "POS Register",
    email: "",
    role: "Cashier",
  };

  return (
    <div className="dashboard-page">
      <section className="panel receipt-print-surface" aria-label="Transaction details">
        <div className="txn-details-header">
          <div style={{ flex: "1 1 100%", minWidth: 0 }}>

            <div className="txn-title-row" style={{display: "flex", alignItems: "center", justifyContent: "space-between", width: "100%"}}>
              <h2 className="txn-details-title">
                {formatCustomerName(transaction.customer_name) || "Walk-in"}
              </h2>
              {(transaction.queue_status === "preparing" || transaction.queue_status === "ready") && (
                <span className="tag tag-warning" style={{ marginLeft: "auto", whiteSpace: "nowrap" }}>
                  Pending
                </span>
              )}
              {transaction.queue_status === "served" && (
                <span className="tag tag-active" style={{ marginLeft: "auto", whiteSpace: "nowrap" }}>
                  Completed
                </span>
              )}
            </div>
            <p className="muted">
              {new Date(transaction.created_at).toLocaleString("en-PH", {
                timeZone: "Asia/Manila",
              })}
            </p>
          </div>

        </div>

        <article className="txn-info-card" aria-label="Transaction information">
          <h3>Transaction Information</h3>
          <dl className="txn-dl">
            <div>
              <dt>Cashier</dt>
              <dd>{cashier.full_name || "—"}</dd>
            </div>
            {transaction.customer_name && (
              <div>
                <dt>Customer</dt>
                <dd>{formatCustomerName(transaction.customer_name)}</dd>
              </div>
            )}
            <div>
              <dt>Payment Method</dt>
              <dd>{formatPaymentLabel(transaction)}</dd>
            </div>
            <div>
              <dt>Amount Tendered</dt>
              <dd>
                {transaction.amount_tendered !== null &&
                transaction.amount_tendered !== undefined
                  ? formatCurrency(transaction.amount_tendered)
                  : formatCurrency(transaction.total_amount)}
              </dd>
            </div>
            <div>
              <dt>Change</dt>
              <dd>{formatCurrency(transaction.change_amount || 0)}</dd>
            </div>
          </dl>
        </article>

        <div className="txn-order-items">
          <div>
            <h3>Complete Order Details</h3>
            <p className="muted">
              {totalQuantity} {totalQuantity === 1 ? "item" : "items"} purchased
            </p>
          </div>

          <div className="mobile-txn-list">
            {items.length === 0 ? (
              <p className="muted">No line items recorded for this transaction.</p>
            ) : (
              items.map((item) => (
                <div
                  key={item.id || `${item.product_id}-${item.variant_name || "base"}`}
                  className="mobile-txn-card"
                >
                  <div className="mobile-txn-top">
                    <strong>
                      {item.product_name}
                      {item.variant_name ? ` (${item.variant_name})` : ""}
                    </strong>
                    <strong>{formatCurrency(item.line_total)}</strong>
                  </div>
                  <div className="mobile-txn-bottom">
                    <span className="muted">
                      {item.quantity} × {formatCurrency(item.unit_price)}
                    </span>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="table-wrap desktop-table-only">
            <table className="users-table">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>SKU</th>
                  <th>Qty</th>
                  <th>Unit Price</th>
                  <th>Line Total</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 ? (
                  <tr>
                    <td colSpan="5" className="table-empty">
                      No line items recorded for this transaction.
                    </td>
                  </tr>
                ) : (
                  items.map((item) => (
                    <tr key={item.id || `${item.product_id}-${item.variant_name || "base"}`}>
                      <td>
                        <strong>
                          {item.product_name}
                          {item.variant_name ? ` (${item.variant_name})` : ""}
                        </strong>
                      </td>
                      <td>
                        <span className="product-sku">{item.sku}</span>
                      </td>
                      <td>{item.quantity}</td>
                      <td>{formatCurrency(item.unit_price)}</td>
                      <td>
                        <strong>{formatCurrency(item.line_total)}</strong>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="txn-summary-footer">
            <div className="txn-summary-line">
              <span>Subtotal</span>
              <span>
                {formatCurrency(
                  transaction.subtotal_amount || transaction.total_amount
                )}
              </span>
            </div>
            <div className="txn-summary-line txn-summary-grand">
              <strong>Total Amount</strong>
              <strong>{formatCurrency(transaction.total_amount)}</strong>
            </div>
          </div>
        </div>

        <div className="receipt-actions txn-detail-actions no-print">
          {onServe && !confirmingServe && (
            <button
              type="button"
              className="btn btn-success txn-back-btn"
              onClick={() => setConfirmingServe(true)}
              disabled={serving}
            >
              {serving ? "Updating..." : "Served"}
            </button>
          )}

          <button
            type="button"
            className="btn btn-primary txn-back-btn"
            onClick={onBack}
            disabled={serving}
          >
            Back
          </button>
        </div>
      </section>

      {onServe && confirmingServe && (
        <div className="serve-confirm-backdrop" role="presentation" onClick={() => setConfirmingServe(false)}>
          <div
            className="modal-card modal-card-sm serve-confirm-card"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="serve-confirm-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <h2 id="serve-confirm-title">Mark as served?</h2>
            </div>
            <p className="muted">
              {formatCustomerName(transaction.customer_name)
                ? `Order for ${formatCustomerName(transaction.customer_name)}`
                : "This order"}{" "}
              will move to Completed.
            </p>
            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setConfirmingServe(false)}
                disabled={serving}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-success"
                onClick={() => {
                  setConfirmingServe(false);
                  onServe();
                }}
                disabled={serving}
              >
                Yes, marked served
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
