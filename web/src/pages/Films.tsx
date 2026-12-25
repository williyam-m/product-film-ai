import { ButtonGroup, Card, Notice, Progress } from "../ui/Surfaces";
import { Button, Disclosure, Input, Select } from "../ui/controls";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowDownWideNarrow, ArrowRight, Check, ChevronDown, ChevronLeft, ChevronRight, Eye,
  Film, LayoutGrid, Link2, List, MessageSquare, Monitor, Plus, Search, Trash2, type LucideIcon,
} from "lucide-react";
import { api, ago, fmtTime, type FilmSummary, type RecordRequest } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { copy, useInterval, useLoad, useSession } from "../hooks";
import PageHeader from "../components/PageHeader";
import ExampleFilm from "../components/ExampleFilm";
import "./films.css";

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
          <Button variant="primary" onClick={record}>Create a prompt <ArrowRight size={16} /></Button>
          <Link className="btn" to="/connect">Connect your agent</Link>
        </div>
      </div>
      <ExampleFilm />
    </section>
  );
}

function FilmCard({ film: f, trash, restore }: { film: FilmSummary; trash: boolean; restore: () => Promise<void> }) {
  const { toast, me } = useSession();
  const [copied, setCopied] = useState(false);
  const studio = `/studio/${f.id}`;
  const kind = f.kind === "electron" ? "Desktop" : f.kind === "web" ? "Web" : "Terminal";
  const thumb = (
    <div className="thumb">
      {f.poster_url ? <img loading="lazy" alt="" src={new URL(f.poster_url, window.location.href).pathname} /> : <Film size={34} />}
      <StatusPill status={f.status} />
      {!trash && <span className="open-studio"><ArrowRight size={20} /></span>}
      {f.duration > 0 && <span className="dur">{fmtTime(f.duration)}</span>}
    </div>
  );
  return (
    <article className="film-card">
      {trash ? thumb : <Link to={studio} aria-label={`Open ${f.title}`}>{thumb}</Link>}
      <div className="body">
        {trash ? <strong>{f.title}</strong> : <Link to={studio} className="title">{f.title}</Link>}
        <div className="film-meta">
          <span><Monitor size={14} /> {kind}</span>
          <span>{f.visibility}</span>
          <time dateTime={f.updated_at} data-hint={new Date(f.updated_at).toLocaleString()}>{ago(f.updated_at)}</time>
        </div>
        {f.status === "rendering" && f.progress && <div>
          <Progress label="Render progress" value={f.progress.progress} />
          <span className="muted">{f.progress.stage || "Queued"}</span>
        </div>}
        {trash ? me?.role !== "viewer" && <Button size="small" onClick={restore}>Restore</Button> : (
          <div className="film-actions">
            <span className="row"><Eye size={15} /> {f.views} {f.views === 1 ? "view" : "views"}</span>
            {!!f.comments_open && <Link to={studio + "?tab=comments"} className="row" aria-label={`${f.comments_open} open comments`} data-hint="Open comments">
              <MessageSquare size={14} /> {f.comments_open}
            </Link>}
            <span className="spacer" />
            {f.published && <Button size="small" onClick={async () => {
              if (!await copy(f.share_url)) return toast("Could not copy the link. Open Share in Studio.");
              setCopied(true);
              window.setTimeout(() => setCopied(false), 2200);
            }}>{copied ? <Check size={15} /> : <Link2 size={15} />}{copied ? "Copied" : "Copy link"}</Button>}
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

function FilterSelect({ label, icon: Icon, value, change, choices }: {
  label: string;
  icon: LucideIcon;
  value: string;
  change: (value: string) => void;
  choices: Record<string, string>;
}) {
  return <label className="filter-select">
    <Icon size={16} />
    <span>{choices[value] ?? Object.values(choices)[0]}</span><ChevronDown size={14} />
    <Select aria-label={label} value={value} onChange={e => change(e.target.value)}>
      {Object.entries(choices).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
    </Select>
  </label>;
}

export default function Films() {
  const { brand, me, toast } = useSession();
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState(params.get("search") || "");
  const [recording, setRecording] = useState(false);
  const canEdit = me?.role !== "viewer";
  const filter = params.get("filter") || "all";
  const list = params.get("view") === "list";
  const update = (key: string, value: string) => {
    setParams(old => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value); else next.delete(key);
      if (key !== "page" && key !== "view") next.delete("page");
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
      <PageHeader title="Film library">
        <label className="search"><Search size={19} />
          <Input type="search" placeholder="Search films" aria-label="Search films" value={search} onChange={e => setSearch(e.target.value)} />
        </label>
        {canEdit && <Button variant="primary" size="big" onClick={() => setRecording(true)}><Plus size={18} /> Record a film</Button>}
      </PageHeader>
      {active.length > 0 && (
        <Disclosure className="card activity" open={active.some(r => r.state !== "continuing" || Date.now() - Date.parse(r.updated_at) < 300000)} heading={<>Agent activity · {active.length} recent updates</>}>
          <table className="t responsive-table">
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
        </Disclosure>
      )}

      <div className="library-tools">
        <ButtonGroup label="Filter by status">
          {Object.entries(filters).map(([key, label]) => (
            <Button variant="plain" key={key} aria-pressed={filter === key} onClick={() => update("filter", key)}>
              {key === "trash" && <Trash2 size={14} />} {label}
              {filter === key && data && <span className="total" aria-hidden="true">{data.total}</span>}
            </Button>
          ))}
        </ButtonGroup>
        <span className="sr-only" role="status">{data ? `${data.total} ${data.total === 1 ? "film" : "films"}` : films.loading ? "Loading…" : ""}</span>
        <div className="library-options">
          <FilterSelect label="Film type" icon={Film} value={kind} change={value => update("kind", value)}
            choices={{ "": "All types", web: "Web", electron: "Desktop", terminal: "Terminal" }} />
          <FilterSelect label="Sort films" icon={ArrowDownWideNarrow} value={q.get("sort")!} change={value => update("sort", value)}
            choices={{ recent: "Last updated", created: "Newest first", views: "Most viewed", title: "Title A–Z" }} />
          <div className="layout-switch" role="group" aria-label="Library layout">
            <Button variant="plain" aria-label="Grid view" aria-pressed={!list} onClick={() => update("view", "")}><LayoutGrid size={17} /></Button>
            <Button variant="plain" aria-label="List view" aria-pressed={list} onClick={() => update("view", "list")}><List size={18} /></Button>
          </div>
        </div>
      </div>
      {films.error && <Notice tone="error">{films.error} <Button size="small" onClick={films.reload}>Retry</Button></Notice>}
      {data && !data.items.length && (
        term || kind || data.page > 1 ? <Card className="empty">
          <h3>No matching films</h3><Button onClick={() => { setSearch(""); setParams(list ? { filter, view: "list" } : { filter }); }}>Clear filters</Button>
        </Card> : filter === "all" && canEdit ? <FirstFilm record={() => setRecording(true)} /> :
          <Card className="empty"><h3>{filter === "trash" ? "Trash is empty" : filter === "stale" ? "Everything is up to date" :
            filter === "review" ? "No films waiting for review" : filter === "failed" ? "No failed renders" : "No films yet"}</h3></Card>
      )}
      <div className={list ? "film-list" : "film-grid"}>
        {data?.items.map(f => <FilmCard key={f.id} film={f} trash={filter === "trash"} restore={() => restore(f.id)} />)}
      </div>
      {data && data.total > data.limit && <nav className="row pagination" aria-label="Pages">
        <Button size="small" disabled={data.page <= 1} onClick={() => update("page", String(data.page - 1))}><ChevronLeft size={15} /> Previous</Button>
        {data.page} / {Math.ceil(data.total / data.limit)}
        <Button size="small" disabled={data.page * data.limit >= data.total} onClick={() => update("page", String(data.page + 1))}>Next <ChevronRight size={15} /></Button>
      </nav>}
      {recording && <RecordDialog onClose={() => setRecording(false)} />}
    </div>
  );
}
