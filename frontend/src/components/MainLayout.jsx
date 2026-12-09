import { useCallback, useEffect, useState } from "react";
import logoImg from "../assets/logo.jpg";
import { fetchOnlineStaffCounts, fetchOrderQueue, logoutUser } from "../api/auth.js";

const ONLINE_POLL_MS = 20000;

/** Two short beeps so a cashier hears a new online order from another room. */
function playNewOrderSound() {
  try {
    const AudioCtor = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtor) return;
    const ctx = new AudioCtor();
    [0, 0.25].forEach((offset) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = 880;
      gain.gain.value = 0.15;
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + offset);
      osc.stop(ctx.currentTime + offset + 0.15);
    });
    setTimeout(() => ctx.close(), 1000);
  } catch {
    // Browsers may block sound until the cashier taps the page once.
  }
}

function getInitials(user) {
  const full = `${user?.first_name || ""} ${user?.last_name || ""}`.trim();
  if (full) {
    return full
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("");
  }
  return (user?.username || "U").slice(0, 2).toUpperCase();
}

const NAV_ICONS = {
  dashboard: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </svg>
  ),
  pos: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="9" cy="21" r="1" />
      <circle cx="20" cy="21" r="1" />
      <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
    </svg>
  ),
  online: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <rect x="5" y="2" width="14" height="20" rx="2" />
      <line x1="12" y1="18" x2="12" y2="18" />
      <path d="M9 7h6" />
    </svg>
  ),
  queue: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="9" />
      <polyline points="12 7 12 12 15 14" />
    </svg>
  ),
  transactions: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 2v20l3-2 3 2 2-2 2 2 3-2 3 2V2l-3 2-3-2-2 2-2-2-3 2-3-2z" />
      <path d="M8 8h8" />
      <path d="M8 12h8" />
      <path d="M8 16h5" />
    </svg>
  ),
  products: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
      <polyline points="3.27 6.96 12 12.01 20.73 6.96" />
      <line x1="12" y1="22.08" x2="12" y2="12" />
    </svg>
  ),
  settings: (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  ),
  "sales-reports": (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="8" y1="13" x2="16" y2="13" />
      <line x1="8" y1="17" x2="16" y2="17" />
      <polyline points="10 9 9 9 8 9" />
    </svg>
  ),
};

export default function MainLayout({
  user,
  activeSection,
  onSelectSection,
  onLogout,
  children,
}) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [confirmLogoutOpen, setConfirmLogoutOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [notifications, setNotifications] = useState([]);
  const [queueBadgeCount, setQueueBadgeCount] = useState(0);
  const [onlineBadgeCount, setOnlineBadgeCount] = useState(0);

  // Report reminders for admins: last day of the month (monthly) and every Sunday (weekly).
  useEffect(() => {
    if (user?.role !== "admin") return;
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    const dayKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
    const storageKey = `report-reminder-${dayKey}`;
    try {
      if (localStorage.getItem(storageKey)) return;
    } catch {
      // Storage unavailable: the reminder may show again on reload.
    }
    const tomorrow = new Date(now);
    tomorrow.setDate(now.getDate() + 1);
    let message = "";
    if (tomorrow.getMonth() !== now.getMonth()) {
      message = "Last day of the month: don't forget to download the monthly report (Sales Reports > Download PDF).";
    } else if (now.getDay() === 0) {
      message = "End of the week: don't forget to download the weekly report (Sales Reports > Download PDF).";
    }
    if (message) {
      // Wait until the toast listener is mounted, otherwise the message is missed.
      const timer = setTimeout(() => {
        try {
          localStorage.setItem(storageKey, "1");
        } catch {
          // ignore
        }
        window.dispatchEvent(new CustomEvent("app-toast", { detail: { message, type: "info" } }));
      }, 800);
      return () => clearTimeout(timer);
    }
  }, [user?.role]);

  // Online orders waiting for a payment check: badge on the nav item, and a sound when one is new.
  useEffect(() => {
    let lastPending = null;
    let cancelled = false;
    async function poll() {
      try {
        const counts = await fetchOnlineStaffCounts();
        if (cancelled) return;
        const pending = counts?.pending || 0;
        setOnlineBadgeCount(pending);
        if (lastPending !== null && pending > lastPending) playNewOrderSound();
        lastPending = pending;
      } catch {
        // Ignore transient errors; the badge simply keeps its last value.
      }
    }
    poll();
    const timer = setInterval(poll, ONLINE_POLL_MS);
    // The Online Orders page announces each verify/reject so the badge updates at once.
    window.addEventListener("online-orders-updated", poll);
    return () => {
      cancelled = true;
      clearInterval(timer);
      window.removeEventListener("online-orders-updated", poll);
    };
  }, []);

  const refreshQueueCount = useCallback(async () => {
    try {
      const data = await fetchOrderQueue({ status: "active" });
      const counts = data?.counts || {};
      setQueueBadgeCount((counts.preparing || 0) + (counts.ready || 0));
      // Share with the Orders page so it doesn't poll the same endpoint itself.
      window.dispatchEvent(new CustomEvent("order-queue-counts", { detail: counts }));
    } catch {
      // Ignore transient polling errors in sidebar badge
    }
  }, []);

  useEffect(() => {
    refreshQueueCount();
    const intervalId = setInterval(() => {
      if (document.visibilityState === "visible") {
        refreshQueueCount();
      }
    }, 5000);
    return () => clearInterval(intervalId);
  }, [refreshQueueCount]);

  useEffect(() => {
    function pushToast(message, type = "info") {
      if (!message) return;
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setNotifications((prev) => [...prev, { id, type, message }]);
      setTimeout(() => {
        setNotifications((prev) => prev.filter((item) => item.id !== id));
      }, 5000);
    }

    function handleQueueNotification(event) {
      const { type, order } = event.detail || {};
      if (!order) return;
      const customer = order.customer_name || "Customer";
      const code = String(order.reference || "").split("-").pop() || order.reference;
      const message =
        type === "ready"
          ? `Order #${code} for ${customer} is ready for pick up.`
          : `Order #${code} for ${customer} has been Served!`;
      pushToast(message, type || "served");
      refreshQueueCount();
    }

    function handleAppToast(event) {
      const { message, type } = event.detail || {};
      pushToast(message, type || "info");
    }

    function handleQueueCounts(event) {
      const counts = event.detail || {};
      setQueueBadgeCount((counts.preparing || 0) + (counts.ready || 0));
    }

    window.addEventListener("order-queue-notify", handleQueueNotification);
    window.addEventListener("app-toast", handleAppToast);
    window.addEventListener("order-queue-updated", refreshQueueCount);
    window.addEventListener("order-queue-counts", handleQueueCounts);
    return () => {
      window.removeEventListener("order-queue-notify", handleQueueNotification);
      window.removeEventListener("app-toast", handleAppToast);
      window.removeEventListener("order-queue-updated", refreshQueueCount);
      window.removeEventListener("order-queue-counts", handleQueueCounts);
    };
  }, [refreshQueueCount]);

  useEffect(() => {
    if (!confirmLogoutOpen) return undefined;
    function handleKeyDown(event) {
      if (event.key === "Escape" && !loggingOut) {
        setConfirmLogoutOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [confirmLogoutOpen, loggingOut]);

  const isAdmin = user?.role === "admin";
  const displayName =
    `${user?.first_name || ""} ${user?.last_name || ""}`.trim() ||
    user?.username ||
    "User";

  const navItems = [
    ...(isAdmin
      ? [{ id: "dashboard", label: "Dashboard", icon: NAV_ICONS.dashboard }]
      : []),
    { id: "pos", label: "Orders", icon: NAV_ICONS.pos },
    { id: "queue", label: "Order Queue", icon: NAV_ICONS.queue },
    { id: "online", label: "Online Orders", icon: NAV_ICONS.online },
    { id: "transactions", label: "Transactions", icon: NAV_ICONS.transactions },
    ...(isAdmin
      ? [
          { id: "products", label: "Products", icon: NAV_ICONS.products },
          { id: "sales-reports", label: "Sales Reports", icon: NAV_ICONS["sales-reports"] },
          { id: "settings", label: "Settings", icon: NAV_ICONS.settings },
        ]
      : []),
  ];

  const activeItem = navItems.find((item) => item.id === activeSection) || navItems[0];

  async function handleLogout() {
    setLoggingOut(true);
    try {
      sessionStorage.removeItem("hotdog_pos_cart");
    } catch {
      // Ignore storage errors
    }
    await logoutUser();
    onLogout();
  }

  return (
    <div className="app-shell">
      {sidebarOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={`sidebar ${sidebarOpen ? "is-open" : ""}`}
        aria-label="Sidebar navigation"
      >
        <div className="sidebar-header">
          <div className="brand-mark">
            <img src={logoImg} alt="Hotdog ni BESH" className="brand-logo" />
          </div>
          <div>
            <span className="brand-name">Hotdog ni Besh</span>
            <span className="brand-sub">
              {isAdmin ? "Admin" : "Cashier Terminal"}
            </span>
          </div>
        </div>

        <nav className="sidebar-nav">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-link ${activeSection === item.id ? "is-active" : ""}`}
              onClick={() => {
                onSelectSection(item.id);
                setSidebarOpen(false);
              }}
            >
              <span className="nav-icon" aria-hidden="true">
                {item.icon}
              </span>
              <span>{item.label}</span>
              {item.id === "online" && onlineBadgeCount > 0 && (
                <span className="nav-badge" aria-label={`${onlineBadgeCount} online orders to check`}>
                  {onlineBadgeCount}
                </span>
              )}
              {item.id === "queue" && queueBadgeCount > 0 && (
                <span className="nav-badge" aria-label={`${queueBadgeCount} pending orders`}>
                  {queueBadgeCount}
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-account-card">
            <div className="profile-chip">
              <div
                className={`avatar avatar-sm ${isAdmin ? "" : "avatar-cashier"}`}
                aria-hidden="true"
              >
                {getInitials(user)}
              </div>
              <div className="profile-chip-meta">
                <strong>{displayName}</strong>
                <span>
                  @{user?.username} · {isAdmin ? "Admin" : "Cashier"}
                </span>
              </div>
            </div>

            <button
              type="button"
              className="btn btn-danger btn-sm sidebar-logout-btn"
              onClick={() => setConfirmLogoutOpen(true)}
              disabled={loggingOut}
            >
              Logout
            </button>
          </div>
        </div>
      </aside>

      <div className="workspace-col">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="menu-btn"
              onClick={() => setSidebarOpen((prev) => !prev)}
              aria-label="Toggle navigation menu"
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2">
                <line x1="3" y1="6" x2="21" y2="6" />
                <line x1="3" y1="12" x2="21" y2="12" />
                <line x1="3" y1="18" x2="21" y2="18" />
              </svg>
            </button>
            <div>
              <h1 className="topbar-title">{activeItem.label}</h1>
              <p className="topbar-subtitle">
                {new Date().toLocaleDateString(undefined, {
                  weekday: "long",
                  month: "short",
                  day: "numeric",
                  year: "numeric",
                })}
              </p>
            </div>
          </div>
          {activeSection === "pos" && (
            <div className="topbar-actions">
              <button
                type="button"
                className="pos-queue-icon-btn"
                onClick={() => onSelectSection("queue")}
                title={
                  queueBadgeCount > 0
                    ? `Order Queue (${queueBadgeCount} pending)`
                    : "Order Queue"
                }
                aria-label={
                  queueBadgeCount > 0
                    ? `Open Order Queue, ${queueBadgeCount} pending`
                    : "Open Order Queue"
                }
              >
                {NAV_ICONS.queue}
                {queueBadgeCount > 0 && (
                  <span className="pos-queue-icon-badge">{queueBadgeCount}</span>
                )}
              </button>
            </div>
          )}
        </header>

        <main className="main-content">{children}</main>
      </div>

      {notifications.length > 0 && (
        <div className="queue-toast-stack" role="status" aria-live="polite">
          {notifications.map((note) => (
            <div
              key={note.id}
              className={`queue-toast ${note.type === "ready" ? "is-ready" : "is-served"}`}
            >
              <span className="queue-toast-dot" aria-hidden="true" />
              <span className="queue-toast-text">{note.message}</span>
              <button
                type="button"
                className="queue-toast-close"
                onClick={() =>
                  setNotifications((prev) => prev.filter((item) => item.id !== note.id))
                }
                aria-label="Dismiss notification"
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}

      {confirmLogoutOpen && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !loggingOut) {
              setConfirmLogoutOpen(false);
            }
          }}
        >
          <section
            className="modal-card"
            role="dialog"
            aria-modal="true"
            aria-labelledby="logout-modal-title"
          >
            <div className="modal-header">
              <h2 id="logout-modal-title">Confirm Logout</h2>
              <button
                type="button"
                className="modal-close"
                onClick={() => setConfirmLogoutOpen(false)}
                disabled={loggingOut}
                aria-label="Close logout confirmation"
              >
                ×
              </button>
            </div>

            <p className="muted" style={{ margin: "4px 0 18px" }}>
              Are you sure you want to log out of{" "}
              <strong>@{user?.username || "your account"}</strong>?
            </p>

            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setConfirmLogoutOpen(false)}
                disabled={loggingOut}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger"
                onClick={handleLogout}
                disabled={loggingOut}
                autoFocus
              >
                {loggingOut ? "Signing out..." : "Yes, Logout"}
              </button>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
