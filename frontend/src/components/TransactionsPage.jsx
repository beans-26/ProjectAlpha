import { useCallback, useEffect, useState } from "react";
import { fetchTransactionReceipt, fetchTransactions } from "../api/auth.js";
import TransactionDetailsPage from "./TransactionDetailsPage.jsx";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function formatPaymentLabel(txn) {
  if (txn.payment_method_label) return txn.payment_method_label;
  if (txn.payment_method === "qr") return "QR Payment";
  if (txn.payment_method === "cash") return "Cash";
  if (txn.payment_method === "ewallet") return "E-Wallet";
  if (txn.payment_method === "card") return "Card";
  return txn.payment_method || "Cash";
}

export default function TransactionsPage() {
  const [transactions, setTransactions] = useState([]);
  const [summary, setSummary] = useState({ count: 0, total_revenue: 0 });

  const [dateFilter, setDateFilter] = useState("");
  const [paymentFilter, setPaymentFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selectedDetails, setSelectedDetails] = useState(null);
  const [loadingDetailsId, setLoadingDetailsId] = useState(null);

  const loadTransactions = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchTransactions({
        date: dateFilter,
        paymentMethod: paymentFilter,
      });
      setTransactions(data.transactions || []);
      setSummary(data.summary || { count: 0, total_revenue: 0 });
    } catch (err) {
      setError(err.message || "Failed to load transaction history.");
    } finally {
      setLoading(false);
    }
  }, [dateFilter, paymentFilter]);

  useEffect(() => {
    loadTransactions();
  }, [loadTransactions]);

  async function handleOpenDetails(txnId) {
    setLoadingDetailsId(txnId);
    setError("");
    try {
      const details = await fetchTransactionReceipt(txnId);
      setSelectedDetails(details);
    } catch (err) {
      setError(err.message || "Unable to load transaction details.");
    } finally {
      setLoadingDetailsId(null);
    }
  }

  function handleClearFilters() {
    setDateFilter("");
    setPaymentFilter("");
  }

  if (selectedDetails) {
    return (
      <TransactionDetailsPage
        transaction={selectedDetails}
        onBack={() => setSelectedDetails(null)}
      />
    );
  }

  const hasFilters = Boolean(dateFilter || paymentFilter);

  return (
    <div className="dashboard-page">
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2>Transaction History</h2>
            <p className="muted">
              Completed POS orders — filter by date and payment method
            </p>
          </div>
        </div>

        <div className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Completed Transactions</span>
            <strong className="stat-value">{summary.count}</strong>
          </div>
          <div className="stat-card">
            <span className="stat-label">Total Amount</span>
            <strong className="stat-value stat-value-success">
              {formatCurrency(summary.total_revenue)}
            </strong>
          </div>
        </div>

        <div className="product-toolbar txn-filter-toolbar">
          <input
            type="date"
            className="input filter-select"
            value={dateFilter}
            onChange={(e) => setDateFilter(e.target.value)}
            aria-label="Filter by date"
          />

          <select
            className="input filter-select"
            value={paymentFilter}
            onChange={(e) => setPaymentFilter(e.target.value)}
            aria-label="Filter by payment method"
          >
            <option value="">All Payment Methods</option>
            <option value="cash">Cash</option>
            <option value="qr">QR Payment</option>
            <option value="card">Card</option>
            <option value="ewallet">E-Wallet</option>
          </select>

          {hasFilters && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleClearFilters}
            >
              Clear Filters
            </button>
          )}
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <div className="mobile-txn-list">
          {loading ? (
            <p className="muted">Loading completed transactions...</p>
          ) : transactions.length === 0 ? (
            <p className="muted">
              {hasFilters
                ? "No completed transactions match your filters."
                : "No completed transactions found."}
            </p>
          ) : (
            transactions.map((txn) => (
              <div
                key={txn.id}
                className="mobile-txn-card txn-clickable-row"
                onClick={() => handleOpenDetails(txn.id)}
              >
                <div className="mobile-txn-top">
                  <strong className="receipt-ref">{txn.reference}</strong>
                  <strong>{formatCurrency(txn.total_amount)}</strong>
                </div>
                <div className="mobile-txn-bottom">
                  <span className="muted">
                    {txn.cashier_display} · {formatPaymentLabel(txn)} ·{" "}
                    {txn.items_count} {txn.items_count === 1 ? "item" : "items"} ·{" "}
                    {new Date(txn.created_at).toLocaleString([], {
                      month: "numeric",
                      day: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                  </span>
                  <button
                    type="button"
                    className="btn-mini"
                    disabled={loadingDetailsId === txn.id}
                    onClick={(e) => {
                      e.stopPropagation();
                      handleOpenDetails(txn.id);
                    }}
                  >
                    {loadingDetailsId === txn.id ? "Loading..." : "View Details"}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="table-wrap desktop-table-only">
          <table className="users-table">
            <thead>
              <tr>
                <th>Transaction #</th>
                <th>Cashier</th>
                <th>Payment Method</th>
                <th>Items</th>
                <th>Date &amp; Time</th>
                <th>Status</th>
                <th>Total</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan="8" className="table-empty">
                    Loading completed transactions...
                  </td>
                </tr>
              ) : transactions.length === 0 ? (
                <tr>
                  <td colSpan="8" className="table-empty">
                    {hasFilters
                      ? "No completed transactions match your filters."
                      : "No completed transactions found."}
                  </td>
                </tr>
              ) : (
                transactions.map((txn) => (
                  <tr
                    key={txn.id}
                    className="txn-clickable-row"
                    onClick={() => handleOpenDetails(txn.id)}
                  >
                    <td>
                      <strong className="receipt-ref">{txn.reference}</strong>
                    </td>
                    <td>{txn.cashier_display}</td>
                    <td>{formatPaymentLabel(txn)}</td>
                    <td>{txn.items_count}</td>
                    <td>{new Date(txn.created_at).toLocaleString()}</td>
                    <td>
                      <span className="tag tag-active">{txn.status}</span>
                    </td>
                    <td>
                      <strong>{formatCurrency(txn.total_amount)}</strong>
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        className="btn-mini"
                        disabled={loadingDetailsId === txn.id}
                        onClick={() => handleOpenDetails(txn.id)}
                      >
                        {loadingDetailsId === txn.id ? "Loading..." : "View Details"}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
