import { useEffect, useRef, useState } from "react";
import { ApiError, createProduct, updateProduct } from "../api/auth.js";

const DEFAULT_CATEGORIES = ["Beverages", "Bakery", "Food", "Snacks", "General"];

function makeEmptyVariant() {
  return { name: "", price: "" };
}

export default function ProductFormModal({
  isOpen,
  product,
  categories = [],
  onClose,
  onSaved,
}) {
  const isEditing = Boolean(product);
  const fileInputRef = useRef(null);

  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [customCategory, setCustomCategory] = useState("");
  const [description, setDescription] = useState("");
  const [price, setPrice] = useState("");
  const [variants, setVariants] = useState([]);
  const [isAvailable, setIsAvailable] = useState(true);
  const [isActive, setIsActive] = useState(true);

  const [imageFile, setImageFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [removeImage, setRemoveImage] = useState(false);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const categoryOptions = Array.from(
    new Set([
      ...DEFAULT_CATEGORIES,
      ...categories,
      ...(product?.category ? [product.category] : []),
    ])
  ).sort();

  useEffect(() => {
    if (!isOpen) return;

    setError("");
    setFieldErrors({});
    setImageFile(null);
    setRemoveImage(false);
    setCustomCategory("");

    if (product) {
      setName(product.name || "");
      setCategory(product.category || "General");
      setDescription(product.description || "");
      setPrice(
        product.price !== undefined && product.price !== null
          ? String(product.price)
          : ""
      );
      if (Array.isArray(product.variants) && product.variants.length > 0) {
        setVariants(
          product.variants.map((v) => ({
            name: v.name || "",
            price: v.price !== undefined && v.price !== null ? String(v.price) : "",
          }))
        );
      } else {
        setVariants([]);
      }
      setIsAvailable(Boolean(product.is_available));
      setIsActive(Boolean(product.is_active));
      setPreviewUrl(product.image_url || "");
    } else {
      setName("");
      setCategory("");
      setDescription("");
      setPrice("");
      setVariants([]);
      setIsAvailable(true);
      setIsActive(true);
      setPreviewUrl("");
    }
  }, [isOpen, product]);

  useEffect(() => {
    if (!imageFile) return undefined;
    const objectUrl = URL.createObjectURL(imageFile);
    setPreviewUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [imageFile]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape" && !saving) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, saving, onClose]);

  if (!isOpen) return null;

  function handleImageChange(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setImageFile(file);
    setRemoveImage(false);
    setFieldErrors((prev) => ({ ...prev, image: undefined }));
  }

  function handleClearImage() {
    setImageFile(null);
    setPreviewUrl("");
    setRemoveImage(Boolean(product?.image_url));
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  function updateVariantField(index, field, value) {
    setVariants((prev) =>
      prev.map((item, idx) => (idx === index ? { ...item, [field]: value } : item))
    );
  }

  function addVariant() {
    setVariants((prev) => [...prev, makeEmptyVariant()]);
  }

  function removeVariant(index) {
    setVariants((prev) => prev.filter((_, idx) => idx !== index));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setFieldErrors({});

    const nextErrors = {};
    if (!name.trim()) {
      nextErrors.name = "Product name is required.";
    }

    const resolvedCategory =
      category === "__custom__" ? customCategory.trim() : category.trim();
    if (!resolvedCategory) {
      nextErrors.category = "Please select a category.";
    }

    const cleanedVariants = [];
    variants.forEach((v, idx) => {
      const vName = v.name.trim();
      const vPrice = Number(v.price);
      if (!vName) {
        nextErrors[`variant_name_${idx}`] = "Flavor / option name is required.";
      }
      if (v.price === "" || Number.isNaN(vPrice) || vPrice < 0) {
        nextErrors[`variant_price_${idx}`] = "Enter a valid non-negative price.";
      }
      cleanedVariants.push({
        name: vName,
        price: Number.isNaN(vPrice) ? "0.00" : vPrice.toFixed(2),
      });
    });

    const parsedPrice = Number(price);
    if (cleanedVariants.length === 0) {
      if (price === "" || Number.isNaN(parsedPrice) || parsedPrice < 0) {
        nextErrors.price = "Enter a valid non-negative price.";
      }
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    const resolvedPrice =
      cleanedVariants.length > 0
        ? Math.min(...cleanedVariants.map((v) => Number(v.price)))
        : parsedPrice;

    const payload = {
      name: name.trim(),
      category: resolvedCategory,
      description: description.trim(),
      price: resolvedPrice.toFixed(2),
      stock: product?.stock ?? 0,
      is_available: isAvailable,
      is_active: isActive,
      variants: cleanedVariants,
    };

    if (imageFile) {
      payload.image = imageFile;
    } else if (isEditing && removeImage) {
      payload.remove_image = true;
    }

    setSaving(true);
    try {
      const saved = isEditing
        ? await updateProduct(product.id, payload)
        : await createProduct(payload);
      onSaved(saved, isEditing);
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors) {
        setFieldErrors(err.fieldErrors);
      }
      setError(err.message || "Unable to save product.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="product-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget && !saving) {
          onClose();
        }
      }}
    >
      <div className="modal-card product-form-modal">
        <div className="modal-header">
          <h2 id="product-modal-title">
            {isEditing ? "Edit Product" : "Add New Product"}
          </h2>
          <button
            type="button"
            className="modal-close"
            onClick={onClose}
            disabled={saving}
            aria-label="Close modal"
          >
            ×
          </button>
        </div>

        <form onSubmit={handleSubmit} className="product-modal-form" noValidate>
          {error && <div className="alert alert-error">{error}</div>}

          <div className="field">
            <label htmlFor="product-name" className="field-label">
              Product Name
            </label>
            <input
              id="product-name"
              type="text"
              className={`input input-pill ${fieldErrors.name ? "has-error" : ""}`}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Chicken Poppers"
              disabled={saving}
              required
            />
            {fieldErrors.name && <p className="field-error">{fieldErrors.name}</p>}
          </div>

          <div className="field">
            <label htmlFor="product-category" className="field-label">
              Category
            </label>
            <select
              id="product-category"
              className={`input input-pill ${fieldErrors.category ? "has-error" : ""}`}
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              disabled={saving}
            >
              <option value="">Select category</option>
              {categoryOptions.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
              <option value="__custom__">+ Custom category...</option>
            </select>
            {category === "__custom__" && (
              <input
                type="text"
                className="input input-pill"
                value={customCategory}
                onChange={(e) => setCustomCategory(e.target.value)}
                placeholder="Enter custom category name"
                disabled={saving}
              />
            )}
            {fieldErrors.category && (
              <p className="field-error">{fieldErrors.category}</p>
            )}
          </div>

          <div className="field">
            <label htmlFor="product-description" className="field-label">
              Description
            </label>
            <textarea
              id="product-description"
              rows="3"
              className={`input textarea ${fieldErrors.description ? "has-error" : ""}`}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Enter product description..."
              disabled={saving}
            />
            {fieldErrors.description && (
              <p className="field-error">{fieldErrors.description}</p>
            )}
          </div>

          {variants.length === 0 && (
            <div className="field">
              <label htmlFor="product-price" className="field-label">
                Price (₱)
              </label>
              <input
                id="product-price"
                type="number"
                step="any"
                min="0"
                className={`input input-pill ${fieldErrors.price ? "has-error" : ""}`}
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                onWheel={(e) => e.currentTarget.blur()}
                placeholder="0.00"
                disabled={saving}
                required
              />
              {fieldErrors.price && (
                <p className="field-error">{fieldErrors.price}</p>
              )}
            </div>
          )}

          <div className="field">
            <span className="field-label">Product Image</span>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              className="sr-only"
              onChange={handleImageChange}
              disabled={saving}
            />
            {previewUrl ? (
              <div className="image-dropzone has-preview">
                <img
                  src={previewUrl}
                  alt={name || "Product preview"}
                  className="image-dropzone-preview"
                />
                <div className="image-dropzone-actions">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={saving}
                  >
                    Replace Image
                  </button>
                  <button
                    type="button"
                    className="btn-mini btn-mini-danger"
                    onClick={handleClearImage}
                    disabled={saving}
                  >
                    Remove
                  </button>
                </div>
              </div>
            ) : (
              <button
                type="button"
                className="image-dropzone"
                onClick={() => fileInputRef.current?.click()}
                disabled={saving}
              >
                <svg
                  viewBox="0 0 24 24"
                  width="24"
                  height="24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
                  <circle cx="8.5" cy="8.5" r="1.5" />
                  <polyline points="21 15 16 10 5 21" />
                </svg>
                <span>Upload product image</span>
              </button>
            )}
            {fieldErrors.image && <p className="field-error">{fieldErrors.image}</p>}
          </div>

          <hr className="modal-divider" />

          <div className="variants-section">
            <div className="variants-header">
              <h3>Product Variants (Optional)</h3>
              <p className="muted">
                Add different flavors, sizes, or options under this product.
              </p>
            </div>

            {variants.length > 0 && (
              <div className="variants-list">
                {variants.map((variant, index) => (
                  <div key={index} className="variant-card">
                    <div className="variant-card-header">
                      <strong>Variant {index + 1}</strong>
                      <button
                        type="button"
                        className="btn-mini btn-mini-danger"
                        onClick={() => removeVariant(index)}
                        disabled={saving}
                      >
                        Remove
                      </button>
                    </div>

                  <div className="field">
                    <label htmlFor={`variant-name-${index}`} className="field-label">
                      Flavor / Option
                    </label>
                    <input
                      id={`variant-name-${index}`}
                      type="text"
                      className={`input input-pill ${
                        fieldErrors[`variant_name_${index}`] ? "has-error" : ""
                      }`}
                      value={variant.name}
                      onChange={(e) =>
                        updateVariantField(index, "name", e.target.value)
                      }
                      placeholder="e.g. BBQ, Cheese, Regular"
                      disabled={saving}
                    />
                    {fieldErrors[`variant_name_${index}`] && (
                      <p className="field-error">
                        {fieldErrors[`variant_name_${index}`]}
                      </p>
                    )}
                  </div>

                  <div className="field">
                    <label htmlFor={`variant-price-${index}`} className="field-label">
                      Price (₱)
                    </label>
                    <input
                      id={`variant-price-${index}`}
                      type="number"
                      step="any"
                      min="0"
                      className={`input input-pill ${
                        fieldErrors[`variant_price_${index}`] ? "has-error" : ""
                      }`}
                      value={variant.price}
                      onChange={(e) =>
                        updateVariantField(index, "price", e.target.value)
                      }
                      onWheel={(e) => e.currentTarget.blur()}
                      placeholder="0.00"
                      disabled={saving}
                    />
                    {fieldErrors[`variant_price_${index}`] && (
                      <p className="field-error">
                        {fieldErrors[`variant_price_${index}`]}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>
            )}

            <button
              type="button"
              className="btn-add-variant"
              onClick={addVariant}
              disabled={saving}
            >
              {variants.length === 0 ? "+ Add Variant" : "+ Add Another Variant"}
            </button>
          </div>

          <hr className="modal-divider" />

          <div className="product-status-row">
            <span className="field-label">Product Status</span>
            <button
              type="button"
              className={`status-toggle-pill ${
                isAvailable ? "is-available" : "is-unavailable"
              }`}
              onClick={() => setIsAvailable((prev) => !prev)}
              disabled={saving}
              title="Click to toggle availability"
            >
              {isAvailable ? "Available" : "Unavailable"}
            </button>
          </div>

          {isEditing && !isActive && (
            <div className="product-status-row">
              <span className="field-label">Catalog Visibility</span>
              <button
                type="button"
                className="btn-mini btn-mini-success"
                onClick={() => setIsActive(true)}
                disabled={saving}
              >
                Reactivate Product
              </button>
            </div>
          )}

          <button
            type="submit"
            className="btn btn-primary btn-save-product"
            disabled={saving}
          >
            {saving
              ? "Saving..."
              : isEditing
                ? "Save Changes"
                : "Save Product"}
          </button>
        </form>
      </div>
    </div>
  );
}
