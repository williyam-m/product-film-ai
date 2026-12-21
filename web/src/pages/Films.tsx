import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight, Check, ChevronLeft, ChevronRight, CirclePlus, Eye, Film, Link2, MessageSquare, Play, Search, Trash2 } from "lucide-react";
import { api, ago, fmtTime, type FilmSummary, type RecordRequest } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { copy, useInterval, useLoad, useSession } from "../hooks";
import demo from "../../../docs/film/product-film-ai.mp4?url";
import poster from "../../../docs/film/poster.jpg?url";
import captions from "../../../docs/film/captions.vtt?url";

const filters = { all: "All films", review: "For review", stale: "Out of date", failed: "Failed", trash: "Trash" };
type Library = { items: FilmSummary[]; total: number; page: number; limit: number };

function FirstFilm({ record }: { record: () => void }) {
  return (
    <section className="first-film">
      <div>
        <div className="kicker">Getting started</div>
        <h2>Make your first film</h2>
        <p>Tell your coding agent what to show. Review the recording on your machine, then edit the narration and publish from Studio.</p>
        <div className="row wrap">
          <button className="btn primary" onClick={record}>Create a prompt <ArrowRight size={16} /></button>
          <Link className="btn" to="/connect">Connect your agent</Link>
        </div>
      </div>
      <figure>
        <video controls playsInline preload="none" poster={poster} src={demo} aria-label="Example product film">
          <track kind="captions" srcLang="en" label="English" src={captions} />
        </video>
        <figcaption><Play size={13} /> Example film made with product-film-ai · 48s</figcaption>
      </figure>
    </section>
  );
}

function FilmCard({ film: f, trash, restore }: { film: FilmSummary; trash: boolean; restore: () => Promise<void> }) {
  const { toast, me } = useSession();
  const [copied, setCopied] = useState(false);
  const studio = `/studio/${f.id}`;
  const label = `${f.kind} · ${f.visibility} · ${ago(f.updated_at)}`;
  const thumb = (
    <div className="thumb">
      {f.poster_url ? <img loading="lazy" alt="" src={new URL(f.poster_url, window.location.href).pathname} /> : <Film size={34} />}
      <StatusPill status={f.status} />
      {f.duration > 0 && <span className="dur">{fmtTime(f.duration)}</span>}
    </div>
  );
  return (
    <article className="film-card">
      {trash ? thumb : <Link to={studio} aria-label={`Open ${f.title}`}>{thumb}</Link>}
      <div className="body">
        {trash ? <strong>{f.title}</strong> : <Link to={studio} className="title">{f.title}</Link>}
        <span className="muted">{label}</span>
        {f.status === "rendering" && f.progress && <div>
          <div className="progress"><div style={{ width: Math.round(f.progress.progress * 100) + "%" }} /></div>
          <span className="muted">{f.progress.stage || "Queued"}</span>
        </div>}
        {trash ? me?.role !== "viewer" && <button className="btn small" onClick={restore}>Restore</button> : (
          <div className="row film-actions">
            <span className="row"><Eye size={15} /> {f.views} {f.views === 1 ? "view" : "views"}</span>
            {!!f.comments_open && <Link to={studio + "?tab=comments"} className="row" title="Open comments">
              <MessageSquare size={14} /> {f.comments_open}
            </Link>}
            <span className="spacer" />
            {f.published && <button className="btn ghost small" onClick={async () => {
              if (!await copy(f.share_url)) return toast("Could not copy the link. Open Share in Studio.");
              setCopied(true);
              window.setTimeout(() => setCopied(false), 2200);
            }}>{copied ? <Check size={15} /> : <Link2 size={15} />}{copied ? "Copied" : "Copy link"}</button>}
          </div>
        )}
      </div>
    </article>
  );
}

const SOURCE: Record<RecordRequest["source"], string> = { prompt: "Prompt", runner: "Runner", auto: "Auto-refresh", github: "Pull request" };

function what(r: RecordRequest): string {
  if (r.pull_request?.number) return `#${r.pull_request.number} ${r.pull_request.title ?? ""}`.trim();
  if (r.film_title) return `New take of “${r.film_title}”`;
  return r.features.join(", ");
}



export default function Films() {
  const { brand, me, toast } = useSession();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("search") || "");
  const [recording, setRecording] = useState(false);
  const canEdit = me?.role !== "viewer";
  const filter = params.get("filter") || "all";
  const update = (key: string, value: string) => {
    setParams(old => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value); else next.delete(key);
      if (key !== "page") next.delete("page");
      return next;
    }, { replace: true });
  };
  const term = params.get("search") || "";
  useEffect(() => { setSearch(term); }, [term]);
  useEffect(() => {
    if (search === term) return;
    const id = window.setTimeout(() => update("search", search), 250);
    return () => window.clearTimeout(id);
  }, [search, term, params]);

  const q = new URLSearchParams({ page: params.get("page") || "1", sort: params.get("sort") || "recent" });
  if (brand) q.set("brand", String(brand.id));
  if (filter !== "all" && Object.hasOwn(filters, filter)) q.set(filter, "1");
  if (term) q.set("search", term);
  const kind = params.get("kind") || "";
  if (kind) q.set("kind", kind);
  const films = useLoad<Library>(`films?${q}`);
  const requests = useLoad<RecordRequest[]>(`record/requests?brand=${brand?.id || ""}`);
  const data = films.data;
  const active = (requests.data ?? []).filter((r) => r.state && r.state !== "done" && Date.now() - new Date(r.updated_at).getTime() < 86400000);
  const busy = data?.items.some(f => f.status === "rendering") || active.length > 0;
  useInterval(() => {
    if (!document.hidden) { void films.reload(); void requests.reload(); }
  }, busy ? 2500 : 10000);

  const restore = async (id: string) => {
    try {
      await api(`films/${id}/restore`, { method: "POST" });
      toast("Restored");
      void films.reload();
    } catch (e) { toast((e as Error).message); }
  };

  return (
    <div className="library">
      <div className="page-head">
        <div>
          <div className="kicker">{brand?.name}</div>
          <h1>Films</h1>
        </div>
        {canEdit && <button className="btn primary big" onClick={() => setRecording(true)}><CirclePlus size={18} /> Record a film</button>}
      </div>
      {active.length > 0 && (
        <details className="card activity" open={active.some(r => r.state !== "continuing" || Date.now() - Date.parse(r.updated_at) < 300000)}>
          <summary>Agent activity · {active.length} recent updates</summary>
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
        </details>
      )}

      <div className="row wrap filters">
        <div className="tabs">
          {Object.entries(filters).map(([key, label]) => (
            <button key={key} aria-pressed={filter === key} className={filter === key ? "on" : ""} onClick={() => update("filter", key)}>
              {key === "trash" && <Trash2 size={14} />} {label}
            </button>
          ))}
        </div>
        <label className="search"><Search size={17} />
          <input className="input" type="search" placeholder="Search titles and scripts" aria-label="Search films" value={search} onChange={e => setSearch(e.target.value)} />
        </label>
      </div>
      <div className="row wrap library-sort">
        <span className="muted" role="status">{data ? `${data.total} ${data.total === 1 ? "film" : "films"}` : films.loading ? "Loading…" : ""}</span>
        <span className="spacer" />
        <select aria-label="Film type" value={kind} onChange={e => update("kind", e.target.value)}>
          <option value="">All types</option><option value="web">Web</option><option value="electron">Desktop</option><option value="terminal">Terminal</option>
        </select>
        <select aria-label="Sort films" value={q.get("sort")!} onChange={e => update("sort", e.target.value)}>
          <option value="recent">Last updated</option><option value="created">Newest first</option><option value="views">Most viewed</option><option value="title">Title A–Z</option>
        </select>
      </div>
      {films.error && <div className="notice err">{films.error} <button className="btn small" onClick={films.reload}>Retry</button></div>}
      {data && !data.items.length && (
        term || kind || data.page > 1 ? <div className="card empty">
          <h3>No matching films</h3><button className="btn" onClick={() => { setSearch(""); setParams({ filter }); }}>Clear filters</button>
        </div> : filter === "all" && canEdit ? <FirstFilm record={() => setRecording(true)} /> :
          <div className="card empty"><h3>{filter === "trash" ? "Trash is empty" : filter === "stale" ? "Everything is up to date" :
            filter === "review" ? "No films waiting for review" : filter === "failed" ? "No failed renders" : "No films yet"}</h3></div>
      )}
      <div className="film-grid">
        {data?.items.map(f => <FilmCard key={f.id} film={f} trash={filter === "trash"} restore={() => restore(f.id)} />)}
      </div>
      {data && data.total > data.limit && <nav className="row pagination" aria-label="Pages">
        <button className="btn small" disabled={data.page <= 1} onClick={() => update("page", String(data.page - 1))}><ChevronLeft size={15} /> Previous</button>
        {data.page} / {Math.ceil(data.total / data.limit)}
        <button className="btn small" disabled={data.page * data.limit >= data.total} onClick={() => update("page", String(data.page + 1))}>Next <ChevronRight size={15} /></button>
      </nav>}
      {recording && <RecordDialog onClose={() => setRecording(false)} />}
    </div>
  );
}
