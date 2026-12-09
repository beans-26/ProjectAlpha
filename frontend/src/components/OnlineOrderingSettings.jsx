import { useEffect, useState } from "react";
import { ApiError, fetchShopSettings, saveShopSettings } from "../api/auth.js";

const QR_TYPES = ["image/jpeg", "image/png", "image/webp"];
const QR_MAX_BYTES = 3 * 1024 * 1024;

const TEXT_FIELDS = [
  { name: "shop_name", label: "Shop name" },
  { name: "shop_email", label: "Shop email", type: "email" },
  { name: "shop_address", label: "Pickup address", multiline: true },
  { name: "contact_info", label: "Contact details (for customers)" },
  { name: "operating_hours", label: "Operating hours", placeholder: "e.g. 10:00 AM to 9:00 PM, daily" },
  { name: "pickup_instructions", label: "Pickup instructions", multiline: true },
  { name: "payment_account_name", label: "GCash account name", placeholder: "As shown in the QR" },
  { name: "payment_instructions", label: "Payment instructions", multiline: true },
];

/** Admin form for the customer ordering page: QR image, payment details, shop info and the on/off switch. */
export default function OnlineOrderingSettings() {
  const [values, setValues] = useState(null);
  const [qrUrl, setQrUrl] = useState("");
  const [qrFile, setQrFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState({ type: "", text: "" });
  const [errors, setErrors] = useState({});

  useEffect(() => {
    let cancelled = false;
    fetchShopSettings()
      .then((data) => {
        if (cancelled) return;
        setValues(data);
        setQrUrl(data.payment_qr_url || "");
      })
      .catch((err) => {
        if (!cancelled) setNotice({ type: "error", text: err.message || "Couldn't load the settings." });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!qrFile) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(qrFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [qrFile]);

  function update(name, value) {
    setValues((current) => ({ ...current, [name]: value }));
    if (errors[name]) setErrors({ ...errors, [name]: "" });
  }

  function chooseQr(event) {
    const picked = event.target.files?.[0];
    event.target.value = "";
    if (!picked) return;
    if (!QR_TYPES.includes(picked.type)) {
      setErrors({ ...errors, payment_qr_file: "Upload the QR code as JPG, PNG or WebP." });
      return;
    }
    if (picked.size > QR_MAX_BYTES) {
      setErrors({ ...errors, payment_qr_file: "The QR image is larger than 3 MB." });
      return;
    }
    setErrors({ ...errors, payment_qr_file: "" });
    setQrFile(picked);
  }

  async function handleSave(event) {
    event.preventDefault();
    setNotice({ type: "", text: "" });
    const form = new FormData();
    for (const field of TEXT_FIELDS) {
      form.append(field.name, values[field.name] ?? "");
    }
    form.append("online_ordering_open", values.online_ordering_open ? "true" : "false");
    if (qrFile) form.append("payment_qr_file", qrFile);

    setSaving(true);
    try {
      const saved = await saveShopSettings(form);
      setValues(saved);
      setQrUrl(saved.payment_qr_url || "");
      setQrFile(null);
      setErrors({});
      setNotice({ type: "success", text: "Saved. Customers see these changes right away." });
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors) setErrors(err.fieldErrors);
      setNotice({ type: "error", text: err.message || "Couldn't save the settings." });
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <section className="panel" aria-label="Online ordering settings">
        <p className="muted">Loading settings...</p>
      </section>
    );
  }
  if (!values) {
    return (
      <section className="panel" aria-label="Online ordering settings">
        <div className="alert alert-error" role="alert">{notice.text}</div>
      </section>
    );
  }

  return (
    <section className="panel" aria-label="Online ordering settings">
      <div className="panel-header">
        <div>
          <h2>Online Ordering</h2>
          <p className="muted">What customers see on the ordering page</p>
        </div>
      </div>

      {notice.text ? (
        <div className={`alert ${notice.type === "success" ? "alert-success" : "alert-error"}`} role="status">
          {notice.text}
        </div>
      ) : null}

      <form onSubmit={handleSave} className="auth-form" style={{ maxWidth: 560 }} noValidate>
        <label className="oo-switch" style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <input
            type="checkbox"
            checked={Boolean(values.online_ordering_open)}
            onChange={(event) => update("online_ordering_open", event.target.checked)}
          />
          <span>
            <strong>Accept online orders</strong>
            <span className="muted" style={{ display: "block" }}>
              When off, customers see a closed message and can't place orders.
            </span>
          </span>
        </label>

        <div>
          <span className="field-label">Payment QR code</span>
          {(previewUrl || qrUrl) ? (
            <img
              src={previewUrl || qrUrl}
              alt="Current payment QR code"
              style={{ width: 200, height: "auto", border: "1px solid var(--line)", borderRadius: 12, display: "block", margin: "8px 0" }}
            />
          ) : (
            <p className="muted">No QR code uploaded yet.</p>
          )}
          <input type="file" accept="image/jpeg,image/png,image/webp" onChange={chooseQr} />
          {errors.payment_qr_file ? <p className="field-error">{errors.payment_qr_file}</p> : null}
        </div>

        {TEXT_FIELDS.map((field) => (
          <div key={field.name}>
            <label className="field-label" htmlFor={`os-${field.name}`}>{field.label}</label>
            {field.multiline ? (
              <textarea
                id={`os-${field.name}`}
                className="input"
                rows={3}
                value={values[field.name] || ""}
                onChange={(event) => update(field.name, event.target.value)}
                placeholder={field.placeholder}
              />
            ) : (
              <input
                id={`os-${field.name}`}
                className="input"
                type={field.type || "text"}
                value={values[field.name] || ""}
                onChange={(event) => update(field.name, event.target.value)}
                placeholder={field.placeholder}
              />
            )}
            {errors[field.name] ? <p className="field-error">{errors[field.name]}</p> : null}
          </div>
        ))}

        <div className="form-actions" style={{ marginTop: 8 }}>
          <button type="submit" className="btn btn-primary" disabled={saving}>
            {saving ? "Saving..." : "Save settings"}
          </button>
        </div>
      </form>
    </section>
  );
}
