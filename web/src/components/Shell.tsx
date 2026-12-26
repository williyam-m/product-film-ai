import { Button, Select } from "../ui/controls";
import type { ReactNode } from "react";
import { ChevronDown, LogOut, Palette, Plug, Settings, Terminal } from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";
import { api, chooseWorkspace } from "../api";
import { useSession } from "../hooks";
import Navigation from "./Navigation";
import { useDeviceName } from "../deviceName";

const NAV = [
  ["/films", "Films"], ["/paths", "Learning paths"], ["/features", "Features"],
  ["/docs", "Docs"], ["/planner", "Launch planner"],
];

const TOOLS = [
  { to: "/brand", label: "Brand & look", icon: Palette },
  { to: "/connect", label: "Connect your agent", icon: Plug },
  { to: "/runners", label: "Runners", icon: Terminal },
  { to: "/settings", label: "Settings", icon: Settings },
];

function WorkspaceMenu() {
  const { me, brand, setBrandId, refresh, toast } = useSession();
  const device = useDeviceName(me);
  const logout = async () => {
    try {
      await api("auth/logout", { method: "POST" });
      chooseWorkspace(null);
      window.location.replace("/");
    } catch (e) {
      toast((e as Error).message);
    }
  };
  return <>
    <div className="account">
      <strong>{me?.localMode ? device.name : me?.workspace.name}</strong>
      <span>{me?.localMode ? "Local workspace" : me?.email}</span>
      {me?.localMode && me.brands.length === 1 && <span>Brand · {brand?.name}</span>}
      {me && me.workspaces.length > 1 && (
        <label className="field">Workspace
          <Select aria-label="Workspace" value={me.workspace.id} onChange={async e => {
            chooseWorkspace(Number(e.target.value));
            await refresh();
          }}>
            {me.workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}
          </Select>
        </label>
      )}
      {me && me.brands.length > 1 && (
        <label className="field">Brand
          <Select value={brand?.id} onChange={e => setBrandId(Number(e.target.value))}>
            {me.brands.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
          </Select>
        </label>
      )}
    </div>
    <nav aria-label="Workspace tools">
      {TOOLS.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to}><Icon size={17} /> {label}</NavLink>)}
    </nav>
    {!me?.localMode && <Button variant="ghost" onClick={logout}><LogOut size={16} /> Sign out</Button>}
  </>;
}

export default function Shell({ children }: { children: ReactNode }) {
  const { me, brand } = useSession();
  const { pathname } = useLocation();
  const device = useDeviceName(me);
  const name = me?.localMode ? device.name : brand?.name || me?.workspace.name || "Workspace";
  return (
    <div className="shell">
      <a className="skip" href="#content">Skip to content</a>
      <Navigation menu={<WorkspaceMenu />} label={<>
        <span className="avatar">{Array.from(name)[0]}</span>
        <span className="workspace-name" title={name}>{name}</span><ChevronDown size={15} />
      </>}>
        {NAV.map(([to, label]) => <NavLink key={to} to={to}
          className={({ isActive }) => isActive || (to === "/films" && pathname.startsWith("/studio/")) ? "active" : ""}>
          {label}
        </NavLink>)}
      </Navigation>
      {/* Switching workspaces remounts the page to load the new workspace's data. */}
      <main id="content" className="main" key={me?.workspace.id ?? 0}>{children}</main>
    </div>
  );
}
