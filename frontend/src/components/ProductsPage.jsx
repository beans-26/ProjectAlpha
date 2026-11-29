import { useCallback, useEffect, useState } from "react";
import { fetchProducts, updateProduct } from "../api/auth.js";
import ProductFormModal from "./ProductFormModal.jsx";

function formatCurrency(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "PHP",
  }).format(Number(value || 0));
}

function getStatusMeta(product) {
  // Deactivated products are now treated as Unavailable
  if (!product.is_active) {
    return { label: "Unavailable", tagClass: "tag-warning", state: "unavailable" };
  }
  if (product.is_available) {
    return { label: "Available", tagClass: "tag-active", state: "available" };
  }
  return { label: "Unavailable", tagClass: "tag-warning", state: "unavailable" };
}

function computeStats(items) {
  return {
    total: items.length,
    available: items.filter((p) => p.is_active && p.is_available).length,
    unavailable: items.filter((p) => !p.is_active || !p.is_available).length,
  };
}

function ProductPlaceholderIcon() {
  return (
    <div className="product-card-placeholder" aria-hidden="true">
      <svg
        viewBox="0 0 24 24"
        width="32"
        height="32"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
        <polyline points="3.27 6.96 12 12.01 20.73 6.96" />
        <line x1="12" y1="22.08" x2="12" y2="12" />
      </svg>
    </div>
  );
}

export default function ProductsPage({ user }) {
  const isAdmin = user?.role === "admin";

  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [catalogStats, setCatalogStats] = useState({
    total: 0,
    available: 0,
    unavailable: 0,
  });

  const [statusFilter, setStatusFilter] = useState("");
  const [viewMode, setViewMode] = useState("grid");

  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState({ type: "", text: "" });

  const [modalOpen, setModalOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState(null);

  const loadProducts = useCallback(async () => {
    setLoading(true);
    try {
      const hasFilters = Boolean(statusFilter);
      const data = await fetchProducts({
        show: statusFilter,
      });
      setProducts(data.products || []);
      setCategories(data.categories || []);

      if (!hasFilters) {
        setCatalogStats(computeStats(data.products || []));
      } else {
        const allData = await fetchProducts();
        setCatalogStats(computeStats(allData.products || []));
      }
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Failed to load products.",
      });
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    loadProducts();
  }, [loadProducts]);

  function openAddModal() {
    setEditingProduct(null);
    setModalOpen(true);
  }

  function openEditModal(product) {
    setEditingProduct(product);
    setModalOpen(true);
  }

  async function handleSaved(savedProduct, wasEditing) {
    setModalOpen(false);
    setEditingProduct(null);
    setNotice({
      type: "info",
      text: wasEditing
        ? `Updated "${savedProduct.name}".`
        : `Added "${savedProduct.name}" to the catalog.`,
    });
    await loadProducts();
  }

  async function handleToggleAvailability(product) {
    setBusyId(product.id);
    setNotice({ type: "", text: "" });
    try {
      const nextAvailable = !product.is_available;
      const payload = nextAvailable
        ? { is_available: true, is_active: true }
        : { is_available: false };
      const updated = await updateProduct(product.id, payload);
      setProducts((prev) =>
        prev.map((p) => (p.id === product.id ? { ...p, ...updated } : p))
      );
      setNotice({
        type: "info",
        text: `"${product.name}" marked as ${nextAvailable ? "Available" : "Unavailable"}.`,
      });
      await loadProducts();
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Could not update availability.",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleSetActive(product, nextActive) {
    setBusyId(product.id);
    setNotice({ type: "", text: "" });
    try {
      await updateProduct(product.id, { is_active: nextActive, is_available: nextActive });
      setNotice({
        type: "info",
        text: `"${product.name}" marked as ${nextActive ? "Available" : "Unavailable"}.`,
      });
      await loadProducts();
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Could not update product status.",
      });
    } finally {
      setBusyId(null);
    }
  }

  function handleClearFilters() {
    setStatusFilter("");
  }

  const hasActiveFilters = Boolean(statusFilter);

  return (
    <div className="dashboard-page">
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2>Product Catalog</h2>
            <p className="muted">
              Browse products, filter by status, and manage availability
            </p>
          </div>
          <div className="topbar-actions">
            <div className="segmented-control" role="group" aria-label="Product layout view">
              <button
                type="button"
                className={`seg-btn ${viewMode === "grid" ? "is-active" : ""}`}
                onClick={() => setViewMode("grid")}
              >
                Grid
              </button>
              <button
                type="button"
                className={`seg-btn ${viewMode === "table" ? "is-active" : ""}`}
                onClick={() => setViewMode("table")}
              >
                Table
              </button>
            </div>
            {isAdmin && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={openAddModal}
              >
                + Add Product
              </button>
            )}
          </div>
        </div>

        <div className="product-stats-grid">
          <div className="stat-card">
            <span className="stat-label">Total Products</span>
            <strong className="stat-value">{catalogStats.total}</strong>
          </div>
          <div className="stat-card">
            <span className="stat-label">Available</span>
            <strong className="stat-value stat-value-success">
              {catalogStats.available}
            </strong>
          </div>
          <div className="stat-card">
            <span className="stat-label">Unavailable</span>
            <strong className="stat-value stat-value-warning">
              {catalogStats.unavailable}
            </strong>
          </div>
        </div>

        <div className="product-toolbar">
          <select
            className="input filter-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by availability"
          >
            <option value="">All Statuses</option>
            <option value="available">Available</option>
            <option value="unavailable">Unavailable</option>
          </select>

          {hasActiveFilters && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleClearFilters}
            >
              Clear Filters
            </button>
          )}
        </div>

        {notice.text && (
          <div
            className={`alert ${
              notice.type === "error" ? "alert-error" : "alert-info"
            }`}
            role="status"
          >
            {notice.text}
          </div>
        )}

        {loading ? (
          <div className="loading-state">
            <span className="spinner spinner-lg" aria-hidden="true" />
            <p>Loading products...</p>
          </div>
        ) : products.length === 0 ? (
          <div className="empty-catalog">
            <p className="muted">
              {hasActiveFilters
                ? "No products match the selected status filter."
                : "No products in the catalog yet."}
            </p>
            {hasActiveFilters ? (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleClearFilters}
              >
                Reset Filters
              </button>
            ) : (
              isAdmin && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={openAddModal}
                >
                  + Add First Product
                </button>
              )
            )}
          </div>
        ) : viewMode === "grid" ? (
          <div className="product-grid">
            {products.map((item) => {
              const statusMeta = getStatusMeta(item);
              const isBusy = busyId === item.id;
              return (
                <article
                  key={item.id}
                  className={`product-card ${!item.is_active ? "is-deactivated" : ""}`}
                >
                  <div className="product-card-media">
                    {item.image_url ? (
                      <img
                        src={item.image_url}
                        alt={item.name}
                        className="product-card-img"
                      />
                    ) : (
                      <ProductPlaceholderIcon />
                    )}
                    <span className={`tag product-status-badge ${statusMeta.tagClass}`}>
                      {statusMeta.label}
                    </span>
                  </div>

                  <div className="product-card-body">
                    <div className="product-card-top">
                      <span className="product-category-chip">{item.category}</span>
                      <span className="product-sku">{item.sku}</span>
                    </div>

                    <div className="product-title-row">
                      <h3 className="product-title">{item.name}</h3>
                      <strong className="product-price">
                        {formatCurrency(item.price)}
                      </strong>
                    </div>

                    <p className="product-desc">
                      {item.description || "No description provided."}
                    </p>

                    <div className="product-meta-row">
                      <span>Sold: {item.units_sold || 0}</span>
                      <span>{formatCurrency(item.revenue)}</span>
                    </div>

                    {isAdmin && (
                      <div className="product-card-actions">
                        <button
                          type="button"
                          className="btn-mini"
                          disabled={isBusy}
                          onClick={() => openEditModal(item)}
                        >
                          Edit
                        </button>
                        {item.is_active ? (
                          <button
                            type="button"
                            className="btn-mini"
                            disabled={isBusy}
                            onClick={() => handleToggleAvailability(item)}
                          >
                            {item.is_available ? "Mark Unavailable" : "Mark Available"}
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="btn-mini"
                            disabled={isBusy}
                            onClick={() => handleSetActive(item, true)}
                          >
                            Mark Available
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="table-wrap">
            <table className="users-table">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Category</th>
                  <th>Price</th>
                  <th>Availability</th>
                  <th>Sold</th>
                  <th>Revenue</th>
                  {isAdmin && <th>Actions</th>}
                </tr>
              </thead>
              <tbody>
                {products.map((item) => {
                  const statusMeta = getStatusMeta(item);
                  const isBusy = busyId === item.id;
                  return (
                    <tr
                      key={item.id}
                      className={!item.is_active ? "row-deactivated" : ""}
                    >
                      <td>
                        <div className="table-product-cell">
                          {item.image_url ? (
                            <img
                              src={item.image_url}
                              alt={item.name}
                              className="table-product-thumb"
                            />
                          ) : (
                            <div className="table-product-thumb table-thumb-empty">
                              {item.name.slice(0, 2).toUpperCase()}
                            </div>
                          )}
                          <div className="cell-user">
                            <strong>{item.name}</strong>
                            <span>{item.sku}</span>
                          </div>
                        </div>
                      </td>
                      <td>{item.category}</td>
                      <td>
                        <strong>{formatCurrency(item.price)}</strong>
                      </td>
                      <td>
                        <span className={`tag ${statusMeta.tagClass}`}>
                          {statusMeta.label}
                        </span>
                      </td>
                      <td>{item.units_sold || 0}</td>
                      <td>
                        <strong>{formatCurrency(item.revenue)}</strong>
                      </td>
                      {isAdmin && (
                        <td>
                          <div className="row-actions">
                            <button
                              type="button"
                              className="btn-mini"
                              disabled={isBusy}
                              onClick={() => openEditModal(item)}
                            >
                              Edit
                            </button>
                            {item.is_active ? (
                              <button
                                type="button"
                                className="btn-mini"
                                disabled={isBusy}
                                onClick={() => handleToggleAvailability(item)}
                              >
                                {item.is_available
                                  ? "Mark Unavailable"
                                  : "Mark Available"}
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn-mini"
                                disabled={isBusy}
                                onClick={() => handleSetActive(item, true)}
                              >
                                Mark Available
                              </button>
                            )}
                          </div>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ProductFormModal
        isOpen={modalOpen}
        product={editingProduct}
        categories={categories}
        onClose={() => {
          setModalOpen(false);
          setEditingProduct(null);
        }}
        onSaved={handleSaved}
      />
    </div>
  );
}
