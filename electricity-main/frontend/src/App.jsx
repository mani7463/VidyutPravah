import React, { useCallback, useMemo, useState } from "react";
import { loadStoredSession } from "./services/apiClient";
import { AuthService } from "./services/authService";
import { LoginPage } from "./pages/LoginPage";
import { Topbar } from "./components/layout/Topbar";
import { CustomerDashboard } from "./pages/CustomerDashboard";
import { EmployeeDashboard } from "./pages/EmployeeDashboard";
import { AdminDashboard } from "./pages/AdminDashboard";
import { ToastContainer } from "./components/ui/ToastContainer";
import {
  ActivityIcon,
  BoltIcon,
  BriefcaseIcon,
  ListIcon,
  MapPinIcon,
  ShieldIcon,
  UsersIcon,
  WrenchIcon,
} from "./components/Icons";

function defaultTabForRole(role) {
  if (role === "administrator") return "forecast";
  if (role === "employee") return "assignments";
  return "complaints";
}

export default function App() {
  const [session, setSession] = useState(() => loadStoredSession());
  const [activeTab, setActiveTab] = useState(() =>
    session?.role ? defaultTabForRole(session.role) : "forecast"
  );
  const [toasts, setToasts] = useState([]);

  const addToast = useCallback((message, type = "success") => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  const handleLoginSuccess = (authSession, roleLabel) => {
    setSession(authSession);
    setActiveTab(defaultTabForRole(authSession.role));
    addToast(
      `Signed in as ${roleLabel} (${authSession.user?.name || authSession.user?.id}).`,
      "success"
    );
  };

  const handleLogout = () => {
    AuthService.logout();
    setSession(null);
    addToast("Signed out cleanly.", "success");
  };

  const navItems = useMemo(() => {
    if (!session) return [];
    if (session.role === "administrator") {
      return [
        { key: "forecast", label: "Demand Forecasting", icon: ActivityIcon },
        { key: "map", label: "Live Grid Map", icon: MapPinIcon },
        { key: "staff", label: "Staff Roster", icon: UsersIcon },
        { key: "rag", label: "Knowledge & Docs", icon: ShieldIcon },
        { key: "complaints", label: "Complaints", icon: ListIcon },
        { key: "agents", label: "AI Agents & Evals", icon: BoltIcon },
        { key: "assets", label: "Assets & Audit", icon: BriefcaseIcon },
      ];
    }
    if (session.role === "employee") {
      return [
        { key: "assignments", label: "My Assignments", icon: ListIcon },
        { key: "tasks", label: "My Tasks", icon: WrenchIcon },
        { key: "outages", label: "Outage Verification", icon: ShieldIcon },
      ];
    }
    return [
      { key: "complaints", label: "My Complaints", icon: ListIcon },
      { key: "assistant", label: "AI Assistant", icon: BoltIcon },
    ];
  }, [session]);

  return (
    <>
      {!session || !session.user ? (
        <LoginPage onLoginSuccess={handleLoginSuccess} />
      ) : (
        <div className="app-shell">
          <Topbar
            role={session.role}
            userName={session.user.name || session.user.id}
            onLogout={handleLogout}
            navItems={navItems}
            activeTab={activeTab}
            onSelectTab={setActiveTab}
          />

          <main className="main-container">
            {session.role === "customer" && (
              <CustomerDashboard
                user={session.user}
                activeTab={activeTab}
                onToast={addToast}
              />
            )}
            {session.role === "employee" && (
              <EmployeeDashboard
                user={session.user}
                activeTab={activeTab}
                onToast={addToast}
              />
            )}
            {session.role === "administrator" && (
              <AdminDashboard
                user={session.user}
                activeTab={activeTab}
                onChangeTab={setActiveTab}
                onToast={addToast}
              />
            )}
          </main>

          <footer className="app-footer">
            VidyutPravah — Smart Electricity Distribution, Demand Forecasting &amp; Consumer Service Assistant
          </footer>
        </div>
      )}

      <ToastContainer toasts={toasts} />
    </>
  );
}
