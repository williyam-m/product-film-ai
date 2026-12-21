import { useState, type ReactNode } from "react";
import { BookOpen, CalendarDays, Clapperboard, Layers, ListVideo, Menu, Palette, Plug, Settings, Terminal, X } from "lucide-react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { api, chooseWorkspace } from "../api";
import { useSession } from "../hooks";

const NAV = [
  { to: "/films", label: "Films", icon: Clapperboard },
  { to: "/paths", label: "Learning paths", icon: ListVideo },
  { to: "/features", label: "Features", icon: Layers },
  { to: "/docs", label: "Docs", icon: BookOpen },
  { to: "/planner", label: "Launch planner", icon: CalendarDays },
  { to: "/runners", label: "Runners", icon: Terminal },
  { to: "/brand", label: "Brand & look", icon: Palette },
  { to: "/connect", label: "Connect your agent", icon: Plug },
  { to: "/settings", label: "Settings", icon: Settings },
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
  const [open, setOpen] = useState(false);
  const logout = async () => {
    await api("auth/logout", { method: "POST" });
    chooseWorkspace(null);
    await refresh();
    nav("/");
  };
  return (
    <div className="shell">
      <aside className={open ? "side expanded" : "side"}>
        <div className="row between">
          <Brandmark />
          <button className="btn small mobile-nav" aria-label="Toggle navigation" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
        <nav aria-label="Main">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} onClick={() => setOpen(false)} className={({ isActive }) => (isActive ? "active" : "")}>
              <n.icon size={17} aria-hidden="true" /> {n.label}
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
          {brand && <strong>{brand.name}</strong>}
          <div title={me?.email}>{me?.localMode ? "Local workspace" : me?.email}</div>
          {!me?.localMode && <button className="btn small" onClick={logout}>Sign out</button>}
        </div>
      </aside>
      {/* Keyed by workspace: switching remounts the page, so it loads the other workspace's data. */}
      <main className="main" key={me?.workspace.id ?? 0}>{children}</main>
    </div>
  );
}
