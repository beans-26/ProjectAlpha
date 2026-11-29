import { useEffect, useState } from "react";
import { fetchDashboardSummary, fetchProducts } from "../api/auth.js";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(Number(value || 0));
}

export function TransactionsView() {
  const [transactions, setTransactions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchDashboardSummary()
      .then((res) => setTransactions(res.recent_transactions || []))
      .catch((err) => setError(err.message || "Failed to load transactions."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>All Recent Transactions</h2>
          <p className="muted">POS checkout activity log</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="table-wrap">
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
            {loading ? (
              <tr>
                <td colSpan="7" className="table-empty">
                  Loading transactions...
                </td>
              </tr>
            ) : transactions.length === 0 ? (
              <tr>
                <td colSpan="7" className="table-empty">
                  No transactions found.
                </td>
              </tr>
            ) : (
              transactions.map((txn) => (
                <tr key={txn.id}>
                  <td><strong>{txn.reference}</strong></td>
                  <td>{txn.cashier_display}</td>
                  <td className="capitalize">{txn.payment_method}</td>
                  <td>{txn.items_count}</td>
                  <td>{new Date(txn.created_at).toLocaleString()}</td>
                  <td>
                    <span className={`tag ${txn.status === "completed" ? "tag-active" : "tag-disabled"}`}>
                      {txn.status}
                    </span>
                  </td>
                  <td><strong>{formatCurrency(txn.total_amount)}</strong></td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ProductsView() {
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchProducts()
      .then((res) => setProducts(res || []))
      .catch((err) => setError(err.message || "Failed to load products."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Product Catalog &amp; Performance</h2>
          <p className="muted">Inventory and cumulative sales per product</p>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="table-wrap">
        <table className="users-table">
          <thead>
            <tr>
              <th>Product</th>
              <th>SKU</th>
              <th>Category</th>
              <th>Price</th>
              <th>Stock</th>
              <th>Units Sold</th>
              <th>Revenue</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan="7" className="table-empty">
                  Loading products...
                </td>
              </tr>
            ) : products.length === 0 ? (
              <tr>
                <td colSpan="7" className="table-empty">
                  No products found.
                </td>
              </tr>
            ) : (
              products.map((item) => (
                <tr key={item.id}>
                  <td><strong>{item.name}</strong></td>
                  <td>{item.sku}</td>
                  <td>{item.category}</td>
                  <td>{formatCurrency(item.price)}</td>
                  <td>{item.stock}</td>
                  <td>{item.units_sold}</td>
                  <td><strong>{formatCurrency(item.revenue)}</strong></td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
