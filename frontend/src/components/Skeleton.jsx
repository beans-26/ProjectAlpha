// Placeholder shapes shown while a page's data loads. Each one mirrors the
// layout of the content it stands in for, so nothing jumps when data arrives.

function Bar({ width = "100%", height = 14, className = "" }) {
  return <span className={`skel ${className}`} style={{ width, height }} aria-hidden="true" />;
}

/** Product cards (Orders and Products pages): photo, name, price, button. */
export function SkeletonProductGrid({ count = 6, gridClassName = "pos-product-grid" }) {
  return (
    <div className={gridClassName} role="status" aria-label="Loading products">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="pos-product-card skel-card">
          <span className="skel skel-media" aria-hidden="true" />
          <div className="pos-product-body">
            <Bar width="70%" height={16} />
            <Bar width="40%" height={16} />
            <Bar height={44} className="skel-btn" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** Stacked list rows (queue, transactions, users): two lines + action. */
export function SkeletonList({ count = 4, label = "Loading" }) {
  return (
    <div className="skel-list" role="status" aria-label={label}>
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skel-row">
          <div className="skel-row-top">
            <Bar width="35%" height={18} />
            <Bar width="22%" height={18} />
          </div>
          <Bar width="80%" height={12} />
          <Bar width="55%" height={12} />
        </div>
      ))}
    </div>
  );
}

/** KPI / stat tiles row. */
export function SkeletonStats({ count = 4 }) {
  return (
    <div className="skel-stats" aria-hidden="true">
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="kpi-card">
          <Bar width="55%" height={12} />
          <Bar width="70%" height={26} />
          <Bar width="40%" height={10} />
        </div>
      ))}
    </div>
  );
}

/** Dashboard / reports page: stat tiles, then a chart panel and a list panel. */
export function SkeletonDashboard({ label = "Loading dashboard" }) {
  return (
    <div className="dashboard-page" role="status" aria-label={label}>
      <SkeletonStats />
      <section className="panel">
        <Bar width="30%" height={18} />
        <span className="skel skel-chart" aria-hidden="true" />
      </section>
      <section className="panel">
        <Bar width="30%" height={18} />
        <SkeletonList count={3} label={label} />
      </section>
    </div>
  );
}
