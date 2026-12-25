import { BookOpen, Clapperboard, GitBranch, Palette, Plug, RefreshCw, Save } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, MUSIC, VOICES, type Brand as BrandT, type FilmStyle, type LookSource, type Runner } from "../api";
import { DirectionControls } from "../components/Direction";
import FrameSelect from "../components/FrameSelect";
import { copy, useInterval, useLoad, useSession } from "../hooks";

const SOURCE: Record<LookSource, string> = {
  you: "set by you",
  app: "from your product",
  website: "from your website",
  default: "default",
};

export default function Brand() {
  const { me, brand, refresh, toast } = useSession();
  const [b, setB] = useState<BrandT | null>(brand);
  const [secret, setSecret] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const runners = useLoad<Runner[]>("runners");
  useEffect(() => setB(brand), [brand]);
  useEffect(() => {
    if (brand) void api<BrandT>(`brands/${brand.id}`).then((x) => setSecret(x.github_webhook_secret ?? null)).catch(() => {});
  }, [brand]);
  useInterval(() => void refresh(), b?.read_status === "queued" || b?.read_status === "reading" ? 2000 : null);
  if (!b) return null;
  const st = b.style;
  const setStyle = (p: Partial<FilmStyle>) => setB({ ...b, style: { ...st, ...p } });
  const noRunner = runners.data?.length === 0;
  const locked = b.locked ?? [];
  const isLocked = (key: string) => locked.includes(key);
  // What films are cut in: a value set by hand, else what was learned from the product or website.
  const shown = (section: "colors" | "fonts", k: string): string =>
    isLocked(`${section}.${k}`) ? (b[section] as Record<string, string>)[k] : ((b.look?.[section] as Record<string, string> | undefined)?.[k] ?? (b[section] as Record<string, string>)[k]);
  const source = (key: string): string => (isLocked(key) ? SOURCE.you : SOURCE[b.look?.sources[key] ?? "default"]);
  const setLook = (section: "colors" | "fonts", k: string, v: string) =>
    setB({ ...b, [section]: { ...b[section], [k]: v }, locked: Array.from(new Set([...locked, `${section}.${k}`])) });
  const unlock = (key: string) => setB({ ...b, locked: locked.filter((x) => x !== key) });

  const save = async () => {
    setError(null);
    try {
      await api(`brands/${b.id}`, {
        method: "PATCH",
        body: {
          name: b.name, website: b.website, colors: b.colors, fonts: b.fonts, locked, style: b.style, badge: b.badge, repo_remotes: b.repo_remotes,
          notify_webhook_url: b.notify_webhook_url, post_webhook_url: b.post_webhook_url,
          auto_refresh: b.auto_refresh, auto_refresh_publish: b.auto_refresh_publish, pr_films: b.pr_films,
        },
      });
      await refresh();
      toast("Saved");
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const uploadLogo = async (file: File) => {
    const form = new FormData();
    form.append("logo", file);
    try {
      await api(`brands/${b.id}`, { method: "PATCH", form });
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const hook = `${me?.publicUrl ?? location.origin}/api/v1/integrations/github/${b.id}`;

  return (
    <div className="brand-page">
      <PageHeader title="Brand & look" description="Set your film defaults. Your choices take priority over colours and fonts detected in your product or website." />
      <div className="brand-tools">
        <nav aria-label="Brand sections">
          <a href="#identity">Identity</a>
          <a href="#defaults">Film defaults</a>
          <a href="#updates">Updates</a>
          <a href="#integrations">Integrations</a>
          <a href="#github">GitHub</a>
          <a href="#embeds">Embeds</a>
        </nav>
        <button className="btn primary" onClick={save}><Save size={16} /> Save</button>
      </div>
      {error && <div className="notice err" style={{ marginBottom: 12 }}>{error}</div>}
      <div className="grid2" style={{ alignItems: "start" }}>
        <div className="card stack" id="identity">
          <h3><Palette size={19} /> Brand</h3>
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
              <div key={k} className="field">
                <label htmlFor={`color-${k}`}>{k[0].toUpperCase() + k.slice(1)}</label>
                <div className="row"><input type="color" value={shown("colors", k)} onChange={(e) => setLook("colors", k, e.target.value)} aria-label={`${k} colour`} />
                  <input id={`color-${k}`} className="input mono" value={shown("colors", k)} onChange={(e) => setLook("colors", k, e.target.value)} /></div>
                <LookSourceLine text={source(`colors.${k}`)} onReset={isLocked(`colors.${k}`) ? () => unlock(`colors.${k}`) : undefined} />
              </div>
            ))}
          </div>
          <div className="grid2">
            {(["heading", "body"] as const).map((k) => (
              <div key={k} className="field">
                <label htmlFor={`font-${k}`}>{k === "heading" ? "Heading font" : "Body font"}</label>
                <input id={`font-${k}`} className="input" value={shown("fonts", k)} onChange={(e) => setLook("fonts", k, e.target.value)} placeholder="A Google Fonts family" />
                <LookSourceLine text={source(`fonts.${k}`)} onReset={isLocked(`fonts.${k}`) ? () => unlock(`fonts.${k}`) : undefined} />
              </div>
            ))}
          </div>
          <div className="muted" style={{ fontSize: 13 }}>Title cards, captions, callouts and end cards follow these. Fonts load from Google Fonts; a font it does not have falls back to Inter and Source Serif 4.</div>
          <label className="check"><input type="checkbox" checked={b.badge} onChange={(e) => setB({ ...b, badge: e.target.checked })} />“Made with product-film-ai” on the end card</label>
        </div>

        <div className="card stack" id="defaults">
          <h3><Clapperboard size={19} /> Film defaults</h3>
          <label className="field">Narrator<select className="select" value={st.voice} onChange={(e) => setStyle({ voice: e.target.value })}>{VOICES.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</select></label>
          <div className="grid2">
            <label className="field">Music<select className="select" value={st.music} onChange={(e) => setStyle({ music: e.target.value })}>{MUSIC.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
            <label className="field">Background<select className="select" value={st.background} onChange={(e) => setStyle({ background: e.target.value })}><option value="brand">Brand gradient</option><option value="light">Light</option><option value="dark">Dark</option></select></label>
          </div>
          <FrameSelect value={st.frame} onChange={(frame) => setStyle({ frame })} />
          <DirectionControls style={st} onChange={setStyle} />
          {([["cursor", "Smooth cursor"], ["click_sounds", "Click sounds"], ["key_sounds", "Key sounds"], ["end_card", "End card"]] as [keyof FilmStyle, string][]).map(([k, l]) => (
            <label key={k} className="check"><input type="checkbox" checked={!!st[k]} onChange={(e) => setStyle({ [k]: e.target.checked } as Partial<FilmStyle>)} />{l}</label>
          ))}
          <label className="check"><input type="checkbox" checked={st.zoom !== "off"} onChange={(e) => setStyle({ zoom: e.target.checked ? "auto" : "off" })} />Auto zoom</label>
        </div>

        <div className="card stack" id="updates">
          <h3><RefreshCw size={19} /> Keep films current</h3>
          <p className="muted" style={{ fontSize: 14, margin: 0 }}>
            A film goes out of date when a push touches the code it watches or a docs section it shows changes. A <Link to="/runners">runner</Link> can record the new take with its own coding agent, nobody at the keyboard.
          </p>
          <label className="field">When a film goes out of date
            <select className="select" value={b.auto_refresh} onChange={(e) => setB({ ...b, auto_refresh: e.target.value as BrandT["auto_refresh"] })}>
              <option value="off">Flag it; we re-record by hand</option>
              <option value="docs">Re-record films in the docs on a runner</option>
              <option value="all">Re-record every film on a runner</option>
            </select>
          </label>
          <label className="check"><input type="checkbox" checked={b.auto_refresh_publish} disabled={b.auto_refresh === "off"} onChange={(e) => setB({ ...b, auto_refresh_publish: e.target.checked })} />Publish re-recorded takes as soon as they are ready (otherwise they wait for you)</label>
          <label className="check"><input type="checkbox" checked={b.pr_films} onChange={(e) => setB({ ...b, pr_films: e.target.checked })} />A film of every merged pull request (GitHub webhook or GitHub Action)</label>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>The agent reads the change first and records nothing for refactors, tests or CI. The GitHub Action needs a key from <Link to="/settings">Settings</Link>.</p>
          {noRunner && (b.auto_refresh !== "off" || b.pr_films) && <div className="notice">No runner yet: start <code>pfa runner</code> on a machine with your repo, or nothing is recorded.</div>}
        </div>

        <div className="card stack" id="integrations">
          <h3><Plug size={19} /> Integrations</h3>
          <label className="field">Repos for this brand (git remotes, one per line)
            <textarea className="textarea mono" value={b.repo_remotes.join("\n")} onChange={(e) => setB({ ...b, repo_remotes: e.target.value.split("\n").map((x) => x.trim()).filter(Boolean) })} placeholder="git@github.com:acme/app.git" />
          </label>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Takes recorded in these repos are filed under this brand, and runners with them get its jobs.</p>
          <label className="field">“Film ready” webhook (Slack-compatible)<input className="input" type="url" value={b.notify_webhook_url} onChange={(e) => setB({ ...b, notify_webhook_url: e.target.value })} placeholder="https://hooks.slack.com/…" /></label>
          <label className="field">Post webhook (Zapier, Make, n8n, Buffer…)<input className="input" type="url" value={b.post_webhook_url} onChange={(e) => setB({ ...b, post_webhook_url: e.target.value })} /></label>
        </div>

        <div className="card stack" id="github">
          <h3><GitBranch size={19} /> GitHub webhook</h3>
          <p className="muted" style={{ fontSize: 14, margin: 0 }}>In your repo: Settings → Webhooks → Add webhook, content type <code>application/json</code>, events <b>push</b> and <b>pull requests</b>. Pushes that touch a film's watched paths flag it; merged pull requests become features (and films, when turned on above).</p>
          <label className="field">Payload URL
            <div className="row"><input className="input mono" readOnly value={hook} /><button className="btn small" onClick={async () => { await copy(hook); toast("Copied"); }}>Copy</button></div>
          </label>
          <label className="field">Secret
            <div className="row"><input className="input mono" readOnly value={secret ?? "(owners and editors only)"} />{secret && <button className="btn small" onClick={async () => { await copy(secret); toast("Copied"); }}>Copy</button>}</div>
          </label>
        </div>

        <div className="card stack" id="embeds">
          <h3><BookOpen size={19} /> Docs embeds</h3>
          <p className="muted" style={{ fontSize: 14, margin: 0 }}>One script tag on your docs site places every docs film under its heading and keeps it current. The key only lists this brand's published, non-private docs films.</p>
          <pre className="code" style={{ fontSize: 11.5 }}>{`<script async src="${me?.publicUrl ?? location.origin}/embed.js" data-key="${b.embed_key}"></script>`}</pre>
          <div><Link className="btn small" to="/docs">Open docs films</Link></div>
        </div>
      </div>
    </div>
  );
}

function LookSourceLine({ text, onReset }: { text: string; onReset?: () => void }) {
  return (
    <span className="muted" style={{ fontSize: 12 }}>
      {text}
      {onReset && <> · <button type="button" className="btn small" style={{ padding: "0 6px" }} onClick={onReset}>Use your product's</button></>}
    </span>
  );
}
