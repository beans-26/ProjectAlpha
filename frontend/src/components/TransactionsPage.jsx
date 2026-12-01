import { useCallback, useEffect, useState } from "react";
import { downloadTransactionsPdf, fetchTransactionReceipt, fetchTransactions } from "../api/auth.js";
import { SkeletonList } from "./Skeleton.jsx";
import TransactionDetailsPage from "./TransactionDetailsPage.jsx";

const PAGE_SIZE = 5;

function formatCustomerName(txn) {
  const name = (txn?.customer_name || "").trim();
  if (!name) return "Walk-in";
  return name.replace(/(^|\s)([a-z])/g, (_, space, ch) => `${space}${ch.toUpperCase()}`);
}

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

  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState("");

  const [selectedDetails, setSelectedDetails] = useState(null);
  const [loadingDetailsId, setLoadingDetailsId] = useState(null);

  const loadTransactions = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchTransactions({
        date: dateFilter,
        limit: PAGE_SIZE,
      });
      setTransactions(data.transactions || []);
      setSummary(data.summary || { count: 0, total_revenue: 0 });
      setHasMore(Boolean(data.has_more));
    } catch (err) {
      setError(err.message || "Failed to load transaction history.");
    } finally {
      setLoading(false);
    }
  }, [dateFilter]);

  useEffect(() => {
    loadTransactions();
  }, [loadTransactions]);

  async function handleLoadMore() {
    setLoadingMore(true);
    setError("");
    try {
      const data = await fetchTransactions({
        date: dateFilter,
        limit: PAGE_SIZE,
        offset: transactions.length,
      });
      setTransactions((prev) => [...prev, ...(data.transactions || [])]);
      setHasMore(Boolean(data.has_more));
    } catch (err) {
      setError(err.message || "Failed to load more transactions.");
    } finally {
      setLoadingMore(false);
    }
  }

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

  async function handleDownloadPdf() {
    setExporting(true);
    setError("");
    try {
      await downloadTransactionsPdf({ date: dateFilter });
    } catch (err) {
      setError(err.message || "Failed to download the PDF.");
    } finally {
      setExporting(false);
    }
  }

  function handleClearFilters() {
    setDateFilter("");
  }

  if (selectedDetails) {
    return (
      <TransactionDetailsPage
        transaction={selectedDetails}
        onBack={() => setSelectedDetails(null)}
      />
    );
  }

  const hasFilters = Boolean(dateFilter);

  return (
    <div className="dashboard-page">
      <section className="panel">
        <div className="txn-panel-header">
          <div className="txn-panel-top">
            <h2>Transaction History</h2>
            <div className="txn-header-actions txn-header-right">
              <div
                className={`txn-date-icon-btn ${dateFilter ? "is-active" : ""}`}
                title={dateFilter ? `Filtered: ${dateFilter}` : "Filter by date"}
              >
                <svg
                  viewBox="0 0 24 24"
                  width="18"
                  height="18"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
                  <line x1="16" y1="2" x2="16" y2="6" />
                  <line x1="8" y1="2" x2="8" y2="6" />
                  <line x1="3" y1="10" x2="21" y2="10" />
                </svg>
                <input
                  type="date"
                  className="txn-date-overlay-input"
                  value={dateFilter}
                  onChange={(e) => setDateFilter(e.target.value)}
                  onClick={(e) => {
                    try {
                      e.currentTarget.showPicker?.();
                    } catch {
                      // Fallback to native input behavior
                    }
                  }}
                  aria-label="Filter by date"
                />
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm txn-pdf-btn"
                onClick={handleDownloadPdf}
                disabled={exporting || loading}
              >
                {exporting ? "Downloading..." : "Download PDF"}
              </button>

            </div>
          </div>

          <div className="txn-panel-subrow">
            <p className="muted">
              {dateFilter
                ? `Showing orders for ${dateFilter}`
                : "Completed POS orders — filter by date and payment method"}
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

        {error && <div className="alert alert-error">{error}</div>}

        <div className="mobile-txn-list txn-history-list">
          {loading ? (
            <SkeletonList count={5} label="Loading transactions" />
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
                className="mobile-txn-card txn-compact-card txn-clickable-row"
                onClick={() => handleOpenDetails(txn.id)}
              >
                <div className="mobile-txn-top">
                  <strong className="txn-customer-name">{formatCustomerName(txn)}</strong>
                  <strong className="txn-amount">{formatCurrency(txn.total_amount)}</strong>
                </div>
                <div className="mobile-txn-bottom">
                  <span className="muted">
                    {txn.cashier_display} · {formatPaymentLabel(txn)} ·{" "}
                    {txn.items_count} {txn.items_count === 1 ? "item" : "items"} ·{" "}
                    {new Date(txn.created_at).toLocaleString("en-PH", {
                      timeZone: "Asia/Manila",
                      month: "numeric",
                      day: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                      hour12: true,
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
          <table className="users-table txn-history-table">
            <thead>
              <tr>
                <th>Customer</th>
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
                  <td colSpan="8">
                    <SkeletonList count={5} label="Loading transactions" />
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
                      <strong className="txn-customer-name">{formatCustomerName(txn)}</strong>
                    </td>
                    <td>{txn.cashier_display}</td>
                    <td>{formatPaymentLabel(txn)}</td>
                    <td>{txn.items_count}</td>
                    <td>
                      {new Date(txn.created_at).toLocaleString("en-PH", {
                        timeZone: "Asia/Manila",
                      })}
                    </td>
                    <td>
                      <span className="tag tag-active">{txn.status}</span>
                    </td>
                    <td>
                      <strong className="txn-amount">{formatCurrency(txn.total_amount)}</strong>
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

        {!loading && hasMore && (
          <button
            type="button"
            className="btn btn-secondary txn-load-more"
            onClick={handleLoadMore}
            disabled={loadingMore}
          >
            {loadingMore ? "Loading..." : "Show more"}
          </button>
        )}
      </section>
    </div>
  );
}
