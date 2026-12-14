import type { ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { api, chooseWorkspace } from "../api";
import { useSession } from "../hooks";

const NAV = [
  { to: "/films", label: "Films" },
  { to: "/features", label: "Features" },
  { to: "/docs", label: "Docs" },
  { to: "/planner", label: "Launch planner" },
  { to: "/runners", label: "Runners" },
  { to: "/brand", label: "Brand & look" },
  { to: "/connect", label: "Connect your agent" },
  { to: "/settings", label: "Settings" },
];

export function Brandmark() {
  return (
    <Link to="/" className="brandmark" aria-label="product-film-ai home">
      <span className="y">▶</span>
      <span>product-film-ai</span>
    </Link>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const { me, brand, setBrandId, refresh } = useSession();
  const nav = useNavigate();
  const logout = async () => {
    await api("auth/logout", { method: "POST" });
    chooseWorkspace(null);
    await refresh();
    nav("/");
  };
  return (
    <div className="shell">
      <aside className="side">
        <Brandmark />
        <nav aria-label="Main">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} className={({ isActive }) => (isActive ? "active" : "")}>
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="foot">
          {me && me.workspaces.length > 1 && (
            <label className="field">
              Workspace
              <select className="select" aria-label="Workspace" value={me.workspace.id} onChange={async (e) => { chooseWorkspace(Number(e.target.value)); await refresh(); }}>
                {me.workspaces.map((w) => (
                  <option key={w.id} value={w.id}>{w.name}</option>
                ))}
              </select>
            </label>
          )}
          {me && me.brands.length > 1 && (
            <label className="field">
              Brand
              <select className="select" value={brand?.id} onChange={(e) => setBrandId(Number(e.target.value))}>
                {me.brands.map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </label>
          )}
          {brand && <div>Brand: <b style={{ color: "var(--ink)" }}>{brand.name}</b></div>}
          <div title={me?.email}>{me?.email}</div>
                    {!me?.localMode && <button className="btn small" onClick={logout}>Sign out</button>}
        </div>
      </aside>
      {/* Keyed by workspace: switching remounts the page, so it loads the other workspace's data. */}
      <main className="main" key={me?.workspace.id ?? 0}>{children}</main>
    </div>
  );
}
