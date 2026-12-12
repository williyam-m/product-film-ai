import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ago, type Feature } from "../api";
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
      <div className="page-head">
        <div>
          <h1>Features</h1>
          <p>What your product does, and which parts have a film. Merged pull requests land here through the GitHub webhook; agents add the features they build.</p>
        </div>
      </div>
      <form className="card stack" onSubmit={add} style={{ marginBottom: 20 }}>
        <h3>Add a feature</h3>
        <div className="grid2">
          <label className="field">Title<input className="input" required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Send an invoice" /></label>
          <label className="field">Likely routes (comma separated)<input className="input" value={routes} onChange={(e) => setRoutes(e.target.value)} placeholder="/invoices/new" /></label>
        </div>
        <label className="field">Description<textarea className="textarea" value={desc} onChange={(e) => setDesc(e.target.value)} /></label>
        {error && <div className="notice err">{error}</div>}
        <div><button className="btn primary">Add feature</button></div>
      </form>
      <div className="card">
        <table className="t">
          <thead><tr><th>Feature</th><th>Source</th><th>Films</th><th /></tr></thead>
          <tbody>
            {data.data?.features.map((f) => (
              <tr key={f.id}>
                <td><b>{f.title}</b><div className="muted mono" style={{ fontSize: 12 }}>{f.id} {f.routes.join(" ")}</div></td>
                <td className="muted">{f.source}{f.external_ref && <> · <a href={f.external_ref} target="_blank" rel="noreferrer">PR</a></>}<div>{ago(f.created_at)}</div></td>
                <td>
                  {f.films.length === 0 ? <span className="muted">No film yet</span> : f.films.map((x) => (
                    <div key={x.id} className="row" style={{ gap: 6 }}><Link to={`/studio/${x.id}`}>{x.title}</Link><StatusPill status={x.status} /></div>
                  ))}
                </td>
                <td style={{ textAlign: "right" }}>
                  <button className="btn small primary" onClick={() => setRecord(f)}>{f.films.length ? "Record another" : "Record a film"}</button>{" "}
                  <button className="btn small ghost" onClick={async () => { await api(`features/${f.id}`, { method: "DELETE" }); void data.reload(); }}>Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {data.data?.features.length === 0 && <div className="empty">No features yet.</div>}
        {data.data && data.data.docsSectionsWithoutFilm > 0 && (
          <p className="muted" style={{ marginTop: 12 }}>{data.data.docsSectionsWithoutFilm} docs sections still need a film. See <Link to="/docs">Docs</Link>.</p>
        )}
      </div>
      {record && <RecordDialog featureIds={[record.id]} title={record.title} onClose={() => setRecord(null)} />}
    </div>
  );
}
