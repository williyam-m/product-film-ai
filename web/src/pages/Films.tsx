import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ago, fmtTime, type FilmSummary, type RecordRequest } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { useInterval, useLoad, useSession } from "../hooks";

const SOURCE: Record<RecordRequest["source"], string> = { prompt: "Prompt", runner: "Runner", auto: "Auto-refresh", github: "Pull request" };

function what(r: RecordRequest): string {
  if (r.pull_request?.number) return `#${r.pull_request.number} ${r.pull_request.title ?? ""}`.trim();
  if (r.film_title) return `New take of “${r.film_title}”`;
  return r.features.join(", ");
}

export default function Films() {
  const { brand, toast } = useSession();
  const [filter, setFilter] = useState<"all" | "stale" | "trash">("all");
  const [search, setSearch] = useState("");
  const [recording, setRecording] = useState(false);
  const q = new URLSearchParams();
  if (brand) q.set("brand", String(brand.id));
  if (filter === "stale") q.set("stale", "1");
  if (filter === "trash") q.set("trash", "1");
  if (search) q.set("search", search);
  const films = useLoad<FilmSummary[]>(`films?${q}`);
  const requests = useLoad<RecordRequest[]>("record/requests");
  const busy = films.data?.some((f) => f.status === "rendering");
  const active = (requests.data ?? []).filter((r) => r.state && r.state !== "done" && Date.now() - new Date(r.updated_at).getTime() < 86400000);
  useInterval(() => { void films.reload(); void requests.reload(); }, busy || active.length ? 2500 : 10000);

  const restore = async (id: string) => {
    await api(`films/${id}/restore`, { method: "POST" });
    toast("Restored");
    void films.reload();
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="kicker">{brand?.name}</div>
          <h1>Films</h1>
          <p>Every product and feature film, newest first. Share links and embeds always play the latest published take.</p>
        </div>
        <button className="btn primary big" onClick={() => setRecording(true)}>Record a film</button>
      </div>

      {active.length > 0 && (
        <div className="card" style={{ marginBottom: 20 }}>
          <h3>Agents at work</h3>
          <table className="t">
            <tbody>
              {active.map((r) => (
                <tr key={r.id}>
                  <td style={{ width: 150 }}><StatusPill status={r.state} /></td>
                  <td>
                    <b>{r.agent || "Coding agent"}</b>
                    <span className="muted"> · {SOURCE[r.source] ?? r.source}</span>
                    {what(r) && <span> · {what(r)}</span>}
                    {r.reason && <span className="muted"> · {r.reason.replace(/_/g, " ")}</span>}
                    {r.note && <div className="muted">{r.note}</div>}
                    {Object.keys(r.check_summary || {}).length > 0 && (
                      <div className="row wrap" style={{ marginTop: 6, gap: 6 }}>
                        {Object.entries(r.check_summary).map(([k, v]) => (
                          <span key={k} className={`pill ${v === "ok" ? "ready" : v === "stop" ? "failed" : "stale"}`}>{k}: {v}</span>
                        ))}
                      </div>
                    )}
                  </td>
                  <td className="muted" style={{ width: 130, textAlign: "right" }}>
                    {ago(r.updated_at)}
                    {(r.source === "runner" || r.source === "auto" || r.source === "github") && <div><Link to="/runners">Runner log</Link></div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="row wrap" style={{ marginBottom: 16 }}>
        <div className="tabs" style={{ marginBottom: 0, border: "none" }}>
          {(["all", "stale", "trash"] as const).map((f) => (
            <button key={f} className={filter === f ? "on" : ""} onClick={() => setFilter(f)}>
              {f === "all" ? "All films" : f === "stale" ? "Out of date" : "Trash"}
            </button>
          ))}
        </div>
        <span className="spacer" />
        <input className="input" style={{ maxWidth: 260 }} placeholder="Search films" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search films" />
      </div>

      {films.error && <div className="notice err">{films.error}</div>}
      {films.data && films.data.length === 0 && (
        <div className="card empty">
          <h3 className="serif" style={{ fontSize: 26 }}>{filter === "trash" ? "Trash is empty." : filter === "stale" ? "Nothing is out of date." : "No films yet."}</h3>
          {filter === "all" && (
            <>
              <p>Ask your coding agent: <i>“Use product-film-ai to record a film of the feature I just built.”</i></p>
              <div className="row" style={{ justifyContent: "center" }}>
                <button className="btn primary" onClick={() => setRecording(true)}>Record your first film</button>
                <Link className="btn" to="/connect">Connect your agent</Link>
              </div>
            </>
          )}
        </div>
      )}
      <div className="film-grid">
        {films.data?.map((f) => (
          <div key={f.id} className="film-card">
            <Link to={`/studio/${f.id}`} style={{ textDecoration: "none" }}>
              <div className="thumb" style={{ backgroundImage: f.poster_url ? `url(${new URL(f.poster_url).pathname})` : undefined }}>
                {f.duration > 0 && <span className="dur">{fmtTime(f.duration)}</span>}
              </div>
            </Link>
            <div className="body">
              <Link to={`/studio/${f.id}`} className="title" style={{ textDecoration: "none" }}>{f.title}</Link>
              <div className="row" style={{ gap: 8 }}>
                <StatusPill status={f.status} />
                <span className="muted" style={{ fontSize: 13 }}>{f.kind} · {f.views} views · {ago(f.updated_at)}</span>
              </div>
              {f.status === "rendering" && f.progress && (
                <div>
                  <div className="progress"><div style={{ width: `${Math.round(f.progress.progress * 100)}%` }} /></div>
                  <div className="muted" style={{ fontSize: 12, marginTop: 4 }}>{f.progress.stage}</div>
                </div>
              )}
              {filter === "trash" && <button className="btn small" onClick={() => restore(f.id)}>Restore</button>}
            </div>
          </div>
        ))}
      </div>
      {recording && <RecordDialog onClose={() => setRecording(false)} />}
    </div>
  );
}
