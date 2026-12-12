import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ago, type Feature, type FilmSummary, type Runner, type RunnerJob } from "../api";
import StatusPill from "../components/StatusPill";
import { useInterval, useLoad, useSession } from "../hooks";

const AGENTS: Record<string, string> = { claude: "Claude Code", codex: "Codex", copilot: "GitHub Copilot CLI", custom: "Custom command" };
const OPEN = new Set(["queued", "running"]);

function source(j: RunnerJob): string {
  if (j.source === "github") return `PR #${j.pull_request?.number ?? "?"}`;
  if (j.source === "auto") return "Auto-refresh";
  if (j.source === "runner") return "On request";
  return "Prompt";
}

function JobPanel({ id, onClose, onChange }: { id: string; onClose: () => void; onChange: () => void }) {
  const job = useLoad<RunnerJob>(`runner-jobs/${id}`, [id]);
  const j = job.data;
  const open = !!j && OPEN.has(j.status);
  useInterval(() => void job.reload(), open ? 3000 : null);
  const log = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [j?.log]);
  if (job.error) return <div className="notice err">{job.error}</div>;
  if (!j) return null;
  const pr = j.pull_request ?? {};
  return (
    <div className="card stack" style={{ marginTop: 20 }}>
      <div className="row wrap">
        <h3 style={{ margin: 0 }} className="mono">{j.id}</h3>
        <StatusPill status={j.status} />
        <span className="muted" style={{ fontSize: 13 }}>{source(j)} · {j.runner_name} · {AGENTS[j.agent] ?? j.agent}{j.repo ? ` · ${j.repo}` : ""}</span>
        <span className="spacer" />
        {open && <button className="btn small" onClick={async () => { await api(`runner-jobs/${j.id}`, { method: "POST" }); void job.reload(); onChange(); }}>Stop</button>}
        <button className="btn small ghost" onClick={onClose}>Close</button>
      </div>
      {pr.number && (
        <div className="muted" style={{ fontSize: 13 }}>
          Pull request <a href={pr.url} target="_blank" rel="noreferrer">#{pr.number} {pr.title}</a>{pr.author ? ` by ${pr.author}` : ""}{pr.mergeCommit ? ` · ${pr.mergeCommit.slice(0, 7)}` : ""}
        </div>
      )}
      <div className="row wrap" style={{ fontSize: 14 }}>
        <span><b>Step:</b> {j.step || "–"}</span>
        <span className="muted">queued {ago(j.created_at)}{j.started_at ? ` · started ${ago(j.started_at)}` : ""}{j.finished_at ? ` · finished ${ago(j.finished_at)}` : ""}</span>
        <span className="spacer" />
        {j.film && <Link className="btn small" to={`/studio/${j.film}`}>Open in the studio</Link>}
        {j.share_url && <a className="btn small" href={new URL(j.share_url).pathname} target="_blank" rel="noreferrer">Share page</a>}
      </div>
      {j.error && <div className={`notice ${j.status === "skipped" ? "" : "err"}`} style={{ whiteSpace: "pre-wrap" }}>{j.error}</div>}
      <pre ref={log} className="code log" aria-label="The agent's output">{j.log || (open ? "Waiting for the agent's first output…" : "No output was reported.")}</pre>
      <p className="muted" style={{ fontSize: 12, margin: 0 }}>The runner streams its agent's output here, with keys and env values redacted on the runner before they leave it.</p>
    </div>
  );
}

export default function Runners() {
  const { brand, toast } = useSession();
  const [params, setParams] = useSearchParams();
  const runners = useLoad<Runner[]>("runners");
  const jobs = useLoad<RunnerJob[]>("runner-jobs");
  const feats = useLoad<{ features: Feature[] }>(brand ? `features?brandId=${brand.id}&limit=50` : null);
  const films = useLoad<FilmSummary[]>(brand ? `films?brand=${brand.id}` : null);
  const [runner, setRunner] = useState("");
  const [what, setWhat] = useState("");
  const [agent, setAgent] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const selected = params.get("job");
  const anyOpen = (jobs.data ?? []).some((j) => OPEN.has(j.status));
  useInterval(() => { void runners.reload(); void jobs.reload(); }, anyOpen ? 4000 : 10000);

  const chosen = runners.data?.find((r) => r.id === runner) ?? (runners.data?.length === 1 ? runners.data[0] : undefined);
  const agentChoices = chosen ? [...chosen.agents.filter((a) => a !== "custom"), ...(chosen.agents.includes("custom") ? ["custom"] : [])] : Object.keys(AGENTS);

  const queue = async () => {
    setBusy(true);
    try {
      const [kind, id] = what.split(":");
      const job = await api<RunnerJob>("runner-jobs", {
        body: {
          runner: runner || undefined, brand: brand?.id, agent: agent || undefined, instructions: notes || undefined,
          ...(kind === "feature" ? { featureIds: [id] } : { film: id }),
        },
      });
      toast(`Queued on ${job.runner_name}`);
      setNotes("");
      setParams({ job: job.id });
      void jobs.reload();
    } catch (e) {
      toast((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (r: Runner) => {
    await api(`runners/${r.id}`, { method: "PATCH", body: { enabled: !r.enabled } });
    void runners.reload();
  };
  const remove = async (r: Runner) => {
    if (!confirm(`Remove ${r.name}? Its queued jobs are dropped. Start \`pfa runner\` again to bring it back.`)) return;
    await api(`runners/${r.id}`, { method: "DELETE" });
    void runners.reload();
    void jobs.reload();
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Runners</h1>
          <p>Record films from anywhere. A runner is any machine (a Mac mini, a Linux box, a CI VM) with your repo and a coding agent. It picks up requests, out-of-date films and merged pull requests, and records them with its own agent, nobody at the keyboard.</p>
        </div>
      </div>
      <div className="grid2" style={{ alignItems: "start" }}>
        <div className="card stack">
          <h3>Machines</h3>
          {runners.data?.length === 0 && <p className="muted">No runners yet.</p>}
          {runners.data?.map((r) => (
            <div key={r.id} className="line">
              <div className="row wrap">
                <b>{r.name}</b>
                <StatusPill status={!r.enabled ? "disabled" : r.online ? "online" : "offline"} />
                <span className="muted" style={{ fontSize: 12 }}>{r.online ? "checked in just now" : `seen ${ago(r.last_seen)}`}</span>
                <span className="spacer" />
                <button className="btn small" onClick={() => toggle(r)}>{r.enabled ? "Pause" : "Resume"}</button>
                <button className="btn small ghost danger" onClick={() => remove(r)}>Remove</button>
              </div>
              <div className="muted" style={{ fontSize: 13 }}>Agents: {r.agents.map((a) => AGENTS[a] ?? a).join(", ") || "none found"}</div>
              {r.repos.map((repo, i) => (
                <div key={repo} className="mono muted" style={{ fontSize: 12 }}>{repo}{r.remotes?.[i] ? ` · ${r.remotes[i]}` : ""}</div>
              ))}
            </div>
          ))}
          <div className="stack" style={{ gap: 6 }}>
            <b style={{ fontSize: 13 }}>Add a machine</b>
            <pre className="code">{`pfa login                      # once, on that machine
cd ~/code/your-app && pfa runner   # Claude Code, Codex or Copilot CLI if installed
pfa runner --repo ~/code/app --repo ~/code/docs
pfa runner --agent-cmd 'my-agent --prompt {prompt}'`}</pre>
          </div>
        </div>
        <div className="card stack">
          <h3>Ask for a film</h3>
          <label className="field">Runner
            <select className="select" value={runner} onChange={(e) => { setRunner(e.target.value); setAgent(""); }}>
              <option value="">Any runner with this brand's repo</option>
              {runners.data?.map((r) => <option key={r.id} value={r.id} disabled={!r.enabled}>{r.name}{r.online ? "" : " (offline)"}</option>)}
            </select>
          </label>
          <label className="field">What to film
            <select className="select" value={what} onChange={(e) => setWhat(e.target.value)}>
              <option value="">Choose a feature or a film</option>
              {(feats.data?.features.length ?? 0) > 0 && (
                <optgroup label="A new film of a feature">
                  {feats.data?.features.map((f) => <option key={f.id} value={`feature:${f.id}`}>{f.title}{f.films.length ? " (has a film)" : ""}</option>)}
                </optgroup>
              )}
              {(films.data?.length ?? 0) > 0 && (
                <optgroup label="A new take of a film">
                  {films.data?.map((f) => <option key={f.id} value={`film:${f.id}`}>{f.title}{f.stale ? " (out of date)" : ""}</option>)}
                </optgroup>
              )}
            </select>
          </label>
          <label className="field">Coding agent
            <select className="select" value={agent} onChange={(e) => setAgent(e.target.value)}>
              <option value="">The runner's first agent</option>
              {agentChoices.map((a) => <option key={a} value={a}>{AGENTS[a] ?? a}</option>)}
            </select>
          </label>
          <label className="field">Notes for the agent (optional)
            <textarea className="textarea" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Start it with npm run dev:demo. Keep it under 45 seconds." />
          </label>
          <button className="btn primary" disabled={!what || busy || runners.data?.length === 0} onClick={queue}>{busy ? "Queuing…" : "Record on the runner"}</button>
          <p className="muted" style={{ fontSize: 12, margin: 0 }}>The agent runs the safety check first and never waits for an answer: anything that needs your OK stops the job with a note.</p>
        </div>
      </div>

      {selected && <JobPanel id={selected} onClose={() => setParams({})} onChange={() => void jobs.reload()} />}

      <div className="card" style={{ marginTop: 20 }}>
        <h3>Jobs</h3>
        <table className="t">
          <thead><tr><th>Job</th><th>Status</th><th>Step</th><th>Film</th><th /></tr></thead>
          <tbody>
            {jobs.data?.map((j) => (
              <tr key={j.id} style={{ background: selected === j.id ? "var(--orange-soft)" : undefined }}>
                <td>
                  <button className="btn small ghost mono" style={{ padding: 0 }} onClick={() => setParams({ job: j.id })}>{j.id}</button>
                  <div className="muted" style={{ fontSize: 12 }}>{source(j)} · {j.runner_name} · {AGENTS[j.agent] ?? j.agent} · {ago(j.created_at)}</div>
                </td>
                <td><StatusPill status={j.status} /></td>
                <td>{j.step}{j.error && <div className="muted" style={{ fontSize: 12 }}>{j.error.slice(0, 160)}{j.error.length > 160 ? "…" : ""}</div>}</td>
                <td>{j.film ? <Link to={`/studio/${j.film}`}>Open</Link> : "–"}</td>
                <td style={{ textAlign: "right" }}>
                  <button className="btn small" onClick={() => setParams({ job: j.id })}>Log</button>{" "}
                  {OPEN.has(j.status) && <button className="btn small ghost" onClick={async () => { await api(`runner-jobs/${j.id}`, { method: "POST" }); void jobs.reload(); }}>Stop</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {jobs.data?.length === 0 && <div className="empty">No jobs yet.</div>}
      </div>
    </div>
  );
}
