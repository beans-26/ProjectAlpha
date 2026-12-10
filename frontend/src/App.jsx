import { useCallback, useEffect, useState } from "react";
import logoImg from "./assets/logo.jpg";
import { fetchCurrentUser } from "./api/auth.js";
import { ProductsView, TransactionsView } from "./components/CatalogViews.jsx";
import DashboardPage from "./components/DashboardPage.jsx";
import LoginForm from "./components/LoginForm.jsx";
import MainLayout from "./components/MainLayout.jsx";
import OnlineFlow from "./online/OnlineFlow.jsx";
import OrderQueuePage from "./components/OrderQueuePage.jsx";
import OnlineOrdersPage from "./components/OnlineOrdersPage.jsx";
import POSPage from "./components/POSPage.jsx";
import SalesReportsPage from "./components/SalesReportsPage.jsx";
import SettingsPage from "./components/SettingsPage.jsx";

/** Customer pages: no login needed, so they never redirect to the staff login. */
function isPublicPath(path) {
  return path === "/order" || path.startsWith("/order/") || path.startsWith("/track/") || path === "/privacy";
}

function getRoleTarget(user) {
  if (!user) return "/login";
  return user.role === "admin" ? "/admin/dashboard" : "/cashier/pos";
}

function normalizePath(pathname) {
  const clean = (pathname || "").replace(/^#/, "");
  if (isPublicPath(clean)) return clean;
  if (clean.startsWith("/admin")) {
    return clean === "/admin" || clean === "/admin/" ? "/admin/dashboard" : clean;
  }
  if (clean.startsWith("/cashier")) {
    return clean === "/cashier" || clean === "/cashier/" ? "/cashier/pos" : clean;
  }
  return "/login";
}

function extractSection(path) {
  const parts = path.split("/").filter(Boolean);
  // e.g. /admin/products -> "products", /cashier/transactions -> "transactions"
  return parts[1] || null;
}

function getCurrentRoute() {
  if (window.location.hash && window.location.hash.startsWith("#/")) {
    return normalizePath(window.location.hash);
  }
  return normalizePath(window.location.pathname);
}

export default function App() {
  const [user, setUser] = useState(null);
  const [path, setPath] = useState(() => getCurrentRoute());
  const [activeSection, setActiveSection] = useState(() => {
    const sec = extractSection(getCurrentRoute());
    return sec || "dashboard";
  });
  const [bootstrapping, setBootstrapping] = useState(true);

  useEffect(() => {
    document.documentElement.dataset.theme = "light";
  }, []);

  const navigate = useCallback((nextPath, replace = false) => {
    const normalized = normalizePath(nextPath);
    if (window.location.pathname !== normalized || window.location.hash) {
      if (replace) {
        window.history.replaceState(null, "", normalized);
      } else {
        window.history.pushState(null, "", normalized);
      }
    }
    setPath(normalized);
    const sec = extractSection(normalized);
    if (sec) setActiveSection(sec);
  }, []);

  useEffect(() => {
    function handleRouteChange() {
      const route = getCurrentRoute();
      setPath(route);
      const sec = extractSection(route);
      if (sec) setActiveSection(sec);
    }
    window.addEventListener("popstate", handleRouteChange);
    window.addEventListener("hashchange", handleRouteChange);
    return () => {
      window.removeEventListener("popstate", handleRouteChange);
      window.removeEventListener("hashchange", handleRouteChange);
    };
  }, []);

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      try {
        const currentUser = await fetchCurrentUser();
        if (!active) return;
        setUser(currentUser);
        const restoredSection = extractSection(getCurrentRoute());
        if (currentUser.role !== "admin") {
          setActiveSection(restoredSection && ["pos", "queue", "transactions"].includes(restoredSection) ? restoredSection : "pos");
        } else if (restoredSection) {
          setActiveSection(restoredSection);
        }
        const roleTarget = getRoleTarget(currentUser);
        const requested = getCurrentRoute();
        if (
          requested === "/login" ||
          (requested.startsWith("/admin") && currentUser.role !== "admin")
        ) {
          navigate(roleTarget, true);
        } else if (window.location.pathname !== requested || window.location.hash) {
          navigate(requested, true);
        }
      } catch {
        if (!active) return;
        setUser(null);
        if (!isPublicPath(getCurrentRoute())) navigate("/login", true);
      } finally {
        if (active) setBootstrapping(false);
      }
    }

    restoreSession();
    return () => {
      active = false;
    };
  }, [navigate]);

  useEffect(() => {
    if (bootstrapping) return;

    if (!user && path !== "/login" && !isPublicPath(path)) {
      navigate("/login", true);
      return;
    }

    if (user) {
      if (path === "/login") {
        navigate(getRoleTarget(user), true);
      } else if (path.startsWith("/admin") && user.role !== "admin") {
        navigate("/cashier/pos", true);
      }
    }
  }, [bootstrapping, user, path, navigate]);

  if (isPublicPath(path)) {
    return <OnlineFlow path={path} navigate={navigate} />;
  }

  if (bootstrapping) {
    return (
      <main className="page-shell">
        <section className="auth-card">
          <div className="loading-state">
            <span className="spinner spinner-lg" aria-hidden="true" />
            <p>Checking session...</p>
          </div>
        </section>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="page-shell">

        <section className="auth-card" aria-label="Authentication Portal">
          <div className="brand-row">
            <div className="brand-mark">
              <img src={logoImg} alt="Hotdog ni BESH" className="brand-logo" />
            </div>
            <span className="brand-name">Hotdog ni Besh</span>
          </div>

          <LoginForm
            onSuccess={({ user: nextUser }) => {
              setUser(nextUser);
              setActiveSection(nextUser?.role === "admin" ? "dashboard" : "pos");
              navigate(getRoleTarget(nextUser));
            }}
          />
        </section>
      </main>
    );
  }

  if (user.must_change_password) {
    // Weak/default password: the server blocks everything else until it is changed.
    return (
      <main className="auth-shell">
        <section className="auth-card" style={{ maxWidth: 560 }}>
          <h2>Change your password</h2>
          <p>Your current password is too weak (for example a default like "admin"). Set a new one to continue.</p>
          <SettingsPage
            user={{ ...user, role: "cashier" }}
            forcePasswordChange
            onPasswordChanged={() => setUser({ ...user, must_change_password: false })}
          />
        </section>
      </main>
    );
  }

  return (
    <MainLayout
      user={user}
      activeSection={activeSection}
      onSelectSection={(section) => {
        setActiveSection(section);
        const base = user?.role === "admin" ? "/admin" : "/cashier";
        navigate(`${base}/${section}`);
      }}
      onLogout={() => {
        setUser(null);
        setActiveSection("dashboard");
        navigate("/login", true);
      }}
    >
      {activeSection === "pos" ? (
        <POSPage
          onCheckQueue={() => {
            const base = user?.role === "admin" ? "/admin" : "/cashier";
            setActiveSection("queue");
            navigate(`${base}/queue`);
          }}
        />
      ) : activeSection === "queue" ? (
        <OrderQueuePage />
      ) : activeSection === "online" ? (
        <OnlineOrdersPage />
      ) : activeSection === "transactions" ? (
        <TransactionsView />
      ) : activeSection === "products" && user.role === "admin" ? (
        <ProductsView user={user} />
      ) : activeSection === "settings" && user.role === "admin" ? (
        <SettingsPage user={user} />
      ) : activeSection === "sales-reports" && user.role === "admin" ? (
        <SalesReportsPage />
      ) : user.role === "admin" ? (
        <DashboardPage />
      ) : (
        <POSPage
          onCheckQueue={() => {
            setActiveSection("queue");
            navigate("/cashier/queue");
          }}
        />
      )}
    </MainLayout>
  );
}
