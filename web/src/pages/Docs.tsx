import { useState, type FormEvent } from "react";
import { api, ago, type DocsSource } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { copy, useInterval, useLoad, useSession } from "../hooks";

interface Todo {
  sources: DocsSource[];
  toRecord: { page: string; title: string; docsSectionIds: string[]; sections: string[] }[];
  withFilm: number;
}
interface Embeds { pages: { page: string; embeds: { heading: string; film: string; snippet: string }[] }[] }

export default function Docs() {
  const { brand, toast } = useSession();
  const todo = useLoad<Todo>(brand ? `docs/todo?brandId=${brand.id}` : null);
  const [fmt, setFmt] = useState("mdx");
  const embeds = useLoad<Embeds>(brand ? `docs/embeds?brandId=${brand.id}&format=${fmt}` : null, [fmt]);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [record, setRecord] = useState<Todo["toRecord"][number] | null>(null);
  const reading = todo.data?.sources.some((s) => s.status === "queued" || s.status === "reading");
  useInterval(() => void todo.reload(), reading ? 2000 : null);

  const connect = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("docs/sources", { body: { brand: brand?.id, url } });
      setUrl("");
      void todo.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Docs films</h1>
          <p>product-film-ai reads your docs, finds the sections that show something being done in the app, and your agent records them. Embeds always play the newest take.</p>
        </div>
      </div>
      <form className="card row wrap" onSubmit={connect} style={{ marginBottom: 20 }}>
        <input className="input" style={{ flex: 1, minWidth: 260 }} type="url" required placeholder="https://docs.yourproduct.com" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Docs address" />
        <button className="btn primary">Connect docs</button>
        <span className="muted" style={{ fontSize: 13 }}>Any static docs site; Mintlify, GitBook and Docusaurus via llms.txt or sitemap.xml.</span>
        {error && <div className="notice err" style={{ width: "100%" }}>{error}</div>}
      </form>
      {todo.data?.sources.map((s) => (
        <div key={s.id} className="card row wrap" style={{ marginBottom: 10 }}>
          <b>{s.url}</b><StatusPill status={s.status === "done" ? "ready" : s.status === "failed" ? "failed" : "rendering"} />
          <span className="muted">{s.pages_read} pages · {s.sections.show_action} of {s.sections.total} sections show an action · {s.sections.with_film} have a film · read {ago(s.last_read_at)}</span>
          {s.error && <span className="notice err">{s.error}</span>}
          <span className="spacer" />
          <button className="btn small" onClick={async () => { await api(`docs/sources/${s.id}`, { method: "POST" }); void todo.reload(); }}>Read again</button>
          <button className="btn small ghost" onClick={async () => { await api(`docs/sources/${s.id}`, { method: "DELETE" }); void todo.reload(); }}>Remove</button>
        </div>
      ))}
      <div className="grid2" style={{ alignItems: "start", marginTop: 20 }}>
        <div className="card">
          <h3>Films to record ({todo.data?.toRecord.length ?? 0})</h3>
          {todo.data?.toRecord.length === 0 && <p className="muted">Every section that shows an action has a film.</p>}
          {todo.data?.toRecord.map((r) => (
            <div key={r.page} className="line" style={{ marginBottom: 8 }}>
              <b>{r.title}</b>
              <div className="muted" style={{ fontSize: 13 }}>{r.sections.join(" · ")}</div>
              <div className="row"><a className="muted" style={{ fontSize: 12 }} href={r.page} target="_blank" rel="noreferrer">{r.page}</a><span className="spacer" /><button className="btn small primary" onClick={() => setRecord(r)}>Record</button></div>
            </div>
          ))}
        </div>
        <div className="card">
          <div className="row"><h3>Embeds for your docs</h3><span className="spacer" />
            <select className="select" style={{ width: 130 }} value={fmt} onChange={(e) => setFmt(e.target.value)} aria-label="Embed format">
              {["mdx", "html", "gitbook", "markdown", "link"].map((x) => <option key={x}>{x}</option>)}
            </select>
          </div>
          {embeds.data?.pages.length === 0 && <p className="muted">No finished docs films yet. Or ask your agent: <i>“run film_embed_docs and add the embeds to our docs”</i>.</p>}
          {embeds.data?.pages.map((p) => (
            <div key={p.page} className="stack" style={{ marginTop: 10 }}>
              <div className="muted" style={{ fontSize: 12 }}>{p.page}</div>
              {p.embeds.map((e) => (
                <div key={e.heading + e.film}>
                  <div className="row"><b style={{ fontSize: 13 }}>Under “{e.heading}”</b><span className="spacer" /><button className="btn small" onClick={async () => { await copy(e.snippet); toast("Copied"); }}>Copy</button></div>
                  <pre className="code" style={{ fontSize: 11.5 }}>{e.snippet}</pre>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      {record && <RecordDialog docsSectionIds={record.docsSectionIds} title={record.title} onClose={() => setRecord(null)} />}
    </div>
  );
}
