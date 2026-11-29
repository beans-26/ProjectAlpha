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
  const [newEmail, setNewEmail] = useState("");
  const [newFirstName, setNewFirstName] = useState("");
  const [newLastName, setNewLastName] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [createErrors, setCreateErrors] = useState({});

  const loadDirectory = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchAdminUsers();
      setUsers(data.users || []);
      setStats(
        data.stats || { total: 0, active: 0, admins: 0, cashiers: 0 }
      );
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Failed to load user directory.",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDirectory();
  }, [loadDirectory]);

  async function handleToggle(targetUser, field) {
    setBusyId(targetUser.id);
    setNotice({ type: "", text: "" });
    try {
      await updateAdminUser(targetUser.id, { [field]: !targetUser[field] });
      await loadDirectory();
      setNotice({
        type: "info",
        text: `Updated @${targetUser.username}.`,
      });
    } catch (err) {
      setNotice({
        type: "error",
        text: err.message || "Could not update user.",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreateUser(event) {
    event.preventDefault();
    setCreateErrors({});
    setNotice({ type: "", text: "" });

    const nextErrors = {};
    if (!newUsername.trim()) nextErrors.username = "Username is required.";
    if (!newEmail.trim()) nextErrors.email = "Email is required.";
    if (!newPassword) nextErrors.password = "Password is required.";
    if (Object.keys(nextErrors).length > 0) {
      setCreateErrors(nextErrors);
      return;
    }

    setCreating(true);
    try {
      await createAdminUser({
        username: newUsername.trim(),
        email: newEmail.trim(),
        password: newPassword,
        firstName: newFirstName.trim(),
        lastName: newLastName.trim(),
        isStaff: false,
      });
      setNewUsername("");
      setNewEmail("");
      setNewFirstName("");
      setNewLastName("");
      setNewPassword("");
      setShowCreate(false);
      setNotice({
        type: "info",
        text: "New cashier account created.",
      });
      await loadDirectory();
    } catch (err) {
      if (err instanceof ApiError) {
        setCreateErrors(err.fieldErrors);
        setNotice({ type: "error", text: err.message });
      } else {
        setNotice({ type: "error", text: "Failed to create account." });
      }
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
          <div className="topbar-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setShowCreate((prev) => !prev)}
            >
              {showCreate ? "Close form" : "+ New cashier"}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={loadDirectory}
              disabled={loading}
            >
              Refresh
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
            <div className="two-col">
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
              <div className="field">
                <label htmlFor="admin-new-email" className="field-label">
                  Email
                </label>
                <input
                  id="admin-new-email"
                  type="email"
                  className={`input ${createErrors.email ? "has-error" : ""}`}
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="jane@example.com"
                  disabled={creating}
                />
                {createErrors.email && (
                  <p className="field-error">{createErrors.email}</p>
                )}
              </div>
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
            <p className="muted">Loading accounts...</p>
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
                      {item.email || "—"} · Joined{" "}
                      {item.date_joined
                        ? new Date(item.date_joined).toLocaleDateString()
                        : "—"}
                    </span>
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
                  <td colSpan="5" className="table-empty">
                    Loading accounts...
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
                          <span>{item.email || "—"}</span>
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
    </div>
  );
}
