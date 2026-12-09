import { useState } from "react";
import { ApiError, changePassword } from "../api/auth.js";
import UserManagementPanel from "./Dashboard.jsx";
import PasswordInput from "./PasswordInput.jsx";
import OnlineOrderingSettings from "./OnlineOrderingSettings.jsx";

export default function SettingsPage({ user, forcePasswordChange = false, onPasswordChanged }) {
  const [activeTab, setActiveTab] = useState(forcePasswordChange ? "security" : "users");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState({ type: "", text: "" });
  const [fieldErrors, setFieldErrors] = useState({});

  const displayName =
    `${user?.first_name || ""} ${user?.last_name || ""}`.trim() ||
    user?.username ||
    "Administrator";

  async function handlePasswordSubmit(event) {
    event.preventDefault();
    setNotice({ type: "", text: "" });
    setFieldErrors({});

    const nextErrors = {};
    if (!currentPassword) {
      nextErrors.current_password = "Enter your current password.";
    }
    if (!newPassword) {
      nextErrors.new_password = "Enter a new password.";
    }
    if (!confirmPassword) {
      nextErrors.confirm_password = "Confirm your new password.";
    } else if (newPassword && newPassword !== confirmPassword) {
      nextErrors.confirm_password = "New passwords do not match.";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setSaving(true);
    try {
      const result = await changePassword({
        currentPassword,
        newPassword,
        confirmPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      if (onPasswordChanged) onPasswordChanged();
      window.dispatchEvent(
        new CustomEvent("app-toast", {
          detail: { message: result?.detail || "Password updated successfully." },
        })
      );
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors) {
        setFieldErrors(err.fieldErrors);
      }
      setNotice({
        type: "error",
        text: err.message || "Unable to update password.",
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="dashboard-page">
      {!forcePasswordChange && (
      <div className="segmented-control" role="tablist" aria-label="Settings sections">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "users"}
          className={`seg-btn ${activeTab === "users" ? "is-active" : ""}`}
          onClick={() => setActiveTab("users")}
        >
          Manage Users
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "security"}
          className={`seg-btn ${activeTab === "security" ? "is-active" : ""}`}
          onClick={() => setActiveTab("security")}
        >
          Admin Settings
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "online"}
          className={`seg-btn ${activeTab === "online" ? "is-active" : ""}`}
          onClick={() => setActiveTab("online")}
        >
          Online Ordering
        </button>
      </div>
      )}

      {!forcePasswordChange && activeTab === "users" ? (
        <UserManagementPanel user={user} />
      ) : !forcePasswordChange && activeTab === "online" ? (
        <OnlineOrderingSettings />
      ) : (
        <section className="panel" aria-label="Admin security settings">
          <div className="panel-header">
            <div>
              <h2>Admin Settings</h2>
              <p className="muted">
                Signed in as <strong>{displayName}</strong> (@{user?.username})
              </p>
            </div>
          </div>

          <div className="create-panel">
            <h3>Change Password</h3>
            <p className="muted" style={{ marginTop: 4, marginBottom: 16 }}>
              Update your administrator password. Use a strong password you don&apos;t use elsewhere.
            </p>

            {notice.text && (
              <div
                className={`alert ${
                  notice.type === "success" ? "alert-success" : "alert-error"
                }`}
                role={notice.type === "error" ? "alert" : "status"}
                style={{ marginBottom: 16 }}
              >
                {notice.text}
              </div>
            )}

            <form
              onSubmit={handlePasswordSubmit}
              className="auth-form"
              style={{ maxWidth: 440 }}
              noValidate
            >
              <PasswordInput
                id="settings-current-password"
                label="Current Password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                autoComplete="current-password"
                placeholder="Enter current password"
                error={fieldErrors.current_password}
                disabled={saving}
                required
              />

              <PasswordInput
                id="settings-new-password"
                label="New Password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                autoComplete="new-password"
                placeholder="Enter new password"
                error={fieldErrors.new_password}
                disabled={saving}
                required
              />

              <PasswordInput
                id="settings-confirm-password"
                label="Confirm New Password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                autoComplete="new-password"
                placeholder="Re-enter new password"
                error={fieldErrors.confirm_password}
                disabled={saving}
                required
              />

              <div className="form-actions" style={{ marginTop: 8 }}>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={saving}
                >
                  {saving ? "Updating..." : "Update Password"}
                </button>
              </div>
            </form>
          </div>
        </section>
      )}
    </div>
  );
}
