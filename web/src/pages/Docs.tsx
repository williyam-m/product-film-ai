import { useMemo, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ago, type DocsSection, type DocsTodo, type DocsTodoItem, type SectionState } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { copy, useInterval, useLoad, useSession } from "../hooks";

interface Embeds {
  format: string;
  pages: { page: string; embeds: { heading: string; anchor: string; section: string; film: string; title: string; format: string; snippet: string }[] }[];
  private: string[];
  script: string;
}

const STATES: { key: Exclude<SectionState, "not_needed">; label: string; pill: string }[] = [
  { key: "covered", label: "Have a film", pill: "ready" },
  { key: "in_progress", label: "Rendering", pill: "rendering" },
  { key: "docs_changed", label: "Docs changed since the film", pill: "stale" },
  { key: "unfinished", label: "Film not published", pill: "draft" },
  { key: "no_video", label: "No film yet", pill: "draft" },
];
const STATE_LABEL: Record<SectionState, string> = {
  covered: "Has a film",
  in_progress: "Rendering",
  docs_changed: "Docs changed",
  unfinished: "Not published",
  no_video: "No film yet",
  not_needed: "No film needed",
};
const STATE_PILL: Record<SectionState, string> = {
  covered: "ready", in_progress: "rendering", docs_changed: "stale", unfinished: "draft", no_video: "draft", not_needed: "",
};

type Dialog = { item?: DocsTodoItem; all?: boolean };

export default function Docs() {
  const { brand, toast } = useSession();
  const q = brand ? `brandId=${brand.id}` : "";
  const todo = useLoad<DocsTodo>(brand ? `docs/todo?${q}` : null);
  const sections = useLoad<DocsSection[]>(brand ? `docs/sections?${q}` : null);
  const [fmt, setFmt] = useState("");
  const embeds = useLoad<Embeds>(brand ? `docs/embeds?${q}${fmt ? `&format=${fmt}` : ""}` : null, [fmt]);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [onlyNeeded, setOnlyNeeded] = useState(true);
  const reading = todo.data?.reading ?? false;
  useInterval(() => { void todo.reload(); void sections.reload(); }, reading ? 2000 : null);

  const pages = useMemo(() => {
    const out: { url: string; title: string; sections: DocsSection[] }[] = [];
    for (const s of sections.data ?? []) {
      if (onlyNeeded && s.state === "not_needed") continue;
      let p = out.find((x) => x.url === s.page_url);
      if (!p) {
        p = { url: s.page_url, title: s.page_title || s.page_url, sections: [] };
        out.push(p);
      }
      p.sections.push(s);
    }
    return out;
  }, [sections.data, onlyNeeded]);

  const reloadAll = () => { void todo.reload(); void sections.reload(); void embeds.reload(); };

  const [pending, setPending] = useState<string | null>(null);
  const updateSource = async (id: string, method: "POST" | "DELETE") => {
    setPending(id);
    try {
      await api(`docs/sources/${id}`, { method });
      reloadAll();
    } catch (err) {
      toast((err as Error).message);
    } finally { setPending(null); }
  };

  const connect = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("docs/sources", { body: { brand: brand?.id, url } });
      setUrl("");
      reloadAll();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const setNeed = async (s: DocsSection, value: boolean | null) => {
    try {
      await api(`docs/sections/${s.id}`, { method: "PATCH", body: { shows_action: value } });
      reloadAll();
    } catch (err) {
      toast((err as Error).message);
    }
  };

  const sources = todo.data?.sources ?? [];
  const toRecord = todo.data?.toRecord ?? [];

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Docs films</h1>
          <p>product-film-ai reads your docs, finds the sections that show something being done in the app, and your agent records them. Embeds name their section, so they always play the newest take at the right line.</p>
        </div>
        <button className="btn primary big" disabled={!toRecord.length} onClick={() => setDialog({ all: true })}>Record them with my agent</button>
      </div>

      <form className="card row wrap" onSubmit={connect} style={{ marginBottom: 20 }}>
        <input className="input" style={{ flex: 1, minWidth: 260 }} type="url" required placeholder="https://docs.yourproduct.com" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Docs address" />
        <button className="btn primary">Connect docs</button>
        <span className="muted" style={{ fontSize: 13 }}>Any static docs site; Mintlify, GitBook and Docusaurus via llms.txt or sitemap.xml.</span>
        {error && <div className="notice err" style={{ width: "100%" }}>{error}</div>}
      </form>

      {sources.map((s) => (
        <div key={s.id} className="card row wrap" style={{ marginBottom: 10 }}>
          <b>{s.url}</b><StatusPill status={s.status === "done" ? "ready" : s.status === "failed" ? "failed" : "rendering"} />
          <span className="muted">{s.pages_read} pages · {s.sections.show_action} of {s.sections.total} sections show an action · {s.sections.with_film} have a film · read {ago(s.last_read_at)}</span>
          {s.error && <span className="notice err">{s.error}</span>}
          <span className="spacer" />
          <button className="btn small" disabled={!!pending || ["queued", "reading"].includes(s.status)}
            onClick={() => void updateSource(s.id, "POST")}>Read again</button>
          <button className="btn small ghost" disabled={!!pending} onClick={() => {
            if (confirm(`Disconnect ${s.url}? Its sections and their film links are removed.`)) void updateSource(s.id, "DELETE");
          }}>Remove</button>
        </div>
      ))}

      {todo.data && todo.data.sectionsShowingAction > 0 && (
        <div className="row wrap" style={{ gap: 8, margin: "14px 0 4px" }} aria-label="Where the docs stand">
          {STATES.map((st) => (
            <span key={st.key} className={`pill ${st.pill}`}><span className="dot" />{todo.data!.counts[st.key]} · {st.label}</span>
          ))}
        </div>
      )}

      <div className="grid2" style={{ alignItems: "start", marginTop: 16 }}>
        <div className="card">
          <h3>Films to record ({toRecord.length}{todo.data?.more ? ` of ${toRecord.length + todo.data.more}` : ""})</h3>
          {reading && <p className="muted">Reading your docs…</p>}
          {!reading && sources.length > 0 && toRecord.length === 0 && <p className="muted">Every section that shows an action has a current film.</p>}
          {sources.length === 0 && <p className="muted">Connect your docs to see which sections need a film.</p>}
          <div className="stack">
            {toRecord.map((r) => (
              <div key={`${r.kind}-${r.start.filmId ?? ""}-${r.start.docsSectionIds.join(",")}`} className="line">
                <div className="row">
                  <b>{r.title}</b>
                  {r.kind === "retake" && <span className="pill stale">New take</span>}
                  <span className="spacer" />
                  <button className="btn small primary" onClick={() => setDialog({ item: r })}>Record</button>
                </div>
                {r.reason && <div className="muted" style={{ fontSize: 13 }}>{r.reason}</div>}
                <div className="muted" style={{ fontSize: 13 }}>{r.sections.join(" · ")}</div>
                {r.page && <a className="muted" style={{ fontSize: 12 }} href={r.page} target="_blank" rel="noreferrer">{r.page}</a>}
              </div>
            ))}
          </div>
        </div>

        <div className="card stack">
          <div className="row"><h3 style={{ margin: 0 }}>Embeds for your docs</h3><span className="spacer" />
            <select className="select" style={{ width: 150 }} value={fmt} onChange={(e) => setFmt(e.target.value)} aria-label="Embed format">
              <option value="">Site's own form</option>
              {["mdx", "html", "gitbook", "markdown", "link"].map((x) => <option key={x} value={x}>{x}</option>)}
            </select>
          </div>
          {embeds.data?.script && (
            <div className="stack" style={{ gap: 6 }}>
              <div className="row"><b style={{ fontSize: 13 }}>One script tag places every film under its heading</b><span className="spacer" />
                <button className="btn small" onClick={async () => { await copy(embeds.data!.script); toast("Copied"); }}>Copy</button></div>
              <pre className="code" style={{ fontSize: 11.5 }}>{embeds.data.script}</pre>
              <p className="muted" style={{ fontSize: 12, margin: 0 }}>Add it to your docs site's layout. Or paste each snippet below under its heading, or ask your agent: <i>“run film_embed_docs and add the embeds to our docs”</i>.</p>
            </div>
          )}
          {embeds.data?.pages.length === 0 && <p className="muted">No finished docs films yet.</p>}
          {embeds.data && embeds.data.private.length > 0 && (
            <div className="notice">{embeds.data.private.length} docs film(s) are private and play in no embed. Make them unlisted or public from the studio.</div>
          )}
          {embeds.data?.pages.map((p) => (
            <div key={p.page} className="stack" style={{ gap: 8 }}>
              <div className="muted" style={{ fontSize: 12 }}>{p.page}</div>
              {p.embeds.map((e) => (
                <div key={e.section}>
                  <div className="row"><b style={{ fontSize: 13 }}>Under “{e.heading}”</b><span className="muted" style={{ fontSize: 12 }}>{e.format}</span><span className="spacer" />
                    <button className="btn small" onClick={async () => { await copy(e.snippet); toast("Copied"); }}>Copy</button></div>
                  <pre className="code" style={{ fontSize: 11.5 }}>{e.snippet}</pre>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>

      {(sections.data?.length ?? 0) > 0 && (
        <div className="card" style={{ marginTop: 20 }}>
          <div className="row">
            <h3 style={{ margin: 0 }}>Sections</h3>
            <span className="spacer" />
            <label className="check"><input type="checkbox" checked={onlyNeeded} onChange={(e) => setOnlyNeeded(e.target.checked)} />Only sections that need a film</label>
          </div>
          <p className="muted" style={{ fontSize: 13 }}>product-film-ai guesses which sections show something being done. Correct a guess and it sticks, even after the docs are read again.</p>
          {pages.map((p) => (
            <div key={p.url} style={{ marginTop: 14 }}>
              <div className="row"><b>{p.title}</b><a className="muted" style={{ fontSize: 12 }} href={p.url} target="_blank" rel="noreferrer">{p.url}</a></div>
              <table className="t">
                <tbody>
                  {p.sections.map((s) => (
                    <tr key={s.id}>
                      <td style={{ width: "40%" }}><b style={{ fontWeight: 600 }}>{s.heading}</b><div className="muted" style={{ fontSize: 12 }}>{s.text.slice(0, 140)}{s.text.length > 140 ? "…" : ""}</div></td>
                      <td style={{ width: 150 }}>{STATE_PILL[s.state] !== "" ? <span className={`pill ${STATE_PILL[s.state]}`}><span className="dot" />{STATE_LABEL[s.state]}</span> : <span className="muted" style={{ fontSize: 13 }}>{STATE_LABEL[s.state]}</span>}</td>
                      <td>{s.films.map((f) => <div key={f.id}><Link to={`/studio/${f.id}`}>{f.title}</Link></div>)}</td>
                      <td style={{ width: 200, textAlign: "right" }}>
                        <select className="select" value={s.overridden ? (s.shows_action ? "yes" : "no") : "auto"} aria-label={`Does “${s.heading}” need a film`}
                          onChange={(e) => setNeed(s, e.target.value === "auto" ? null : e.target.value === "yes")}>
                          <option value="auto">Auto ({s.detected ? "needs a film" : "no film"})</option>
                          <option value="yes">Needs a film</option>
                          <option value="no">No film needed</option>
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </div>
      )}

      {dialog?.item && (
        <RecordDialog docsSectionIds={dialog.item.start.docsSectionIds} film={dialog.item.start.filmId} title={dialog.item.title} onClose={() => setDialog(null)} />
      )}
      {dialog?.all && <RecordDialog mode="docs" onClose={() => setDialog(null)} />}
    </div>
  );
}
