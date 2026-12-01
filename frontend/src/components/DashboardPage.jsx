import { SkeletonDashboard } from "./Skeleton.jsx";
import { useCallback, useEffect, useState } from "react";
import { fetchDashboardSummary } from "../api/auth.js";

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
  const leastSellers = data?.least_selling_products || [];
  const maxUnits = Math.max(...bestSellers.map((item) => item.units_sold), 1);

  return (
    <div className="dashboard-page">
      <div className="kpi-grid kpi-grid-featured">
        <article className="kpi-card kpi-card-featured">
          <div className="kpi-featured-top">
            <span className="kpi-featured-badge">Today&apos;s Sales</span>
            <span className="kpi-featured-orders">
              {kpis.today_transactions || 0}{" "}
              {(kpis.today_transactions || 0) === 1 ? "order" : "orders"} today
            </span>
          </div>
          <strong className="kpi-value kpi-value-featured">
            {formatCurrency(kpis.today_sales)}
          </strong>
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

      <div className="analytics-two-col">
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

        <section className="panel" aria-label="Least-selling products">
          <div className="panel-header">
            <div>
              <h2>Least-Selling Products</h2>
              <p className="muted">Active products with the fewest units sold</p>
            </div>
          </div>

          {leastSellers.length === 0 ? (
            <p className="muted">No active products found.</p>
          ) : (
            <ul className="bestseller-list">
              {leastSellers.map((product, index) => (
                <li key={product.id} className="bestseller-item">
                  <div className="bestseller-top">
                    <div>
                      <span className="rank-badge rank-badge-warn">
                        Low #{index + 1}
                      </span>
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
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
