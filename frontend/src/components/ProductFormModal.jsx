import { useEffect, useRef, useState } from "react";
import { ApiError, createProduct, updateProduct } from "../api/auth.js";

const DEFAULT_CATEGORIES = ["Food", "Beverages"];

function makeEmptyVariant() {
  return { name: "", price: "" };
}

function createCroppedImageFile(imageUrl, originalName, { zoom = 1, posX = 50, posY = 50 }) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      const targetW = 800;
      const targetH = 600; // 4:3 aspect ratio matching product cards
      const canvas = document.createElement("canvas");
      canvas.width = targetW;
      canvas.height = targetH;
      const ctx = canvas.getContext("2d");
      if (!ctx) {
        reject(new Error("Canvas not supported"));
        return;
      }

      const imgRatio = img.naturalWidth / img.naturalHeight;
      const targetRatio = targetW / targetH;

      let baseDrawW;
      let baseDrawH;
      if (imgRatio > targetRatio) {
        baseDrawH = targetH;
        baseDrawW = targetH * imgRatio;
      } else {
        baseDrawW = targetW;
        baseDrawH = targetW / imgRatio;
      }

      const drawW = baseDrawW * zoom;
      const drawH = baseDrawH * zoom;
      const offsetX = (targetW - drawW) * (posX / 100);
      const offsetY = (targetH - drawH) * (posY / 100);

      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, targetW, targetH);
      ctx.drawImage(img, offsetX, offsetY, drawW, drawH);

      canvas.toBlob(
        (blob) => {
          if (!blob) {
            reject(new Error("Failed to crop image"));
            return;
          }
          const baseName = (originalName || "product").replace(/\.[^.]+$/, "");
          resolve(new File([blob], `${baseName}.jpg`, { type: "image/jpeg" }));
        },
        "image/jpeg",
        0.9
      );
    };
    img.onerror = () => reject(new Error("Failed to load image for cropping"));
    img.src = imageUrl;
  });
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
  const dragStartRef = useRef(null);

  const [name, setName] = useState("");
  const [category, setCategory] = useState("");
  const [customCategory, setCustomCategory] = useState("");
  const [description, setDescription] = useState("");
  const [price, setPrice] = useState("");
  const [variants, setVariants] = useState([]);
  const [isAvailable, setIsAvailable] = useState(true);
  const [isActive, setIsActive] = useState(true);

  const [rawImageFile, setRawImageFile] = useState(null);
  const [rawImageUrl, setRawImageUrl] = useState("");
  const [imageFile, setImageFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [removeImage, setRemoveImage] = useState(false);

  const [adjustOpen, setAdjustOpen] = useState(false);
  const [cropZoom, setCropZoom] = useState(1);
  const [cropX, setCropX] = useState(50);
  const [cropY, setCropY] = useState(50);
  const [applyingCrop, setApplyingCrop] = useState(false);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const categoryOptions = DEFAULT_CATEGORIES;

  useEffect(() => {
    if (!isOpen) return;

    setError("");
    setFieldErrors({});
    setRawImageFile(null);
    setRawImageUrl("");
    setImageFile(null);
    setRemoveImage(false);
    setAdjustOpen(false);
    setCropZoom(1);
    setCropX(50);
    setCropY(50);
    setCustomCategory("");
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }

    if (product) {
      setName(product.name || "");
      setCategory(product.category || "");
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
    if (!rawImageFile) return undefined;
    const objectUrl = URL.createObjectURL(rawImageFile);
    setRawImageUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [rawImageFile]);

  useEffect(() => {
    if (!imageFile) return undefined;
    const objectUrl = URL.createObjectURL(imageFile);
    setPreviewUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [imageFile]);

  useEffect(() => {
    if (!isOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape" && !saving && !applyingCrop) {
        if (adjustOpen) {
          setAdjustOpen(false);
        } else {
          onClose();
        }
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, saving, applyingCrop, adjustOpen, onClose]);

  if (!isOpen) return null;

  function handleImageChange(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setRawImageFile(file);
    setCropZoom(1);
    setCropX(50);
    setCropY(50);
    setAdjustOpen(true);
    setFieldErrors((prev) => ({ ...prev, image: undefined }));
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  }

  const adjustSourceUrl = rawImageUrl || previewUrl;

  async function handleApplyCrop() {
    if (!adjustSourceUrl) {
      setAdjustOpen(false);
      return;
    }
    setApplyingCrop(true);
    try {
      const sourceName = rawImageFile?.name || `${name.trim() || "product"}.jpg`;
      const cropped = await createCroppedImageFile(adjustSourceUrl, sourceName, {
        zoom: cropZoom,
        posX: cropX,
        posY: cropY,
      });
      setImageFile(cropped);
      setRemoveImage(false);
      setAdjustOpen(false);
    } catch {
      if (rawImageFile) {
        setImageFile(rawImageFile);
        setRemoveImage(false);
      }
      setAdjustOpen(false);
    } finally {
      setApplyingCrop(false);
    }
  }

  function handleCancelCrop() {
    setAdjustOpen(false);
    if (!imageFile) {
      setRawImageFile(null);
      setRawImageUrl("");
    }
  }

  function handlePointerDown(event) {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragStartRef.current = {
      clientX: event.clientX,
      clientY: event.clientY,
      startX: cropX,
      startY: cropY,
    };
  }

  function handlePointerMove(event) {
    if (!dragStartRef.current) return;
    const dx = event.clientX - dragStartRef.current.clientX;
    const dy = event.clientY - dragStartRef.current.clientY;
    const nextX = Math.min(100, Math.max(0, dragStartRef.current.startX - dx * 0.35));
    const nextY = Math.min(100, Math.max(0, dragStartRef.current.startY - dy * 0.35));
    setCropX(Math.round(nextX));
    setCropY(Math.round(nextY));
  }

  function handlePointerUp() {
    dragStartRef.current = null;
  }

  function handleClearImage() {
    setRawImageFile(null);
    setRawImageUrl("");
    setImageFile(null);
    setPreviewUrl("");
    setCropZoom(1);
    setCropX(50);
    setCropY(50);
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
        nextErrors[`variant_name_${idx}`] = "Name required.";
      }
      if (v.price === "" || Number.isNaN(vPrice) || vPrice < 0) {
        nextErrors[`variant_price_${idx}`] = "Valid price required.";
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
        if (event.target === event.currentTarget && !saving && !adjustOpen) {
          onClose();
        }
      }}
    >
      <div className="modal-card product-form-modal compact-product-modal">
        <div className="modal-header">
          <h2 id="product-modal-title">
            {adjustOpen
              ? "Adjust Product Photo"
              : isEditing
              ? "Edit Product"
              : "Add New Product"}
          </h2>
          <button
            type="button"
            className="modal-close"
            onClick={adjustOpen ? handleCancelCrop : onClose}
            disabled={saving || applyingCrop}
            aria-label="Close modal"
          >
            ×
          </button>
        </div>

        {adjustOpen && adjustSourceUrl ? (
          <div className="photo-adjust-stage">
            <p className="muted photo-adjust-hint">
              Drag the photo to position and zoom in/out. Everything inside the frame is what appears on the product card.
            </p>
            <div
              className="image-crop-frame is-draggable"
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerCancel={handlePointerUp}
            >
              <img
                src={adjustSourceUrl}
                alt="Adjust product crop"
                className="image-dropzone-preview"
                draggable={false}
                style={{
                  objectPosition: `${cropX}% ${cropY}%`,
                  transform: `scale(${cropZoom})`,
                  transformOrigin: `${cropX}% ${cropY}%`,
                }}
              />
              <div className="crop-guide-overlay" aria-hidden="true">
                <span className="crop-guide-grid" />
                <span className="crop-guide-corner tl" />
                <span className="crop-guide-corner tr" />
                <span className="crop-guide-corner bl" />
                <span className="crop-guide-corner br" />
                <span className="crop-guide-label">Product Card Frame (4:3)</span>
              </div>
            </div>

            <div className="photo-zoom-bar">
              <button
                type="button"
                className="btn-mini"
                onClick={() => setCropZoom((z) => Math.max(1, Number((z - 0.15).toFixed(2))))}
                disabled={applyingCrop}
                aria-label="Zoom out"
              >
                −
              </button>
              <input
                type="range"
                min="1"
                max="2.5"
                step="0.05"
                value={cropZoom}
                onChange={(e) => setCropZoom(Number(e.target.value))}
                disabled={applyingCrop}
                aria-label="Zoom level"
              />
              <button
                type="button"
                className="btn-mini"
                onClick={() => setCropZoom((z) => Math.min(2.5, Number((z + 0.15).toFixed(2))))}
                disabled={applyingCrop}
                aria-label="Zoom in"
              >
                +
              </button>
              <span className="photo-zoom-label">{Math.round(cropZoom * 100)}%</span>
            </div>

            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setCropZoom(1);
                  setCropX(50);
                  setCropY(50);
                }}
                disabled={applyingCrop}
              >
                Reset
              </button>
              <div style={{ display: "flex", gap: "8px", marginLeft: "auto" }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleCancelCrop}
                  disabled={applyingCrop}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={handleApplyCrop}
                  disabled={applyingCrop}
                >
                  {applyingCrop ? "Applying..." : "Apply Photo"}
                </button>
              </div>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="compact-product-form" noValidate>
            {error && <div className="alert alert-error">{error}</div>}

            <div className="compact-two-col">
              <div className="field">
                <label htmlFor="product-name" className="field-label">
                  Product Name
                </label>
                <input
                  id="product-name"
                  type="text"
                  className={`input ${fieldErrors.name ? "has-error" : ""}`}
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
                  className={`input ${fieldErrors.category ? "has-error" : ""}`}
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
                </select>
                {fieldErrors.category && (
                  <p className="field-error">{fieldErrors.category}</p>
                )}
              </div>
            </div>

            {category === "__custom__" && (
              <div className="field">
                <input
                  type="text"
                  className="input"
                  value={customCategory}
                  onChange={(e) => setCustomCategory(e.target.value)}
                  placeholder="Enter custom category name"
                  disabled={saving}
                />
              </div>
            )}

            {isEditing ? (
              <div className="compact-two-col">
                {variants.length === 0 ? (
                  <div className="field">
                    <label htmlFor="product-price" className="field-label">
                      Price (₱)
                    </label>
                    <input
                      id="product-price"
                      type="number"
                      step="any"
                      min="0"
                      className={`input ${fieldErrors.price ? "has-error" : ""}`}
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
                ) : (
                  <div className="field">
                    <span className="field-label">Price</span>
                    <span className="muted" style={{ fontSize: "0.82rem", paddingTop: "8px" }}>
                      Set via variants below
                    </span>
                  </div>
                )}

                <div className="field">
                  <span className="field-label">Status</span>
                  <button
                    type="button"
                    className={`status-toggle-pill ${
                      isAvailable ? "is-available" : "is-unavailable"
                    }`}
                    onClick={() => setIsAvailable((prev) => !prev)}
                    disabled={saving}
                    style={{ width: "fit-content" }}
                  >
                    {isAvailable ? "Available" : "Unavailable"}
                  </button>
                </div>
              </div>
            ) : (
              variants.length === 0 && (
                <div className="field">
                  <label htmlFor="product-price" className="field-label">
                    Price (₱)
                  </label>
                  <input
                    id="product-price"
                    type="number"
                    step="any"
                    min="0"
                    className={`input ${fieldErrors.price ? "has-error" : ""}`}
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
              )
            )}

            <div className="field">
              <span className="field-label">Product Photo</span>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                className="sr-only"
                onChange={handleImageChange}
                disabled={saving}
              />
              {previewUrl ? (
                <div className="compact-photo-row">
                  <img
                    src={previewUrl}
                    alt={name || "Product preview"}
                    className="compact-photo-thumb"
                  />
                  <div className="compact-photo-actions">
                    <button
                      type="button"
                      className="btn-mini"
                      onClick={() => {
                        setCropZoom(1);
                        setCropX(50);
                        setCropY(50);
                        setAdjustOpen(true);
                      }}
                      disabled={saving}
                    >
                      Adjust
                    </button>
                    <button
                      type="button"
                      className="btn-mini"
                      onClick={() => fileInputRef.current?.click()}
                      disabled={saving}
                    >
                      Replace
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
                  className="compact-upload-btn"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={saving}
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
                    <rect x="3" y="3" width="18" height="18" rx="2" ry="2" />
                    <circle cx="8.5" cy="8.5" r="1.5" />
                    <polyline points="21 15 16 10 5 21" />
                  </svg>
                  <span>Upload product photo</span>
                </button>
              )}
              {fieldErrors.image && <p className="field-error">{fieldErrors.image}</p>}
            </div>

            <div className="compact-variants-section">
              <div className="compact-variants-head">
                <span className="field-label">Variants (Optional)</span>
                <button
                  type="button"
                  className="btn-mini"
                  onClick={addVariant}
                  disabled={saving}
                >
                  + Add Variant
                </button>
              </div>

              {variants.length > 0 && (
                <div className="compact-variants-list">
                  {variants.map((variant, index) => (
                    <div key={index} className="compact-variant-row">
                      <div className="field">
                        <input
                          id={`variant-name-${index}`}
                          type="text"
                          className={`input ${
                            fieldErrors[`variant_name_${index}`] ? "has-error" : ""
                          }`}
                          value={variant.name}
                          onChange={(e) =>
                            updateVariantField(index, "name", e.target.value)
                          }
                          placeholder="Flavor / size (e.g. Cheese)"
                          disabled={saving}
                        />
                        {fieldErrors[`variant_name_${index}`] && (
                          <p className="field-error">
                            {fieldErrors[`variant_name_${index}`]}
                          </p>
                        )}
                      </div>
                      <div className="field compact-variant-price">
                        <input
                          id={`variant-price-${index}`}
                          type="number"
                          step="any"
                          min="0"
                          className={`input ${
                            fieldErrors[`variant_price_${index}`] ? "has-error" : ""
                          }`}
                          value={variant.price}
                          onChange={(e) =>
                            updateVariantField(index, "price", e.target.value)
                          }
                          onWheel={(e) => e.currentTarget.blur()}
                          placeholder="₱0.00"
                          disabled={saving}
                        />
                        {fieldErrors[`variant_price_${index}`] && (
                          <p className="field-error">
                            {fieldErrors[`variant_price_${index}`]}
                          </p>
                        )}
                      </div>
                      <button
                        type="button"
                        className="btn-mini btn-mini-danger compact-variant-del"
                        onClick={() => removeVariant(index)}
                        disabled={saving}
                        aria-label={`Remove variant ${index + 1}`}
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {isEditing && !isActive && (
              <div className="product-status-row">
                <span className="field-label">Catalog Visibility</span>
                <button
                  type="button"
                  className="btn-mini"
                  onClick={() => setIsActive(true)}
                  disabled={saving}
                >
                  Reactivate
                </button>
              </div>
            )}

            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={onClose}
                disabled={saving}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="btn btn-primary btn-sm"
                disabled={saving}
              >
                {saving
                  ? "Saving..."
                  : isEditing
                  ? "Save Changes"
                  : "Add Product"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
