import { Layers, Plus, Video } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ago, type Feature } from "../api";
import PageHeader from "../components/PageHeader";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { useLoad, useSession } from "../hooks";

export default function Features() {
  const { brand } = useSession();
  const data = useLoad<{ features: Feature[]; docsSectionsWithoutFilm: number }>(brand ? `features?brandId=${brand.id}&limit=50` : null);
  const [title, setTitle] = useState("");
  const [routes, setRoutes] = useState("");
  const [desc, setDesc] = useState("");
  const [record, setRecord] = useState<Feature | null>(null);
  const [error, setError] = useState<string | null>(null);

  const add = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("features", { body: { brand: brand?.id, title, description: desc, routes: routes.split(",").map((r) => r.trim()).filter(Boolean) } });
      setTitle(""); setRoutes(""); setDesc("");
      void data.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div>
      <PageHeader title="Features" description="Track which features have a film. Your agent and GitHub webhook can add new features here." />
      <div className="collection">
        <form className="card stack composer" onSubmit={add}>
          <h3><Plus size={19} /> Add a feature</h3>
          <label className="field">Title<input className="input" required value={title} onChange={e => setTitle(e.target.value)} placeholder="Send an invoice" /></label>
          <label className="field">Likely routes (comma separated)<input className="input" value={routes} onChange={e => setRoutes(e.target.value)} placeholder="/invoices/new" /></label>
          <label className="field">Description<textarea className="textarea" value={desc} onChange={e => setDesc(e.target.value)} /></label>
          {error && <div className="notice err" role="alert">{error}</div>}
          <button className="btn primary">Add feature</button>
        </form>
        <section className="stack">
          {data.error && <div role="alert" className="notice err">{data.error}</div>}
          {data.loading && <p role="status">Loading features…</p>}
          {data.data?.features.length === 0 && <div className="card empty"><Layers size={32} /><h3>No features yet</h3></div>}
          {data.data?.features.map(f => (
            <article key={f.id} className="card stack">
              <div className="row between wrap">
                <h3>{f.title}</h3>
                <span className="muted">{f.source}{f.external_ref && <> · <a href={f.external_ref} target="_blank" rel="noreferrer">PR</a></>} · {ago(f.created_at)}</span>
              </div>
              {f.description && <div>{f.description}</div>}
              <div className="mono muted">{f.id} {f.routes.join(" ")}</div>
              {f.films.map(x => <div key={x.id} className="row wrap"><Video size={16} />
                <Link to={`/studio/${x.id}`}>{x.title}</Link><StatusPill status={x.status} />
              </div>)}
              <div className="row wrap item-tools">
                <span className="muted">{f.films.length === 0 ? "No film yet" : `${f.films.length} ${f.films.length === 1 ? "film" : "films"}`}</span>
                <span className="spacer" />
                <button className="btn small" onClick={() => setRecord(f)}>{f.films.length ? "Record another" : "Record a film"}</button>
                <button className="btn small danger ghost" onClick={async () => {
                  try {
                    await api(`features/${f.id}`, { method: "DELETE" });
                    void data.reload();
                  } catch (e) { setError((e as Error).message); }
                }}>Delete</button>
              </div>
            </article>
          ))}
          {data.data && data.data.docsSectionsWithoutFilm > 0 && (
            <p className="muted">{data.data.docsSectionsWithoutFilm} docs sections still need a film. See <Link to="/docs">Docs</Link>.</p>
          )}
        </section>
      </div>
      {record && <RecordDialog featureIds={[record.id]} title={record.title} onClose={() => setRecord(null)} />}
    </div>
  );
}
