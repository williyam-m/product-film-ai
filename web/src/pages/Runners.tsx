import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ago, type Feature, type Runner, type RunnerJob } from "../api";
import StatusPill from "../components/StatusPill";
import { useInterval, useLoad, useSession } from "../hooks";

export default function Runners() {
  const { brand, toast } = useSession();
  const runners = useLoad<Runner[]>("runners");
  const jobs = useLoad<RunnerJob[]>("runner-jobs");
  const feats = useLoad<{ features: Feature[] }>(brand ? `features?brandId=${brand.id}&limit=50` : null);
  const [runner, setRunner] = useState("");
  const [feature, setFeature] = useState("");
  const [agent, setAgent] = useState("claude");
  useInterval(() => { void runners.reload(); void jobs.reload(); }, 5000);

  const queue = async () => {
    try {
      await api("runner-jobs", { body: { runner: runner || undefined, featureIds: [feature], agent, brand: brand?.id } });
      toast("Queued");
      void jobs.reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Runners</h1>
          <p>Record films from anywhere. A runner is any machine with your repo and a coding agent; it picks up requests and records them with its own agent, with nobody at the keyboard.</p>
        </div>
      </div>
      <div className="grid2" style={{ alignItems: "start" }}>
        <div className="card stack">
          <h3>Machines</h3>
          {runners.data?.length === 0 && (
            <div className="stack">
              <p className="muted">No runners yet. On the machine with your repo:</p>
              <pre className="code">{`cd ~/code/your-app\npfa runner            # uses claude / codex / copilot if installed\npfa runner --agent-cmd 'claude -p {prompt}'`}</pre>
            </div>
          )}
          {runners.data?.map((r) => (
            <div key={r.id} className="line">
              <div className="row"><b>{r.name}</b><StatusPill status={r.online ? "ready" : "failed"} /><span className="muted" style={{ fontSize: 12 }}>{r.online ? "online" : `seen ${ago(r.last_seen)}`}</span></div>
              <div className="muted" style={{ fontSize: 13 }}>Agents: {r.agents.join(", ") || "none"} · {r.repos.join(", ")}</div>
            </div>
          ))}
        </div>
        <div className="card stack">
          <h3>Ask for a film</h3>
          <select className="select" value={runner} onChange={(e) => setRunner(e.target.value)} aria-label="Runner">
            <option value="">Only runner</option>
            {runners.data?.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          <select className="select" value={feature} onChange={(e) => setFeature(e.target.value)} aria-label="Feature">
            <option value="">Choose a feature</option>
            {feats.data?.features.map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}
          </select>
          <select className="select" value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent">
            <option value="claude">Claude Code</option><option value="codex">Codex</option><option value="copilot">GitHub Copilot CLI</option><option value="custom">Custom command</option>
          </select>
          <button className="btn primary" disabled={!feature} onClick={queue}>Record on the runner</button>
        </div>
      </div>
      <div className="card" style={{ marginTop: 20 }}>
        <h3>Jobs</h3>
        <table className="t">
          <thead><tr><th>Job</th><th>Status</th><th>Step</th><th>Film</th><th /></tr></thead>
          <tbody>
            {jobs.data?.map((j) => (
              <tr key={j.id}>
                <td className="mono">{j.id}<div className="muted">{j.agent} · {ago(j.created_at)}</div></td>
                <td><StatusPill status={j.status === "succeeded" ? "ready" : j.status === "running" ? "rendering" : j.status === "queued" ? "draft" : "failed"} /></td>
                <td>{j.step}{j.error && <div className="muted" style={{ fontSize: 12 }}>{j.error.slice(0, 200)}</div>}</td>
                <td>{j.film ? <Link to={`/studio/${j.film}`}>Open</Link> : "–"}</td>
                <td>{(j.status === "queued" || j.status === "running") && <button className="btn small ghost" onClick={async () => { await api(`runner-jobs/${j.id}`, { method: "POST" }); void jobs.reload(); }}>Stop</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {jobs.data?.length === 0 && <div className="empty">No jobs yet.</div>}
      </div>
    </div>
  );
}
