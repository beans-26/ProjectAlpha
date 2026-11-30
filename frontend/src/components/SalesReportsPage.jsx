import { SkeletonDashboard } from "./Skeleton.jsx";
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
  { id: "daily", label: "Daily", subtitle: "Today (hourly)" },
  { id: "weekly", label: "Weekly", subtitle: "Last 7 days" },
  { id: "monthly", label: "Monthly", subtitle: "Last 30 days" },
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
    return <SkeletonDashboard label="Loading sales overview" />;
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
      });
      setReport(data);
    } catch (err) {
      setError(err.message || "Failed to load sales report.");
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate]);

  useEffect(() => {
    loadReport();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadReport();
      }
    }, 30000);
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
        exportFormat: format,
      });
    } catch (err) {
      setError(err.message || `Failed to export ${format.toUpperCase()} report.`);
    } finally {
      setExporting("");
    }
  }

  const period = report?.period;

  return (
    <section className="panel">
      <div className="products-panel-header">
        <div className="products-panel-top">
          <h2>Sales Report</h2>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => handleExport("pdf")}
            disabled={loading || Boolean(exporting)}
          >
            {exporting === "pdf" ? "Downloading..." : "Download PDF"}
          </button>
        </div>
        <p className="muted">
          Filter by date range and download PDF report
        </p>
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
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      {loading && !report ? (
        <SkeletonDashboard label="Generating sales report" />
      ) : period ? (
        <>
          <div className="report-period-banner">
            <span>
              Period: <strong>{period.start_date}</strong> to{" "}
              <strong>{period.end_date}</strong> ({period.days}{" "}
              {period.days === 1 ? "day" : "days"})
            </span>
          </div>

          <div className="kpi-grid">
            <article className="kpi-card">
              <span className="kpi-label">Total Sales</span>
              <strong className="kpi-value">{formatCurrency(period.total_sales)}</strong>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Transactions</span>
              <strong className="kpi-value">{period.transactions_count}</strong>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Units Sold</span>
              <strong className="kpi-value">{period.units_sold}</strong>
            </article>

            <article className="kpi-card">
              <span className="kpi-label">Average Ticket</span>
              <strong className="kpi-value">{formatCurrency(period.average_ticket)}</strong>
            </article>
          </div>

          {/* Daily breakdown */}
          <section className="panel">
            <div className="panel-header">
              <div>
                <h3>Daily Breakdown</h3>
                <p className="muted">Day-by-day totals in selected range</p>
              </div>
            </div>
            <div className="table-wrap report-daily-scroll">
              <table className="users-table stack-table">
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
                      <td data-label="Date"><strong>{day.date}</strong></td>
                      <td data-label="Orders">{day.transactions}</td>
                      <td data-label="Units">{day.units_sold}</td>
                      <td data-label="Sales">
                        <strong className="txn-amount">{formatCurrency(day.total_sales)}</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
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
    }, 30000);
    return () => clearInterval(intervalId);
  }, [loadAnalytics]);

  if (loading && !data) {
    return (
      <SkeletonDashboard label="Loading product analytics" />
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
