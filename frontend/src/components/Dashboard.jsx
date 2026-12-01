import { SkeletonList } from "./Skeleton.jsx";
import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  createAdminUser,
  fetchAdminUsers,
  updateAdminUser,
} from "../api/auth.js";
import PasswordInput from "./PasswordInput.jsx";

export default function UserManagementPanel({ user }) {
  const [users, setUsers] = useState([]);
  const [stats, setStats] = useState({
    total: 0,
    active: 0,
    admins: 0,
    cashiers: 0,
  });
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState(null);
  const [notice, setNotice] = useState({ type: "", text: "" });

  const [showCreate, setShowCreate] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newUsername, setNewUsername] = useState("");
  const [newFirstName, setNewFirstName] = useState("");
  const [newLastName, setNewLastName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [createErrors, setCreateErrors] = useState({});

  const [passwordTarget, setPasswordTarget] = useState(null);
  const [resetPassword, setResetPassword] = useState("");
  const [resetConfirm, setResetConfirm] = useState("");
  const [resetError, setResetError] = useState("");
  const [resetSaving, setResetSaving] = useState(false);

  const loadDirectory = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    try {
      const data = await fetchAdminUsers();
      setUsers(data.users || []);
      setStats(
        data.stats || { total: 0, active: 0, admins: 0, cashiers: 0 }
      );
    } catch (err) {
      if (!silent) {
        setNotice({
          type: "error",
          text: err.message || "Failed to load user directory.",
        });
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDirectory();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        loadDirectory({ silent: true });
      }
    }, 60000);
    return () => clearInterval(intervalId);
  }, [loadDirectory]);

  async function handleToggle(targetUser, field) {
    setBusyId(targetUser.id);
    setNotice({ type: "", text: "" });
    try {
      await updateAdminUser(targetUser.id, { [field]: !targetUser[field] });
      await loadDirectory();
      window.dispatchEvent(
        new CustomEvent("app-toast", {
          detail: { message: `Updated @${targetUser.username}.` },
        })
      );
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Could not update user.",
      });
    } finally {
      setBusyId(null);
    }
  }

  function openPasswordModal(targetUser) {
    setPasswordTarget(targetUser);
    setResetPassword("");
    setResetConfirm("");
    setResetError("");
  }

  async function handleResetPasswordSubmit(event) {
    event.preventDefault();
    setResetError("");
    if (resetPassword.length < 6) {
      setResetError("Password must be at least 6 characters.");
      return;
    }
    if (resetPassword !== resetConfirm) {
      setResetError("Passwords do not match.");
      return;
    }
    setResetSaving(true);
    try {
      await updateAdminUser(passwordTarget.id, { new_password: resetPassword });
      window.dispatchEvent(
        new CustomEvent("app-toast", {
          detail: { message: `Password updated for @${passwordTarget.username}.` },
        })
      );
      setPasswordTarget(null);
      setResetPassword("");
      setResetConfirm("");
    } catch (err) {
      setResetError(err.message || "Failed to update password.");
    } finally {
      setResetSaving(false);
    }
  }

  async function handleCreateUser(event) {
    event.preventDefault();
    setCreateErrors({});
    setNotice({ type: "", text: "" });

    const nextErrors = {};
    if (!newUsername.trim()) nextErrors.username = "Username is required.";
    if (!newPassword) nextErrors.password = "Password is required.";
    if (Object.keys(nextErrors).length > 0) {
      setCreateErrors(nextErrors);
      return;
    }

    setCreating(true);
    try {
      await createAdminUser({
        username: newUsername.trim(),
        password: newPassword,
        firstName: newFirstName.trim(),
        lastName: newLastName.trim(),
        isStaff: false,
      });
      setNewUsername("");
      setNewFirstName("");
      setNewLastName("");
      setNewPassword("");
      setShowCreate(false);
      window.dispatchEvent(
        new CustomEvent("app-toast", {
          detail: { message: "New cashier account created." },
        })
      );
      await loadDirectory();
    } catch (err) {
      if (err instanceof ApiError) {
        setCreateErrors(err.fieldErrors);
        setNotice({ type: "error", text: err.message });
      } else {
        setNotice({ type: "error", text: "Failed to create account." });
      }
      // If a retry hit "already exists", the first attempt was saved: show it in the list.
      loadDirectory().catch(() => {});
    } finally {
      setCreating(false);
    }
  }

  const cashierUsers = users.filter((item) => !item.is_superuser && !item.is_staff);
  const activeCashiers = cashierUsers.filter((item) => item.is_active).length;

  return (
    <div className="dashboard-page">
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2>Cashier Accounts</h2>
            <p className="muted">
              Create cashier accounts and manage access
            </p>
          </div>
          <div className="topbar-actions cashier-header-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setShowCreate((prev) => !prev)}
            >
              {showCreate ? "Close form" : "+ New cashier"}
            </button>
          </div>
        </div>

        <div className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Total Cashiers</span>
            <strong className="stat-value">{cashierUsers.length}</strong>
          </div>
          <div className="stat-card">
            <span className="stat-label">Active Cashiers</span>
            <strong className="stat-value stat-value-success">{activeCashiers}</strong>
          </div>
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

        {showCreate && (
          <form className="create-panel" onSubmit={handleCreateUser} noValidate>
            <h3>Create Cashier Account</h3>
            <div className="field">
              <label htmlFor="admin-new-username" className="field-label">
                Username
              </label>
              <input
                id="admin-new-username"
                className={`input ${createErrors.username ? "has-error" : ""}`}
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder="cashier_jane"
                disabled={creating}
              />
              {createErrors.username && (
                <p className="field-error">{createErrors.username}</p>
              )}
            </div>

            <div className="two-col">
              <div className="field">
                <label htmlFor="admin-new-first" className="field-label">
                  First name
                </label>
                <input
                  id="admin-new-first"
                  className="input"
                  value={newFirstName}
                  onChange={(e) => setNewFirstName(e.target.value)}
                  disabled={creating}
                />
              </div>
              <div className="field">
                <label htmlFor="admin-new-last" className="field-label">
                  Last name
                </label>
                <input
                  id="admin-new-last"
                  className="input"
                  value={newLastName}
                  onChange={(e) => setNewLastName(e.target.value)}
                  disabled={creating}
                />
              </div>
            </div>

            <PasswordInput
              id="admin-new-password"
              label="Initial password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              disabled={creating}
              error={createErrors.password}
            />

            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? "Creating..." : "Create account"}
            </button>
          </form>
        )}

        <div className="mobile-txn-list">
          {loading ? (
            <SkeletonList count={3} label="Loading accounts" />
          ) : cashierUsers.length === 0 ? (
            <p className="muted">No cashier accounts found.</p>
          ) : (
            cashierUsers.map((item) => {
              const isSelf = item.id === user?.id;
              const isBusy = busyId === item.id;
              return (
                <div key={item.id} className="mobile-txn-card">
                  <div className="mobile-txn-top">
                    <strong>@{item.username}</strong>
                    <span
                      className={`tag ${
                        item.is_active ? "tag-active" : "tag-warning"
                      }`}
                    >
                      {item.is_active ? "Active" : "Disabled"}
                    </span>
                  </div>
                  <div className="mobile-txn-bottom">
                    <span className="muted">
                      Joined{" "}
                      {item.date_joined
                        ? new Date(item.date_joined).toLocaleDateString()
                        : "—"}
                    </span>
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn-mini"
                        disabled={isSelf || isBusy}
                        onClick={() => openPasswordModal(item)}
                      >
                        Change Password
                      </button>
                      <button
                        type="button"
                        className="btn-mini"
                        disabled={isSelf || isBusy}
                        onClick={() => handleToggle(item, "is_active")}
                      >
                        {item.is_active ? "Disable" : "Activate"}
                      </button>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <div className="table-wrap desktop-table-only">
          <table className="users-table">
            <thead>
              <tr>
                <th>Account</th>
                <th>Role</th>
                <th>Status</th>
                <th>Joined</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td colSpan="5">
                    <SkeletonList count={3} label="Loading accounts" />
                  </td>
                </tr>
              ) : cashierUsers.length === 0 ? (
                <tr>
                  <td colSpan="5" className="table-empty">
                    No cashier accounts found.
                  </td>
                </tr>
              ) : (
                cashierUsers.map((item) => {
                  const isSelf = item.id === user?.id;
                  const isBusy = busyId === item.id;
                  return (
                    <tr key={item.id}>
                      <td>
                        <div className="cell-user">
                          <strong>@{item.username}</strong>
                        </div>
                      </td>
                      <td>
                        <span className="tag tag-cashier">Cashier</span>
                      </td>
                      <td>
                        <span
                          className={`tag ${
                            item.is_active ? "tag-active" : "tag-warning"
                          }`}
                        >
                          {item.is_active ? "Active" : "Disabled"}
                        </span>
                      </td>
                      <td>
                        {item.date_joined
                          ? new Date(item.date_joined).toLocaleDateString()
                          : "—"}
                      </td>
                      <td>
                        <div className="row-actions">
                          <button
                            type="button"
                            className="btn-mini"
                            disabled={isSelf || isBusy}
                            onClick={() => openPasswordModal(item)}
                          >
                            Change Password
                          </button>
                          <button
                            type="button"
                            className="btn-mini"
                            disabled={isSelf || isBusy}
                            onClick={() => handleToggle(item, "is_active")}
                          >
                            {item.is_active ? "Disable" : "Activate"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {passwordTarget && (
        <div
          className="modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="reset-pw-title"
          onClick={(e) => {
            if (e.target === e.currentTarget && !resetSaving) {
              setPasswordTarget(null);
            }
          }}
        >
          <div className="modal-card modal-card-sm">
            <div className="modal-header">
              <div>
                <h2 id="reset-pw-title">Change Password</h2>
                <p className="muted">Set a new password for @{passwordTarget.username}</p>
              </div>
              <button
                type="button"
                className="modal-close"
                onClick={() => setPasswordTarget(null)}
                disabled={resetSaving}
                aria-label="Close password modal"
              >
                ×
              </button>
            </div>

            {resetError && <div className="alert alert-error">{resetError}</div>}

            <form className="auth-form" onSubmit={handleResetPasswordSubmit} noValidate>
              <div className="field">
                <label htmlFor="admin-reset-pw">New Password</label>
                <PasswordInput
                  id="admin-reset-pw"
                  value={resetPassword}
                  onChange={(e) => setResetPassword(e.target.value)}
                  placeholder="At least 6 characters"
                  disabled={resetSaving}
                />
              </div>
              <div className="field">
                <label htmlFor="admin-reset-pw-confirm">Confirm New Password</label>
                <PasswordInput
                  id="admin-reset-pw-confirm"
                  value={resetConfirm}
                  onChange={(e) => setResetConfirm(e.target.value)}
                  placeholder="Re-enter new password"
                  disabled={resetSaving}
                />
              </div>
              <div className="modal-footer">
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => setPasswordTarget(null)}
                  disabled={resetSaving}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={resetSaving}
                >
                  {resetSaving ? "Saving..." : "Update Password"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
