import { useCallback, useEffect, useState } from "react";
import {
  downloadSalesReport,
  fetchDashboardSummary,
  fetchProductAnalytics,
  fetchSalesReport,
} from "../api/auth.js";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function toIsoDate(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function getDeltaClass(delta) {
  if (delta > 0) return "stat-value-success";
  if (delta < 0) return "stat-value-danger";
  return "";
}

function formatDeltaPct(pct) {
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct}%`;
}

const OVERVIEW_PERIODS = [
  { id: "daily", label: "Daily", subtitle: "Hourly revenue for today" },
  { id: "weekly", label: "Weekly", subtitle: "Daily revenue over the last 7 days" },
  { id: "monthly", label: "Monthly", subtitle: "Daily revenue over the last 30 days" },
];

/* ── Sales Overview Summary (Daily / Weekly / Monthly) ── */
function SalesOverviewSection() {
  const [summary, setSummary] = useState(null);
  const [period, setPeriod] = useState("weekly");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetchDashboardSummary()
      .then((data) => {
        if (active) setSummary(data);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading && !summary) {
    return null;
  }

  const kpis = summary?.kpis || {};
  const seriesMap = {
    daily: summary?.daily_series || [],
    weekly: summary?.weekly_series || [],
    monthly: summary?.monthly_series || [],
  };
  const series = seriesMap[period] || [];
  const maxBar = Math.max(...series.map((item) => item.total), 1);
  const activeMeta = OVERVIEW_PERIODS.find((p) => p.id === period) || OVERVIEW_PERIODS[1];

  return (
    <>
      <div className="kpi-grid">
        <article className="kpi-card">
          <span className="kpi-label">Daily Sales (Today)</span>
          <strong className="kpi-value">{formatCurrency(kpis.today_sales)}</strong>
          <span className="kpi-meta">{kpis.today_transactions || 0} orders today</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Weekly Sales (7D)</span>
          <strong className="kpi-value">{formatCurrency(kpis.weekly_sales)}</strong>
          <span className="kpi-meta">{kpis.weekly_transactions || 0} orders this week</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Monthly Sales (30D)</span>
          <strong className="kpi-value">{formatCurrency(kpis.monthly_sales)}</strong>
          <span className="kpi-meta">{kpis.monthly_transactions || 0} orders this month</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Annual Sales (12M)</span>
          <strong className="kpi-value">{formatCurrency(kpis.annual_sales)}</strong>
          <span className="kpi-meta">{kpis.annual_transactions || 0} orders this year</span>
        </article>
      </div>

      <section className="panel chart-panel" aria-label="Sales trend chart">
        <div className="panel-header">
          <div>
            <h2>Sales Trend</h2>
            <p className="muted">{activeMeta.subtitle}</p>
          </div>
          <div className="segmented-control" role="group" aria-label="Sales overview period">
            {OVERVIEW_PERIODS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={`seg-btn ${period === item.id ? "is-active" : ""}`}
                onClick={() => setPeriod(item.id)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>

        <div className={`bar-chart ${period === "monthly" || period === "daily" ? "bar-chart-dense" : ""}`}>
          {series.map((point) => {
            const heightPct = point.total > 0 ? Math.max((point.total / maxBar) * 100, 6) : 2;
            return (
              <div
                key={point.date}
                className="bar-col"
                title={`${point.label}: ${formatCurrency(point.total)} (${point.transactions} txns)`}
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
    </>
  );
}

/* ── Sales Report Tab ─────────────────────────────────────── */
function SalesReportTab() {
  const today = new Date();

  const [startDate, setStartDate] = useState(toIsoDate(today));
  const [endDate, setEndDate] = useState(toIsoDate(today));
  const [customCompare, setCustomCompare] = useState(false);
  const [compareStartDate, setCompareStartDate] = useState("");
  const [compareEndDate, setCompareEndDate] = useState("");

  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState("");
  const [error, setError] = useState("");

  const loadReport = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchSalesReport({
        startDate,
        endDate,
        compareStartDate: customCompare ? compareStartDate : undefined,
        compareEndDate: customCompare ? compareEndDate : undefined,
      });
      setReport(data);
    } catch (err) {
      setError(err.message || "Failed to load sales report.");
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, customCompare, compareStartDate, compareEndDate]);

  useEffect(() => {
    loadReport();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadReport();
      }
    }, 5000);
    return () => clearInterval(intervalId);
  }, [loadReport]);

  function applyPreset(daysBack) {
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - (daysBack - 1));
    setStartDate(toIsoDate(start));
    setEndDate(toIsoDate(end));
  }

  async function handleExport(format) {
    setExporting(format);
    setError("");
    try {
      await downloadSalesReport({
        startDate,
        endDate,
        compareStartDate: customCompare ? compareStartDate : undefined,
        compareEndDate: customCompare ? compareEndDate : undefined,
        exportFormat: format,
      });
    } catch (err) {
      setError(err.message || `Failed to export ${format.toUpperCase()} report.`);
    } finally {
      setExporting("");
    }
  }

  const period = report?.period;
  const comp = report?.comparison;

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Sales Report</h2>
          <p className="muted">
            Filter by date range, compare periods, and export to Excel or PDF
          </p>
        </div>
        <div className="topbar-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => handleExport("excel")}
            disabled={loading || Boolean(exporting)}
          >
            {exporting === "excel" ? "Exporting..." : "Export Excel (.xlsx)"}
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => handleExport("pdf")}
            disabled={loading || Boolean(exporting)}
          >
            {exporting === "pdf" ? "Exporting..." : "Export PDF (.pdf)"}
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="report-filters">
        <div className="report-date-group">
          <div className="field">
            <label htmlFor="report-start" className="field-label">
              Start Date
            </label>
            <input
              id="report-start"
              type="date"
              className="input"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <div className="field">
            <label htmlFor="report-end" className="field-label">
              End Date
            </label>
            <input
              id="report-end"
              type="date"
              className="input"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </div>
        </div>

        <div className="report-presets">
          <button type="button" className="btn-mini" onClick={() => applyPreset(1)}>
            Today
          </button>
          <button type="button" className="btn-mini" onClick={() => applyPreset(7)}>
            Last 7 Days
          </button>
          <button type="button" className="btn-mini" onClick={() => applyPreset(30)}>
            Last 30 Days
          </button>
        </div>

        <div className="report-compare-bar">
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={customCompare}
              onChange={(e) => setCustomCompare(e.target.checked)}
            />
            <span>Custom comparison period (default: preceding equal period)</span>
          </label>

          {customCompare && (
            <div className="report-date-group">
              <div className="field">
                <label htmlFor="compare-start" className="field-label">
                  Compare Start
                </label>
                <input
                  id="compare-start"
                  type="date"
                  className="input"
                  value={compareStartDate}
                  onChange={(e) => setCompareStartDate(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="compare-end" className="field-label">
                  Compare End
                </label>
                <input
                  id="compare-end"
                  type="date"
                  className="input"
                  value={compareEndDate}
                  onChange={(e) => setCompareEndDate(e.target.value)}
                />
              </div>
            </div>
          )}
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading && !report ? (
        <div className="loading-state">
          <span className="spinner spinner-lg" aria-hidden="true" />
          <p>Generating sales report...</p>
        </div>
      ) : period && comp ? (
        <>
          <div className="report-period-banner">
            <span>
              Primary: <strong>{period.start_date}</strong> to{" "}
              <strong>{period.end_date}</strong> ({period.days}{" "}
              {period.days === 1 ? "day" : "days"})
            </span>
            <span>
              Comparing against: <strong>{comp.start_date}</strong> to{" "}
              <strong>{comp.end_date}</strong>
            </span>
          </div>

          {/* KPI comparison */}
          <div className="kpi-grid">
            <article className="kpi-card">
              <span className="kpi-label">Total Sales</span>
              <strong className="kpi-value">{formatCurrency(period.total_sales)}</strong>
              <span className={`kpi-meta ${getDeltaClass(comp.sales_delta)}`}>
                vs {formatCurrency(comp.total_sales)} ({formatDeltaPct(comp.sales_delta_pct)})
              </span>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Transactions</span>
              <strong className="kpi-value">{period.transactions_count}</strong>
              <span className={`kpi-meta ${getDeltaClass(comp.transactions_delta)}`}>
                vs {comp.transactions_count} ({formatDeltaPct(comp.transactions_delta_pct)})
              </span>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Units Sold</span>
              <strong className="kpi-value">{period.units_sold}</strong>
              <span className={`kpi-meta ${getDeltaClass(comp.units_delta)}`}>
                vs {comp.units_sold} ({formatDeltaPct(comp.units_delta_pct)})
              </span>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Average Ticket</span>
              <strong className="kpi-value">{formatCurrency(period.average_ticket)}</strong>
              <span className="kpi-meta">vs {formatCurrency(comp.average_ticket)}</span>
            </article>
          </div>

          {/* Payment & daily breakdown */}
          <div className="analytics-two-col">
            <section className="panel">
              <div className="panel-header">
                <div>
                  <h3>Payment Method Breakdown</h3>
                  <p className="muted">Sales grouped by payment type</p>
                </div>
              </div>
              <div className="table-wrap">
                <table className="users-table">
                  <thead>
                    <tr>
                      <th>Method</th>
                      <th>Orders</th>
                      <th>Total Sales</th>
                    </tr>
                  </thead>
                  <tbody>
                    {period.payment_breakdown.length === 0 ? (
                      <tr>
                        <td colSpan="3" className="table-empty">
                          No sales in selected date range.
                        </td>
                      </tr>
                    ) : (
                      period.payment_breakdown.map((pm) => (
                        <tr key={pm.payment_method}>
                          <td><strong>{pm.label}</strong></td>
                          <td>{pm.count}</td>
                          <td><strong>{formatCurrency(pm.total)}</strong></td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div>
                  <h3>Daily Breakdown</h3>
                  <p className="muted">Day-by-day totals in selected range</p>
                </div>
              </div>
              <div className="table-wrap report-daily-scroll">
                <table className="users-table">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Orders</th>
                      <th>Units</th>
                      <th>Sales</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...period.daily_breakdown].reverse().map((day) => (
                      <tr key={day.date}>
                        <td>{day.date}</td>
                        <td>{day.transactions}</td>
                        <td>{day.units_sold}</td>
                        <td><strong>{formatCurrency(day.total_sales)}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </>
      ) : null}
    </section>
  );
}

/* ── Product Analytics Tab ────────────────────────────────── */
function ProductAnalyticsTab() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchProductAnalytics();
      setData(res);
    } catch (err) {
      setError(err.message || "Failed to load product analytics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAnalytics();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadAnalytics();
      }
    }, 5000);
    return () => clearInterval(intervalId);
  }, [loadAnalytics]);

  if (loading && !data) {
    return (
      <div className="loading-state">
        <span className="spinner spinner-lg" aria-hidden="true" />
        <p>Loading product analytics...</p>
      </div>
    );
  }

  const summary = data?.summary || {
    total_units_sold: 0,
    total_revenue: 0,
    total_products: 0,
    products_with_sales: 0,
  };
  const bestSelling = data?.best_selling || [];
  const leastSelling = data?.least_selling || [];
  const allProducts = data?.products || [];
  const maxUnits = Math.max(...bestSelling.map((p) => p.units_sold), 1);

  return (
    <>
      {error && <div className="alert alert-error">{error}</div>}

      {/* Summary KPIs */}
      <div className="kpi-grid">
        <article className="kpi-card">
          <span className="kpi-label">Units Sold (All Time)</span>
          <strong className="kpi-value">{summary.total_units_sold}</strong>
          <span className="kpi-meta">Total units across completed orders</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Total Product Revenue</span>
          <strong className="kpi-value">{formatCurrency(summary.total_revenue)}</strong>
          <span className="kpi-meta">Cumulative item sales</span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Catalog Products</span>
          <strong className="kpi-value">{summary.total_products}</strong>
          <span className="kpi-meta">
            {summary.products_with_sales} with recorded sales
          </span>
        </article>

        <article className="kpi-card">
          <span className="kpi-label">Top Performer</span>
          <strong className="kpi-value">
            {bestSelling[0] ? `${bestSelling[0].units_sold} sold` : "—"}
          </strong>
          <span className="kpi-meta">
            {bestSelling[0] ? bestSelling[0].name : "No sales yet"}
          </span>
        </article>
      </div>

      {/* Best / Least selling side by side */}
      <div className="analytics-two-col">
        <section className="panel" aria-label="Best-selling products">
          <div className="panel-header">
            <div>
              <h3>Best-Selling Products</h3>
              <p className="muted">Highest volume items by units sold</p>
            </div>
          </div>
          {bestSelling.length === 0 ? (
            <p className="muted">No product sales recorded yet.</p>
          ) : (
            <ul className="bestseller-list">
              {bestSelling.map((product, index) => {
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
                        <strong>{product.units_sold} sold</strong>
                        <span>{formatCurrency(product.revenue)}</span>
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
              <h3>Least-Selling Products</h3>
              <p className="muted">Active products with the fewest units sold</p>
            </div>
          </div>
          {leastSelling.length === 0 ? (
            <p className="muted">No active products found.</p>
          ) : (
            <ul className="bestseller-list">
              {leastSelling.map((product, index) => (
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
                      <strong>{product.units_sold} sold</strong>
                      <span>{formatCurrency(product.revenue)}</span>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* Full products table */}
      <section className="panel" aria-label="All products sales breakdown">
        <div className="panel-header">
          <div>
            <h3>Products Sold Breakdown</h3>
            <p className="muted">Complete unit volume and revenue per product</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="users-table">
            <thead>
              <tr>
                <th>Product</th>
                <th>SKU</th>
                <th>Category</th>
                <th>Unit Price</th>
                <th>Units Sold</th>
                <th>Revenue</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {allProducts.length === 0 ? (
                <tr>
                  <td colSpan="7" className="table-empty">
                    No products found.
                  </td>
                </tr>
              ) : (
                allProducts.map((item) => (
                  <tr key={item.id}>
                    <td><strong>{item.name}</strong></td>
                    <td>{item.sku}</td>
                    <td>{item.category}</td>
                    <td>{formatCurrency(item.price)}</td>
                    <td><strong>{item.units_sold}</strong></td>
                    <td><strong>{formatCurrency(item.revenue)}</strong></td>
                    <td>
                      <span
                        className={`tag ${
                          !item.is_active
                            ? "tag-warning"
                            : item.is_available
                              ? "tag-active"
                              : "tag-warning"
                        }`}
                      >
                        {!item.is_active
                          ? "Unavailable"
                          : item.is_available
                            ? "Available"
                            : "Unavailable"}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

/* ── Main Page ────────────────────────────────────────────── */
const TABS = [
  { id: "report", label: "Sales Report" },
  { id: "analytics", label: "Product Analytics" },
];

export default function SalesReportsPage() {
  const [activeTab, setActiveTab] = useState("report");

  return (
    <div className="dashboard-page">
      {/* Tab switcher */}
      <div className="segmented-control" role="tablist" aria-label="Reports sections">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={activeTab === tab.id}
            className={`seg-btn ${activeTab === tab.id ? "is-active" : ""}`}
            onClick={() => setActiveTab(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {activeTab === "report" ? (
        <>
          <SalesOverviewSection />
          <SalesReportTab />
        </>
      ) : (
        <ProductAnalyticsTab />
      )}
    </div>
  );
}
