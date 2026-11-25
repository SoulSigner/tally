import { LogOut } from "lucide-react";
import { NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthProvider";

const NAV_ITEMS = [
  { to: "/analysis", label: "分析工作台" },
  { to: "/governance", label: "治理中心" },
  { to: "/evaluation", label: "评测面板" },
];

export default function AppShell() {
  const { token, user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  if (!token || !user) {
    // Keep the requested run so a fresh login lands on the deep link again.
    const requested = `${location.pathname}${location.search}`;
    const target =
      requested === "/analysis" || requested === ""
        ? "/login"
        : `/login?next=${encodeURIComponent(requested)}`;
    return <Navigate to={target} replace />;
  }

  const handleLogout = async (): Promise<void> => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand-mark" aria-hidden="true">
            T
          </span>
          <div>
            <strong>Tally</strong>
            <span className="topbar__tagline">收入对账 · 口径治理</span>
          </div>
        </div>
        <nav className="topbar__nav" aria-label="主导航">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => (isActive ? "nav-link nav-link--active" : "nav-link")}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="topbar__meta">
          <span className="chip" title="当前租户">
            {user.tenant_id}
          </span>
          <span className="topbar__role">{user.role}</span>
          <button type="button" className="button button--ghost" onClick={handleLogout}>
            <LogOut size={16} aria-hidden="true" />
            退出
          </button>
        </div>
      </header>
      <main id="main-content" className="page" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="page-footer">
        Tally · 本地演示，纯合成数据 · 查询经 AST Guard、只读角色与 RLS 三层治理
      </footer>
    </div>
  );
}
