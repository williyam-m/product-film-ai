import { Notice } from "../ui/Surfaces";
import { Button, Select } from "../ui/controls";
import { ArrowUpRight } from "lucide-react";
import { api, fmtTime, type Film, type Version } from "../api";
import { copy, useLoad, useSession } from "../hooks";
import StatusPill from "./StatusPill";

interface Stats {
  views: number;
  plays: number;
  completes: number;
  completionRate: number | null;
  actions: number;
  embeds: number;
  guides: number;
  tours: number;
  toursFinished: number;
  topReferrers: [string, number][];
  comparison?: { version_id: number; number: number; plays: number; finishes: number; clicks: number }[];
  published: {
    id: number;
    number: number;
    plays: number;
    views: number;
    actions: number;
    completes: number;
    guides: number;
    tours: number;
    toursFinished: number;
    beats: { id: string; start: number; text: string; reached: number }[];
  } | null;
}

export function StatsPanel({ filmId, onSeek }: { filmId: string; onSeek: (version: number, t: number) => void }) {
  const { data, error, reload } = useLoad<Stats>(`films/${filmId}/stats`);
  if (error) return <Notice tone="error">{error} <Button onClick={reload}>Retry</Button></Notice>;
  if (!data) return <p>Loading stats…</p>;
  const cut = data.published;
  const metrics = [
    ["Views", data.views], ["Plays", data.plays], ["Finished", data.completes],
    ["Completion", data.completionRate === null ? "–" : Math.round(data.completionRate * 100) + "%"],
    ["Embed views", data.embeds], ["Action clicks", data.actions], ["Guide views", data.guides],
    ["Tour views", data.tours], ["Tours finished", data.toursFinished],
  ];
  return <div className="stack">
    <div className="row between"><h3>All versions</h3><Button size="small" onClick={reload}>Refresh</Button></div>
    <dl className="metrics">{metrics.map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {cut && <section className="stack">
      <h3>Step reach · Live v{cut.number}</h3>
      <span className="muted">{cut.views} views · {cut.plays} plays · {cut.completes} finished · {cut.actions} action clicks · {cut.guides} guide views</span>
      {cut.tours > 0 && <span className="muted">{cut.toursFinished} of {cut.tours} tours reached the last screen.</span>}
      {cut.beats.map(b => {
        const percent = cut.plays ? Math.round(b.reached / cut.plays * 100) : 0;
        return <Button variant="plain" className="reach" key={b.id} onClick={() => onSeek(cut.id, b.start)}>
          <span className="row between"><span className="mono">{fmtTime(b.start)}</span>
            <strong>{b.reached} reached {cut.plays ? "· " + percent + "%" : ""}</strong></span>
          <span>{b.text}</span>
          <span className="progress"><span style={{ width: percent + "%" }} /></span>
        </Button>;
      })}
      <p className="muted">Choose a step to watch it. Reach counts plays that entered the step at least once. Viewers can skip ahead or start at a link.</p>
    </section>}
    {data.comparison && data.comparison.length > 1 && <section className="stack">
      <h3>Compare published cuts</h3>
      <table className="t">
        <thead><tr><th>Cut</th><th>Plays</th><th>Finished</th><th>Clicks</th></tr></thead>
        <tbody>{data.comparison.map(v => <tr key={v.version_id}>
          <td>v{v.number}</td><td>{v.plays}</td>
          <td>{v.finishes} · {Math.round(100 * v.finishes / v.plays)}%</td><td>{v.clicks}</td>
        </tr>)}</tbody>
      </table>
      <p className="muted">Up to eight cuts with plays. Audiences and dates can differ. These counts include replays on new page loads.</p>
    </section>}
    {!!data.topReferrers.length && <section><h3>Top referrers</h3>
      <table className="t"><tbody>{data.topReferrers.map(([h, n]) => <tr key={h}><td>{h}</td><td>{n} views</td></tr>)}</tbody></table>
    </section>}
  </div>;
}

function CompareCuts({ live, cut }: { live: Version; cut: Version }) {
  const before = live.timeline?.segments?.filter(s => s.kind === "beat") ?? [];
  const after = cut.timeline?.segments?.filter(s => s.kind === "beat") ?? [];
  const sameTake = live.take_number === cut.take_number;
  const changes: [string, string, string][] = [];
  const compare = (label: string, a: unknown, b: unknown) => {
    if (a !== b) changes.push([label, String(a ?? "–"), String(b ?? "–")]);
  };
  compare("Title", live.title, cut.title);
  compare("Product", live.timeline?.identity?.name, cut.timeline?.identity?.name);
  compare("Palette", live.timeline?.identity?.primary, cut.timeline?.identity?.primary);
  compare("Headline", live.edits.headline, cut.edits.headline);
  compare("Payoff", before.find(s => s.payoff)?.beat_id, after.find(s => s.payoff)?.beat_id);
  compare("Duration", fmtTime(live.duration), fmtTime(cut.duration));
  compare("Action", live.edits.cta?.label, cut.edits.cta?.label);
  compare("Destination", live.edits.cta?.url, cut.edits.cta?.url);
  for (const key of Object.keys({ ...live.style, ...cut.style }) as (keyof Version["style"])[]) {
    compare(key.replaceAll("_", " "), live.edits.style?.[key] ?? live.style[key], cut.edits.style?.[key] ?? cut.style[key]);
  }
  if (sameTake) {
    const old = new Map(before.map(s => [s.beat_id, s]));
    const next = new Map(after.map(s => [s.beat_id, s]));
    for (const id of new Set([...old.keys(), ...next.keys()])) {
      const a = old.get(id), b = next.get(id);
      compare(`Line ${id}`, a?.say, b?.say);
      if (a?.say !== a?.caption || b?.say !== b?.caption) compare(`Caption ${id}`, a?.caption, b?.caption);
      compare(`Chapter ${id}`, a?.chapter, b?.chapter);
      if (id) {
        const focus = (v: Version) => {
          const box = v.edits.beats?.[id]?.framing;
          return box ? [box.x, box.y, box.w, box.h].map(n => Math.round(n * 100) + "%").join(", ") : "Automatic";
        };
        compare(`Focus ${id}`, focus(live), focus(cut));
        compare(`Trim ${id} (s)`, live.edits.beats?.[id]?.trim_end ?? 0, cut.edits.beats?.[id]?.trim_end ?? 0);
      }
    }
  }
  return <section className="stack comparison">
    <h3>Live v{live.number} → v{cut.number}</h3>
    {!sameTake && <div>Different recordings · {before.length} → {after.length} steps. Watch both to compare the scripts.</div>}
    {changes.map(([label, a, b]) => <div key={label}>
      <strong>{label}</strong><div><del>{a}</del> → <ins>{b}</ins></div>
    </div>)}
    <span className="muted">Watch the cut to review footage, voice recordings and visual effects.</span>
  </section>;
}

export function VersionsPanel({ film, current, onPick, onPublish, disabled }: {
  film: Film; current?: number; onPick: (v: Version) => void; onPublish: (v: Version) => void; disabled: boolean;
}) {
  const { me } = useSession();
  const versions = useLoad<Version[]>(`films/${film.id}/versions`, [film.latest_version?.id, film.latest_version?.status, film.published_version?.id]);
  if (versions.error) return <Notice as="p" tone="error">{versions.error}</Notice>;
  return <div className="stack">
    {versions.loading && <p>Loading versions…</p>}
    {versions.data?.map(v => {
      const live = film.published_version?.id === v.id;
      return <div key={v.id} className={`line ${v.id === current ? "active" : ""}`}>
        <div className="row wrap">
          <strong>v{v.number}</strong><span className="muted">Take {v.take_number}</span>
          {live ? <span className="pill ready">Live</span> :
            <StatusPill status={v.awaiting_publish && v.status === "ready" ? "awaiting_publish" : v.status} />}
        </div>
        <span>{v.title}</span>
        <span className="muted">{new Date(v.created_at).toLocaleString()} · {v.duration ? fmtTime(v.duration) : "–"}</span>
        {v.status === "ready" && <div className="row wrap">
          <Button size="small" disabled={v.id === current} onClick={() => onPick(v)}>{v.id === current ? "Watching" : "Watch"}</Button>
          {!live && me?.role !== "viewer" && <Button size="small" disabled={disabled} onClick={() => onPublish(v)}>Publish v{v.number}</Button>}
        </div>}
        {v.id === current && film.published_version && !live && v.status === "ready" &&
          <CompareCuts live={film.published_version} cut={v} />}
      </div>;
    })}
  </div>;
}

export function SharePanel({ film, onChange, time }: { film: Film; onChange: () => void; time?: number }) {
  const { toast, me } = useSession();
  const live = film.published_version;
  const setVis = async (visibility: string) => {
    try {
      await api(`films/${film.id}`, { method: "PATCH", body: { visibility } });
      onChange();
    } catch (e) { toast((e as Error).message); }
  };
  const md = `[![${film.title}](${film.share_url}/poster.jpg)](${film.share_url})`;
  const guide = film.share_url + "/guide";
  const links = [["Share link", film.share_url], ["Guide link", guide]];
  const tour = live?.timeline.tour?.length ? film.share_url + "?tour=1" : null;
  if (tour) {
    links.push(["Interactive tour", tour]);
    if (film.visibility !== "private") links.push(["Tour embed", film.embed_html.replace(film.embed_url, film.embed_url + "?tour=1")]);
  }
  if (time !== undefined) links.push(["Start at " + fmtTime(time), film.share_url + "?t=" + time.toFixed(2)]);
  if (film.visibility !== "private") links.push(["Embed (HTML)", film.embed_html], ["Markdown (README, PRs)", md],
    ["oEmbed", `${new URL(film.share_url).origin}/oembed?url=${encodeURIComponent(film.share_url)}`]);
  return <div className="stack">
    <label className="field">Who can watch
      <Select disabled={me?.role === "viewer"} value={film.visibility} onChange={e => setVis(e.target.value)}>
        <option value="private">Only my workspace</option><option value="unlisted">Anyone with the link</option><option value="public">Public</option>
      </Select>
    </label>
    {!live ? <p>Publish a cut to make this film available.</p> : <>
      <Notice>Links play v{live.number}. {film.visibility === "private" ? "Embeds are disabled for private films." : "Future publications update existing links and embeds."}</Notice>
      <div className="row wrap">
        <a className="btn" href={film.share_url} target="_blank" rel="noreferrer">Open share page <ArrowUpRight size={16} /></a>
        <a className="btn" href={guide} target="_blank" rel="noreferrer">Read guide <ArrowUpRight size={16} /></a>
      </div>
      {tour && <a className="btn primary" href={tour} target="_blank" rel="noreferrer">Try interactive tour · {live?.timeline.tour?.length} steps <ArrowUpRight size={15} /></a>}
      <span className="muted">The guide follows the live cut. Download Guide ZIP under the player for offline HTML, Markdown, step images, the transcript and subtitles.</span>
      {links.map(([label, value]) => (
        <div key={label} className="stack">
          <div className="row between"><strong>{label}</strong>
            <Button size="small" aria-label={`Copy ${label}`} onClick={async () => {
              toast(await copy(value) ? "Copied" : "Select and copy the text below.");
            }}>Copy</Button>
          </div>
          <pre className="code">{value}</pre>
        </div>
      ))}
    </>}
  </div>;
}
