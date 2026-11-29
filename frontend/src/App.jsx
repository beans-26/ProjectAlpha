import { useCallback, useEffect, useState } from "react";
import logoImg from "./assets/logo.jpg";
import { fetchCurrentUser } from "./api/auth.js";
import { ProductsView, TransactionsView } from "./components/CatalogViews.jsx";
import DashboardPage from "./components/DashboardPage.jsx";
import LoginForm from "./components/LoginForm.jsx";
import MainLayout from "./components/MainLayout.jsx";
import POSPage from "./components/POSPage.jsx";
import SalesReportsPage from "./components/SalesReportsPage.jsx";
import SettingsPage from "./components/SettingsPage.jsx";

function getRoleTarget(user) {
  if (!user) return "/login";
  return user.redirect_to || (user.role === "admin" ? "/admin" : "/cashier");
}

function normalizePath(pathname) {
  const clean = (pathname || "").replace(/^#/, "");
  if (clean.startsWith("/admin")) return clean.startsWith("/admin/") ? clean : "/admin";
  if (clean.startsWith("/cashier")) return clean.startsWith("/cashier/") ? clean : "/cashier";
  return "/login";
}

function extractSection(path) {
  const parts = path.split("/").filter(Boolean);
  // e.g. /admin/products -> "products", /cashier/transactions -> "transactions"
  return parts[1] || null;
}

function getCurrentRoute() {
  if (window.location.hash) {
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
    const targetHash = `#${normalized}`;
    if (window.location.hash !== targetHash || window.location.pathname !== "/") {
      const targetUrl = `/${targetHash}`;
      if (replace) {
        window.history.replaceState(null, "", targetUrl);
      } else {
        window.history.pushState(null, "", targetUrl);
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
          setActiveSection(restoredSection && ["pos", "transactions"].includes(restoredSection) ? restoredSection : "pos");
        } else if (restoredSection) {
          setActiveSection(restoredSection);
        }
        const roleTarget = getRoleTarget(currentUser);
        const requested = getCurrentRoute();
        if (
          requested === "/login" ||
          (requested === "/admin" && currentUser.role !== "admin")
        ) {
          navigate(roleTarget, true);
        }
      } catch {
        if (!active) return;
        setUser(null);
        navigate("/login", true);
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

    if (!user && path !== "/login") {
      navigate("/login", true);
      return;
    }

    if (user) {
      if (path === "/login") {
        navigate(getRoleTarget(user), true);
      } else if (path === "/admin" && user.role !== "admin") {
        navigate("/cashier", true);
      }
    }
  }, [bootstrapping, user, path, navigate]);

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
        <div className="ambient-glow ambient-glow-1" aria-hidden="true" />
        <div className="ambient-glow ambient-glow-2" aria-hidden="true" />

        <section className="auth-card" aria-label="Authentication Portal">
          <div className="brand-row">
            <div className="brand-mark">
              <img src={logoImg} alt="Hotdog ni BESH" className="brand-logo" />
            </div>
            <span className="brand-name">Hotdog ni Besh</span>
          </div>

          <LoginForm
            onSuccess={({ user: nextUser, redirect_to: redirectTo }) => {
              setUser(nextUser);
              setActiveSection(nextUser?.role === "admin" ? "dashboard" : "pos");
              navigate(redirectTo || getRoleTarget(nextUser));
            }}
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
        const targetHash = `#${base}/${section}`;
        if (window.location.hash !== targetHash) {
          window.history.replaceState(null, "", `/${targetHash}`);
        }
      }}
      onLogout={() => {
        setUser(null);
        setActiveSection("dashboard");
        navigate("/login", true);
      }}
    >
      {activeSection === "pos" ? (
        <POSPage />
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
        <POSPage />
      )}
    </MainLayout>
  );
}
