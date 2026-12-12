import { useEffect, useState } from "react";
import { api, MUSIC, VOICES, type Brand as BrandT, type FilmStyle } from "../api";
import { useInterval, useSession } from "../hooks";

export default function Brand() {
  const { me, brand, refresh, toast } = useSession();
  const [b, setB] = useState<BrandT | null>(brand);
  const [secret, setSecret] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setB(brand), [brand]);
  useEffect(() => {
    if (brand) void api<BrandT>(`brands/${brand.id}`).then((x) => setSecret(x.github_webhook_secret ?? null)).catch(() => {});
  }, [brand]);
  useInterval(() => void refresh(), b?.read_status === "queued" || b?.read_status === "reading" ? 2000 : null);
  if (!b) return null;
  const st = b.style;
  const setStyle = (p: Partial<FilmStyle>) => setB({ ...b, style: { ...st, ...p } });

  const save = async () => {
    setError(null);
    try {
      await api(`brands/${b.id}`, { method: "PATCH", body: { name: b.name, website: b.website, colors: b.colors, style: b.style, badge: b.badge, repo_remotes: b.repo_remotes, notify_webhook_url: b.notify_webhook_url, post_webhook_url: b.post_webhook_url } });
      await refresh();
      toast("Saved");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const uploadLogo = async (file: File) => {
    const form = new FormData();
    form.append("logo", file);
    const csrf = document.cookie.match(/csrftoken=([^;]+)/)?.[1] ?? "";
    await fetch(`/api/v1/brands/${b.id}`, { method: "PATCH", body: form, headers: { "X-CSRFToken": csrf }, credentials: "same-origin" });
    await refresh();
  };
  const hook = `${me?.publicUrl ?? location.origin}/api/v1/integrations/github/${b.id}`;

  return (
    <div>
      <div className="page-head">
        <div><h1>Brand & look</h1><p>Every film is cut in your brand. We read your logo, colours and fonts from your website; adjust anything.</p></div>
        <button className="btn primary" onClick={save}>Save</button>
      </div>
      {error && <div className="notice err" style={{ marginBottom: 12 }}>{error}</div>}
      <div className="grid2" style={{ alignItems: "start" }}>
        <div className="card stack">
          <h3>Brand</h3>
          <label className="field">Name<input className="input" value={b.name} onChange={(e) => setB({ ...b, name: e.target.value })} /></label>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label className="field" style={{ flex: 1 }}>Website<input className="input" type="url" value={b.website} onChange={(e) => setB({ ...b, website: e.target.value })} placeholder="https://acme.com" /></label>
            <button className="btn" disabled={!b.website} onClick={async () => { await save(); await api(`brands/${b.id}/read`, { method: "POST" }); await refresh(); }}>Read from website</button>
          </div>
          {b.read_status !== "idle" && <div className={`notice ${b.read_status === "failed" ? "err" : b.read_status === "done" ? "ok" : ""}`}>Website read: {b.read_status}{b.read_error ? ` · ${b.read_error}` : ""}</div>}
          <div className="row">
            {b.logo_url ? <img src={new URL(b.logo_url, location.origin).pathname} alt="Logo" style={{ height: 48, background: "#fff", padding: 6, border: "1px solid var(--line)" }} /> : <span className="muted">No logo</span>}
            <label className="btn small">Upload logo<input type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={(e) => e.target.files?.[0] && uploadLogo(e.target.files[0])} /></label>
          </div>
          <div className="grid2">
            {(["primary", "accent", "background", "text"] as const).map((k) => (
              <label key={k} className="field">{k[0].toUpperCase() + k.slice(1)}
                <div className="row"><input type="color" value={b.colors[k]} onChange={(e) => setB({ ...b, colors: { ...b.colors, [k]: e.target.value } })} aria-label={`${k} colour`} />
                  <input className="input mono" value={b.colors[k]} onChange={(e) => setB({ ...b, colors: { ...b.colors, [k]: e.target.value } })} /></div>
              </label>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 13 }}>Fonts on your site: {b.fonts.heading} / {b.fonts.body}</div>
          <label className="check"><input type="checkbox" checked={b.badge} onChange={(e) => setB({ ...b, badge: e.target.checked })} />“Made with product-film-ai” on the end card</label>
        </div>
        <div className="card stack">
          <h3>Film defaults</h3>
          <label className="field">Narrator<select className="select" value={st.voice} onChange={(e) => setStyle({ voice: e.target.value })}>{VOICES.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></label>
          <div className="grid2">
            <label className="field">Music<select className="select" value={st.music} onChange={(e) => setStyle({ music: e.target.value })}>{MUSIC.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
            <label className="field">Background<select className="select" value={st.background} onChange={(e) => setStyle({ background: e.target.value })}><option value="brand">Brand gradient</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
          </div>
          {([["burn_captions", "Burned-in captions"], ["cursor", "Smooth cursor"], ["click_sounds", "Click sounds"], ["key_sounds", "Key sounds"], ["title_card", "Title card"], ["end_card", "End card"]] as [keyof FilmStyle, string][]).map(([k, l]) => (
            <label key={k} className="check"><input type="checkbox" checked={!!st[k]} onChange={(e) => setStyle({ [k]: e.target.checked } as Partial<FilmStyle>)} />{l}</label>
          ))}
          <label className="check"><input type="checkbox" checked={st.zoom !== "off"} onChange={(e) => setStyle({ zoom: e.target.checked ? "auto" : "off" })} />Auto zoom</label>
        </div>
        <div className="card stack">
          <h3>Integrations</h3>
          <label className="field">Repos for this brand (git remotes, one per line)
            <textarea className="textarea mono" value={b.repo_remotes.join("\n")} onChange={(e) => setB({ ...b, repo_remotes: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) })} placeholder="git@github.com:acme/app.git" />
          </label>
          <label className="field">“Film ready” webhook (Slack-compatible)<input className="input" type="url" value={b.notify_webhook_url} onChange={(e) => setB({ ...b, notify_webhook_url: e.target.value })} placeholder="https://hooks.slack.com/…" /></label>
          <label className="field">Post webhook (Zapier, Make, n8n, Buffer…)<input className="input" type="url" value={b.post_webhook_url} onChange={(e) => setB({ ...b, post_webhook_url: e.target.value })} /></label>
        </div>
        <div className="card stack">
          <h3>GitHub: stale films & new features</h3>
          <p className="muted" style={{ fontSize: 14 }}>Add a webhook to your repo (Settings → Webhooks) for <b>push</b> and <b>pull request</b> events, content type JSON. Pushes that touch a film's watched paths flag it; merged PRs become features.</p>
          <label className="field">Payload URL<input className="input mono" readOnly value={hook} /></label>
          <label className="field">Secret<input className="input mono" readOnly value={secret ?? "(owners and editors only)"} /></label>
        </div>
      </div>
    </div>
  );
}
