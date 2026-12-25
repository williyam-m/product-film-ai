import { Notice } from "./ui/Surfaces";
import { Button } from "./ui/controls";
import { Component, lazy, Suspense, useCallback, useEffect, useMemo, useState, type ReactElement } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api, ApiError, chooseWorkspace, currentWorkspace, type Me } from "./api";
import { SessionContext } from "./hooks";
import Shell from "./components/Shell";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Films from "./pages/Films";
import Features from "./pages/Features";
import Docs from "./pages/Docs";
import Planner from "./pages/Planner";
import Runners from "./pages/Runners";
import Brand from "./pages/Brand";
import Settings from "./pages/Settings";
import Device from "./pages/Device";
import AgentApprove from "./pages/AgentApprove";
import Connect from "./pages/Connect";

const Studio = lazy(() => import("./pages/Studio"));
const Paths = lazy(() => import("./pages/Paths"));

// Tabs may outlive a deployment. Keep navigation usable if a versioned route chunk is gone.
class WorkspacePage extends Component<{ children: ReactElement }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <Notice tone="error" role="alert">
      This page could not open. <Button size="small" onClick={() => location.reload()}>Reload page</Button>
    </Notice>;
    return <Suspense fallback={<p role="status">Loading…</p>}>{this.props.children}</Suspense>;
  }
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [brandId, setBrandId] = useState<number | null>(() => {
    try { return Number(localStorage.getItem("pfa.brand")) || null; } catch { return null; }
  });
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const loc = useLocation();

  const refresh = useCallback(async () => {
    try {
      const m = await api<Me>("me");
      // A workspace you left or were removed from is no longer yours to pick: the server fell back to your first.
      const chosen = currentWorkspace();
      if (chosen && Number(chosen) !== m.workspace.id) chooseWorkspace(null);
      setMe(m);
    } catch (e) {
      if (!(e instanceof ApiError) || (e.status !== 401 && e.status !== 403)) console.error(e);
      setMe(null);
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const toast = useCallback((msg: string) => {
    setToastMsg(msg);
    window.setTimeout(() => setToastMsg(null), 2600);
  }, []);

  const brand = useMemo(() => {
    if (!me) return null;
    return me.brands.find((b) => b.id === brandId) ?? me.brands[0] ?? null;
  }, [me, brandId]);

  const session = useMemo(
    () => ({
      me,
      brand,
      setBrandId: (id: number) => {
        try { localStorage.setItem("pfa.brand", String(id)); } catch { /* Use the selection for this session. */ }
        setBrandId(id);
      },
      refresh,
      toast,
    }),
    [me, brand, refresh, toast],
  );

  if (!ready) return null;
  const authed = (el: ReactElement) => (me ? <Shell><WorkspacePage key={loc.pathname}>{el}</WorkspacePage></Shell> :
    <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />);

  return (
    <SessionContext.Provider value={session}>
      <Routes>
        {/* Local mode (the default): no sign-in, so the app opens straight on the films. */}
        <Route path="/" element={me?.localMode ? <Navigate to="/films" replace /> : <Landing />} />
        <Route path="/login" element={me?.localMode ? <Navigate to="/films" replace /> : <Login />} />
        <Route path="/agent/approve" element={<AgentApprove />} />
        <Route path="/device" element={authed(<Device />)} />
        <Route path="/films" element={authed(<Films />)} />
        <Route path="/paths/:pathId?" element={authed(<Paths />)} />
        <Route path="/studio/:filmId" element={authed(<Studio />)} />
        <Route path="/features" element={authed(<Features />)} />
        <Route path="/docs" element={authed(<Docs />)} />
        <Route path="/planner" element={authed(<Planner />)} />
        <Route path="/runners" element={authed(<Runners />)} />
        <Route path="/brand" element={authed(<Brand />)} />
        <Route path="/connect" element={authed(<Connect />)} />
        <Route path="/settings" element={authed(<Settings />)} />
        <Route path="*" element={<Navigate to={me ? "/films" : "/"} replace />} />
      </Routes>
      {toastMsg && <div className="toast" role="status">{toastMsg}</div>}
    </SessionContext.Provider>
  );
}
