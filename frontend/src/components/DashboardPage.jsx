import { SkeletonDashboard } from "./Skeleton.jsx";
import TxnRef from "./TxnRef.jsx";
import { useCallback, useEffect, useState } from "react";
import { fetchDashboardSummary, fetchTransactions } from "../api/auth.js";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [period, setPeriod] = useState("weekly");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const payload = await fetchDashboardSummary();
      setData(payload);
    } catch (err) {
      setError(err.message || "Unable to load dashboard metrics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadSummary();
      }
    }, 30000);
    return () => clearInterval(intervalId);
  }, [loadSummary]);

  const [moreRecent, setMoreRecent] = useState([]);
  const [recentHasMore, setRecentHasMore] = useState(null);
  const [loadingMoreRecent, setLoadingMoreRecent] = useState(false);
  const [visibleRecent, setVisibleRecent] = useState(3);
  if (loading && !data) {
    return (
      <SkeletonDashboard label="Loading sales dashboard" />
    );
  }

  if (error && !data) {
    return (
      <div className="panel">
        <div className="alert alert-error">{error}</div>
        <button type="button" className="btn btn-secondary" onClick={loadSummary}>
          Retry
        </button>
      </div>
    );
  }

  const kpis = data?.kpis || {};
  const series =
    period === "weekly" ? data?.weekly_series || [] : data?.monthly_series || [];
  const maxBar = Math.max(...series.map((item) => item.total), 1);
  const bestSellers = data?.best_selling_products || [];
  const maxUnits = Math.max(...bestSellers.map((item) => item.units_sold), 1);
  const recentTransactions = data?.recent_transactions || [];
  const allRecent = [...recentTransactions, ...moreRecent];
  const shownRecent = allRecent.slice(0, visibleRecent);
  const serverHasMore = recentHasMore ?? recentTransactions.length >= 10;
  const canShowMore = visibleRecent < allRecent.length || serverHasMore;

  async function handleShowMoreRecent() {
    if (visibleRecent < allRecent.length) {
      setVisibleRecent((n) => n + 3);
      return;
    }
    setLoadingMoreRecent(true);
    try {
      const page = await fetchTransactions({ limit: 3, offset: allRecent.length });
      setMoreRecent((prev) => [...prev, ...(page.transactions || [])]);
      setRecentHasMore(Boolean(page.has_more));
      setVisibleRecent((n) => n + 3);
    } catch {
      // Keep what is on screen; the button stays available to retry.
    } finally {
      setLoadingMoreRecent(false);
    }
  }

  return (
    <div className="dashboard-page">
      <div className="kpi-grid">
        <article className="kpi-card">
          <span className="kpi-label">Today&apos;s Sales</span>
          <strong className="kpi-value">{formatCurrency(kpis.today_sales)}</strong>
          <span className="kpi-meta">
            {kpis.today_transactions || 0} completed orders today
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Total Transactions</span>
          <strong className="kpi-value">{kpis.total_transactions || 0}</strong>
          <span className="kpi-meta">
            Avg ticket {formatCurrency(kpis.average_ticket)}
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Weekly Sales (7D)</span>
          <strong className="kpi-value">{formatCurrency(kpis.weekly_sales)}</strong>
          <span className="kpi-meta">
            {kpis.weekly_transactions || 0} transactions this week
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Monthly Sales (30D)</span>
          <strong className="kpi-value">{formatCurrency(kpis.monthly_sales)}</strong>
          <span className="kpi-meta">
            {kpis.monthly_transactions || 0} transactions this month
          </span>
        </article>
      </div>

      <div className="dashboard-grid">
        <section className="panel chart-panel" aria-label="Weekly and monthly sales">
          <div className="panel-header">
            <div>
              <h2>Weekly &amp; Monthly Sales</h2>
              <p className="muted">
                {period === "weekly"
                  ? "Daily revenue over the last 7 days"
                  : "Daily revenue over the last 30 days"}
              </p>
            </div>

            <div className="segmented-control" role="group" aria-label="Sales period">
              <button
                type="button"
                className={`seg-btn ${period === "weekly" ? "is-active" : ""}`}
                onClick={() => setPeriod("weekly")}
              >
                Weekly
              </button>
              <button
                type="button"
                className={`seg-btn ${period === "monthly" ? "is-active" : ""}`}
                onClick={() => setPeriod("monthly")}
              >
                Monthly
              </button>
            </div>
          </div>

          <div
            className={`bar-chart ${period === "monthly" ? "bar-chart-dense" : ""}`}
          >
            {series.map((point) => {
              const heightPct = point.total > 0 ? Math.max((point.total / maxBar) * 100, 6) : 2;
              return (
                <div
                  key={point.date}
                  className="bar-col"
                  title={`${point.date}: ${formatCurrency(point.total)} (${point.transactions} txns)`}
                >
                  <div className="bar-track">
                    <div
                      className={`bar-fill ${point.total === 0 ? "is-empty" : ""}`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                  <span className="bar-label">{point.label}</span>
                </div>
              );
            })}
          </div>
        </section>

        <section className="panel" aria-label="Best-selling products">
          <div className="panel-header">
            <div>
              <h2>Best-Selling Products</h2>
              <p className="muted">Top items by units sold</p>
            </div>
          </div>

          {bestSellers.length === 0 ? (
            <p className="muted">No product sales recorded yet.</p>
          ) : (
            <ul className="bestseller-list">
              {bestSellers.map((product, index) => {
                const widthPct = Math.round((product.units_sold / maxUnits) * 100);
                return (
                  <li key={product.id} className="bestseller-item">
                    <div className="bestseller-top">
                      <div>
                        <span className="rank-badge">#{index + 1}</span>
                        <strong>{product.name}</strong>
                        <span className="bestseller-sku">
                          {product.sku} · {product.category}
                        </span>
                      </div>
                      <div className="bestseller-metrics">
                        <strong>{formatCurrency(product.revenue)}</strong>
                        <span>{product.units_sold} sold</span>
                      </div>
                    </div>
                    <div className="progress-track">
                      <div
                        className="progress-fill"
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <section className="panel" aria-label="Recent transactions">
        <div className="panel-header">
          <div>
            <h2>Recent Transactions</h2>
            <p className="muted">Latest completed and refunded POS orders</p>
          </div>
        </div>

        <div className="mobile-txn-list">
          {allRecent.length === 0 ? (
            <p className="muted">No transactions recorded yet.</p>
          ) : (
            shownRecent.map((txn) => (
              <div key={txn.id} className="mobile-txn-card">
                <div className="mobile-txn-top">
                  <TxnRef reference={txn.reference} />
                  <strong>{formatCurrency(txn.total_amount)}</strong>
                </div>
                <div className="mobile-txn-bottom">
                  <span className="muted">
                    {txn.cashier_display} ·{" "}
                    <span className="capitalize">{txn.payment_method}</span> ·{" "}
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
                </div>
                <div className="mobile-txn-status">
                  <span
                    className={`tag ${
                      txn.status === "completed" ? "tag-active" : "tag-warning"
                    }`}
                  >
                    {txn.status === "completed" ? "Completed" : txn.status}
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
                <th>Reference</th>
                <th>Cashier</th>
                <th>Payment</th>
                <th>Items</th>
                <th>Date</th>
                <th>Status</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {allRecent.length === 0 ? (
                <tr>
                  <td colSpan="7" className="table-empty">
                    No transactions recorded yet.
                  </td>
                </tr>
              ) : (
                shownRecent.map((txn) => (
                  <tr key={txn.id}>
                    <td>
                      <TxnRef reference={txn.reference} />
                    </td>
                    <td>{txn.cashier_display}</td>
                    <td className="capitalize">{txn.payment_method}</td>
                    <td>{txn.items_count}</td>
                    <td>
                      {new Date(txn.created_at).toLocaleString("en-PH", {
                        timeZone: "Asia/Manila",
                      })}
                    </td>
                    <td>
                      <span
                        className={`tag ${
                          txn.status === "completed" ? "tag-active" : "tag-warning"
                        }`}
                      >
                        {txn.status}
                      </span>
                    </td>
                    <td>
                      <strong>{formatCurrency(txn.total_amount)}</strong>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {canShowMore && (
          <button
            type="button"
            className="btn btn-secondary txn-load-more"
            onClick={handleShowMoreRecent}
            disabled={loadingMoreRecent}
          >
            {loadingMoreRecent ? "Loading..." : "Show more"}
          </button>
        )}
      </section>
    </div>
  );
}
