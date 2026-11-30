function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function formatPaymentLabel(receipt) {
  if (receipt.payment_method_label) return receipt.payment_method_label;
  if (receipt.payment_method === "qr") return "QR Payment";
  if (receipt.payment_method === "cash") return "Cash";
  return receipt.payment_method || "Cash";
}

export default function ReceiptPage({
  receipt,
  onNewOrder,
  onCheckQueue,
  actionLabel = "New Order",
  queueLabel = "Check Queue",
  title = "Payment Confirmed",
}) {
  if (!receipt) return null;

  const items = receipt.items || [];
  const totalQuantity = items.reduce((sum, item) => sum + Number(item.quantity || 0), 0);

  return (
    <div className="receipt-shell">
      <section className="panel receipt-card" aria-label="Order receipt">
        <div className="receipt-header">
          <div className="receipt-badge">Paid</div>
          <h2>Hotdog ni Besh</h2>
          <p className="muted">{title}</p>
        </div>

        <div className="receipt-meta-grid">
          <div className="receipt-meta-row">
            <span>Transaction Number</span>
            <strong className="receipt-ref">{receipt.reference}</strong>
          </div>
          <div className="receipt-meta-row">
            <span>Date &amp; Time</span>
            <strong>
              {new Date(receipt.created_at).toLocaleString("en-PH", {
                timeZone: "Asia/Manila",
              })}
            </strong>
          </div>
          <div className="receipt-meta-row">
            <span>Payment Method</span>
            <strong>{formatPaymentLabel(receipt)}</strong>
          </div>
          <div className="receipt-meta-row">
            <span>Cashier</span>
            <strong>{receipt.cashier_display || "POS Register"}</strong>
          </div>
          {receipt.customer_name && (
            <div className="receipt-meta-row">
              <span>Customer</span>
              <strong>{receipt.customer_name}</strong>
            </div>
          )}
        </div>

        <div className="receipt-divider" />

        <div className="receipt-items-section">
          <div className="receipt-items-head">
            <span>Purchased Products ({totalQuantity})</span>
            <span>Amount</span>
          </div>
          <ul className="receipt-items-list">
            {items.map((item) => (
              <li
                key={item.id || `${item.product_id}-${item.variant_name || "base"}`}
                className="receipt-item-row"
              >
                <div className="receipt-item-info">
                  <strong>
                    {item.product_name}
                    {item.variant_name ? ` (${item.variant_name})` : ""}
                  </strong>
                  <span>
                    {item.quantity} × {formatCurrency(item.unit_price)}
                  </span>
                </div>
                <strong className="receipt-item-total">
                  {formatCurrency(item.line_total)}
                </strong>
              </li>
            ))}
          </ul>
        </div>

        <div className="receipt-divider" />

        <div className="receipt-totals">
          <div className="receipt-total-row">
            <span>Subtotal</span>
            <span>{formatCurrency(receipt.subtotal_amount || receipt.total_amount)}</span>
          </div>
          <div className="receipt-total-row receipt-grand-total">
            <strong>Total Amount</strong>
            <strong>{formatCurrency(receipt.total_amount)}</strong>
          </div>
          {receipt.amount_tendered !== null && receipt.amount_tendered !== undefined && (
            <div className="receipt-total-row">
              <span>Amount Tendered</span>
              <span>{formatCurrency(receipt.amount_tendered)}</span>
            </div>
          )}
          {receipt.payment_method === "cash" && (
            <div className="receipt-total-row">
              <span>Change</span>
              <strong>{formatCurrency(receipt.change_amount)}</strong>
            </div>
          )}
        </div>

        {(onNewOrder || onCheckQueue) && (
          <div className="receipt-actions no-print">
            {onCheckQueue && (
              <button type="button" className="btn btn-secondary" onClick={onCheckQueue}>
                {queueLabel}
              </button>
            )}
            {onNewOrder && (
              <button type="button" className="btn btn-primary" onClick={onNewOrder}>
                {actionLabel}
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
