import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError, fmtTime, MUSIC, VOICES, type BeatEdit, type Comment, type Edits, type Film, type FilmStyle, type Segment, type Version } from "../api";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { copy, useInterval, useLoad, useSession } from "../hooks";

type Tab = "script" | "look" | "comments" | "booth" | "share" | "versions" | "stats";

function rel(url: string | null): string | undefined {
  if (!url) return undefined;
  try {
    const u = new URL(url);
    return u.pathname + u.search;
  } catch {
    return url;
  }
}

export default function Studio() {
  const { filmId = "" } = useParams();
  const { brand, toast } = useSession();
  const nav = useNavigate();
  const film = useLoad<Film>(`films/${filmId}`);
  const [tab, setTab] = useState<Tab>("script");
  const [edits, setEdits] = useState<Edits>({});
  const [t, setT] = useState(0);
  const [viewing, setViewing] = useState<Version | null>(null);
  const [rerecord, setRerecord] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);

  const f = film.data;
  const latest = f?.latest_version ?? null;
  const shown = viewing ?? (latest?.status === "ready" ? latest : f?.published_version ?? latest);
  const rendering = latest && (latest.status === "queued" || latest.status === "rendering");
  useInterval(() => void film.reload(), rendering ? 2000 : null);
  useEffect(() => setEdits({}), [latest?.id]);

  const segments: Segment[] = shown?.timeline?.segments ?? [];
  const duration = shown?.duration || 1;
  const activeSeg = segments.find((s) => t >= s.out_start && t < s.out_end);
  const dirty = Object.keys(edits).length > 0;

  const seek = (s: number) => {
    if (video.current) {
      video.current.currentTime = s;
      void video.current.play().catch(() => {});
    }
  };

  const setBeat = (id: string, patch: BeatEdit) =>
    setEdits((e) => ({ ...e, beats: { ...(e.beats ?? {}), [id]: { ...(e.beats?.[id] ?? {}), ...patch } } }));

  const render = async () => {
    setError(null);
    try {
      await api(`films/${filmId}/versions`, { body: { edits } });
      setEdits({});
      setViewing(null);
      toast("Rendering a new cut");
      void film.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (film.error) return <div className="notice err">{film.error}</div>;
  if (!f) return null;
  const take = f.latest_take;
  const baseEdits = latest?.edits ?? {};
  const style: Partial<FilmStyle> = { ...(brand?.style ?? {}), ...(latest?.style ?? {}), ...(baseEdits.style ?? {}), ...(edits.style ?? {}) };

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="kicker">Studio · {f.kind} film</div>
          <h1>{edits.title ?? baseEdits.title ?? f.title}</h1>
          <div className="row wrap" style={{ marginTop: 8 }}>
            <StatusPill status={f.status} />
            {latest?.awaiting_publish && latest.status === "ready" && <span className="pill awaiting_publish">New take waits for you</span>}
            <span className="muted" style={{ fontSize: 13 }}>Take {take?.number ?? "–"} · version {latest?.number ?? "–"} · {f.views} views</span>
          </div>
        </div>
        <div className="row wrap">
          <button className="btn" onClick={() => setRerecord(true)}>Re-record with my agent</button>
          {latest?.awaiting_publish && latest.status === "ready" && (
            <button className="btn dark" onClick={async () => { await api(`films/${filmId}/versions/${latest.id}/publish`, { method: "POST" }); toast("Published"); void film.reload(); }}>
              Publish this take
            </button>
          )}
          <button className="btn primary" disabled={!dirty || !!rendering} onClick={render}>
            {rendering ? "Rendering…" : dirty ? "Render new cut" : "No changes"}
          </button>
        </div>
      </div>

      {f.stale && (
        <div className="notice" style={{ marginBottom: 16 }}>
          <b>This film may be out of date.</b>{" "}
          {f.stale_reasons.slice(-3).map((r, i) => (
            <span key={i} className="muted">{r.type === "code" ? `${r.path} changed in ${r.commit?.slice(0, 7)} “${r.message}”` : `Docs section “${r.heading}” changed`}{i < 2 ? " · " : ""}</span>
          ))}{" "}
          Ask your agent to run <code>film_changes</code> and re-record, or mark it accurate.
          <button className="btn small" style={{ marginLeft: 8 }} onClick={async () => { await api(`films/${filmId}/still-accurate`, { body: { reason: "Checked in the studio" } }); void film.reload(); }}>
            Still accurate
          </button>
        </div>
      )}
      {error && <div className="notice err" style={{ marginBottom: 12 }}>{error}</div>}

      <div className="studio">
        <div>
          <div className="player-box">
            {shown?.video_url ? (
              <video
                ref={video}
                key={shown.id}
                src={rel(shown.video_url)}
                poster={rel(shown.poster_url)}
                controls
                playsInline
                onTimeUpdate={(e) => setT(e.currentTarget.currentTime)}
              >
                {shown.captions_url && <track kind="captions" src={rel(shown.captions_url)} srcLang="en" label="English" />}
              </video>
            ) : null}
            {(rendering || latest?.status === "failed" || !shown?.video_url) && (
              <div className="overlay">
                {latest?.status === "failed" ? (
                  <div><b>The render failed.</b><div style={{ fontSize: 13, opacity: .8, maxWidth: 520 }}>{latest.error.slice(-300)}</div></div>
                ) : (
                  <div style={{ width: 320 }}>
                    <div className="serif" style={{ fontSize: 26, color: "#fff" }}>{latest?.stage || "Queued"}</div>
                    <div className="progress" style={{ marginTop: 10 }}><div style={{ width: `${Math.round((latest?.progress ?? 0) * 100)}%` }} /></div>
                  </div>
                )}
              </div>
            )}
          </div>
          <div
            className="timeline"
            role="slider"
            aria-label="Timeline"
            aria-valuemin={0}
            aria-valuemax={duration}
            aria-valuenow={t}
            onClick={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              seek(((e.clientX - r.left) / r.width) * duration);
            }}
          >
            {segments.map((s, i) => (
              <div
                key={i}
                className={`seg ${s.kind !== "beat" ? "card" : ""} ${activeSeg === s ? "active" : ""} ${s.payoff ? "payoff" : ""}`}
                style={{ left: `${(s.out_start / duration) * 100}%`, width: `calc(${((s.out_end - s.out_start) / duration) * 100}% - 2px)` }}
                title={s.say || s.kind}
              >
                {s.kind === "beat" ? s.say : s.kind === "title" ? "Title" : "End"}
              </div>
            ))}
            <div className="head" style={{ left: `${(t / duration) * 100}%` }} />
          </div>
          <div className="row" style={{ marginTop: 6, fontSize: 13 }}>
            <span className="muted mono">{fmtTime(t)} / {fmtTime(duration)}</span>
            {shown && latest && shown.id !== latest.id && <button className="btn small ghost" onClick={() => setViewing(null)}>Back to latest</button>}
            <span className="spacer" />
            {shown?.video_url && <a className="btn small" href={`${rel(shown.video_url)}`} download>Download MP4</a>}
            {shown?.social_url && <a className="btn small" href={rel(shown.social_url)} download>Social clip (4:5)</a>}
            {shown?.gif_url && <a className="btn small" href={rel(shown.gif_url)} download>GIF</a>}
          </div>
        </div>

        <div>
          <div className="tabs" role="tablist">
            {(["script", "look", "comments", "booth", "share", "versions", "stats"] as Tab[]).map((x) => (
              <button key={x} role="tab" aria-selected={tab === x} className={tab === x ? "on" : ""} onClick={() => setTab(x)}>
                {x[0].toUpperCase() + x.slice(1)}
              </button>
            ))}
          </div>
          {tab === "script" && take && (
            <div className="stack">
              <label className="field">Title<input className="input" value={edits.title ?? baseEdits.title ?? f.title} onChange={(e) => setEdits({ ...edits, title: e.target.value })} /></label>
              <div className="grid2">
                <label className="field">Kicker<input className="input" value={edits.kicker ?? baseEdits.kicker ?? ""} onChange={(e) => setEdits({ ...edits, kicker: e.target.value })} /></label>
                <label className="field">Subtitle<input className="input" value={edits.subtitle ?? baseEdits.subtitle ?? ""} onChange={(e) => setEdits({ ...edits, subtitle: e.target.value })} /></label>
              </div>
              {take.beats.map((b) => {
                const be = { ...(baseEdits.beats?.[b.id] ?? {}), ...(edits.beats?.[b.id] ?? {}) };
                const seg = segments.find((s) => s.beat_id === b.id);
                return (
                  <div key={b.id} className={`line ${activeSeg?.beat_id === b.id ? "active" : ""} ${be.hidden ? "hidden" : ""}`}>
                    <div className="meta">
                      <span className="mono">{b.id}</span>
                      {seg && <button className="btn small ghost" onClick={() => seek(seg.out_start)}>{fmtTime(seg.out_start)}</button>}
                      {b.payoff && <span className="pill rendering">payoff</span>}
                      <span>{b.steps.map((s) => s.intent || s.action).join(" → ") || "hold"}</span>
                    </div>
                    <textarea className="textarea" aria-label={`Line ${b.id}`} value={be.say ?? b.say} onChange={(e) => setBeat(b.id, { say: e.target.value })} />
                    <div className="grid2">
                      <input className="input" placeholder="Caption (if different)" value={be.caption ?? b.caption ?? ""} onChange={(e) => setBeat(b.id, { caption: e.target.value })} />
                      <input className="input" placeholder="Callout" value={be.callout ?? b.callout ?? ""} onChange={(e) => setBeat(b.id, { callout: e.target.value })} />
                    </div>
                    <div className="row wrap" style={{ gap: 14 }}>
                      <input className="input" style={{ maxWidth: 170 }} placeholder="Chapter" value={be.chapter ?? b.chapter ?? ""} onChange={(e) => setBeat(b.id, { chapter: e.target.value })} />
                      <label className="check"><input type="checkbox" checked={(be.zoom ?? "auto") === "auto"} onChange={(e) => setBeat(b.id, { zoom: e.target.checked ? "auto" : "off" })} />Zoom</label>
                      <label className="check"><input type="checkbox" checked={be.highlight ?? b.payoff} onChange={(e) => setBeat(b.id, { highlight: e.target.checked })} />Highlight</label>
                      <label className="check"><input type="checkbox" checked={!!be.hidden} onChange={(e) => setBeat(b.id, { hidden: e.target.checked })} />Cut</label>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
          {tab === "look" && <LookPanel style={style} kind={f.kind} onChange={(patch) => setEdits({ ...edits, style: { ...(edits.style ?? {}), ...patch } })} />}
          {tab === "comments" && <CommentsPanel filmId={filmId} t={t} line={activeSeg?.say} seek={seek} />}
          {tab === "booth" && take && <BoothPanel film={f} onDone={() => void film.reload()} />}
          {tab === "share" && <SharePanel film={f} onChange={() => void film.reload()} />}
          {tab === "versions" && <VersionsPanel filmId={filmId} current={shown?.id} onPick={(v) => setViewing(v)} onPublished={() => void film.reload()} />}
          {tab === "stats" && <StatsPanel filmId={filmId} />}
        </div>
      </div>
      {rerecord && <RecordDialog film={f.id} featureIds={f.features.map((x) => x.id)} docsSectionIds={f.docs_sections.map((s) => s.id)} title={f.title} onClose={() => setRerecord(false)} />}
      <div style={{ marginTop: 40 }}>
        <button className="btn small danger" onClick={async () => { if (confirm("Move this film to Trash? Its share link and embeds stop playing.")) { await api(`films/${filmId}`, { method: "DELETE" }); nav("/films"); } }}>
          Move to Trash
        </button>
      </div>
    </div>
  );
}

export function FrameSelect({ value, kind, onChange }: { value: FilmStyle["frame"] | undefined; kind?: string; onChange: (v: FilmStyle["frame"]) => void }) {
  const recorded = kind === "electron" ? " (app window)" : kind === "terminal" ? " (terminal)" : kind === "web" ? " (browser)" : "";
  return (
    <label className="field">Window frame
      <select className="select" value={value ?? "auto"} onChange={(e) => onChange(e.target.value as FilmStyle["frame"])}>
        <option value="auto">As recorded{recorded}</option>
        {kind !== "electron" && kind !== "terminal" && <option value="browser">Browser with address bar</option>}
        <option value="window">Plain window</option>
        <option value="none">No frame</option>
      </select>
    </label>
  );
}

function LookPanel({ style, kind, onChange }: { style: Partial<FilmStyle>; kind: string; onChange: (p: Partial<FilmStyle>) => void }) {
  return (
    <div className="stack">
      <label className="field">Narrator
        <select className="select" value={style.voice} onChange={(e) => onChange({ voice: e.target.value })}>
          {VOICES.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
        </select>
      </label>
      <div className="grid2">
        <label className="field">Music
          <select className="select" value={style.music} onChange={(e) => onChange({ music: e.target.value })}>
            {MUSIC.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          </select>
        </label>
        <label className="field">Music volume
          <input type="range" min={0} max={0.4} step={0.02} value={style.music_volume ?? 0.16} onChange={(e) => onChange({ music_volume: Number(e.target.value) })} />
        </label>
      </div>
      <div className="grid2">
        <label className="field">Background
          <select className="select" value={style.background} onChange={(e) => onChange({ background: e.target.value })}>
            <option value="brand">Brand gradient</option><option value="light">Light</option><option value="dark">Dark</option>
          </select>
        </label>
        <label className="field">Quality
          <select className="select" value={style.quality} onChange={(e) => onChange({ quality: e.target.value })}>
            <option value="1080p">1080p</option><option value="720p">720p</option>
          </select>
        </label>
      </div>
      <FrameSelect value={style.frame} kind={kind} onChange={(frame) => onChange({ frame })} />
      <label className="field">Zoom strength
        <input type="range" min={0} max={1.5} step={0.1} value={style.zoom_strength ?? 1} onChange={(e) => onChange({ zoom_strength: Number(e.target.value) })} />
      </label>
      {([
        ["burn_captions", "Burned-in captions"], ["cursor", "Smooth cursor"], ["click_sounds", "Click sounds"], ["key_sounds", "Key sounds"],
        ["title_card", "Title card"], ["end_card", "End card"],
      ] as [keyof FilmStyle, string][]).map(([k, label]) => (
        <label key={k} className="check"><input type="checkbox" checked={!!style[k]} onChange={(e) => onChange({ [k]: e.target.checked } as Partial<FilmStyle>)} />{label}</label>
      ))}
      <label className="check"><input type="checkbox" checked={(style.zoom ?? "auto") !== "off"} onChange={(e) => onChange({ zoom: e.target.checked ? "auto" : "off" })} />Auto zoom</label>
      <p className="muted" style={{ fontSize: 13 }}>Changes apply to this film. Set defaults for every new film on Brand & look.</p>
    </div>
  );
}

function CommentsPanel({ filmId, t, line, seek }: { filmId: string; t: number; line?: string; seek: (s: number) => void }) {
  const data = useLoad<{ comments: Comment[]; agentWatching: boolean; agent: string | null }>(`films/${filmId}/comments`);
  useInterval(() => void data.reload(), 5000);
  const [body, setBody] = useState("");
  const [toAgent, setToAgent] = useState(true);
  const post = async () => {
    if (!body.trim()) return;
    await api(`films/${filmId}/comments`, { body: { body, t, send_to_agent: toAgent } });
    setBody("");
    void data.reload();
  };
  return (
    <div className="stack">
      {data.data?.agentWatching && <div className="notice ok"><b>{data.data.agent}</b> is watching comments and will re-record.</div>}
      <div className="card flat stack" style={{ padding: 14 }}>
        <div className="muted" style={{ fontSize: 13 }}>At {fmtTime(t)}{line ? ` · “${line}”` : ""}</div>
        <textarea className="textarea" placeholder="What should change here?" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Comment" />
        <div className="row">
          <label className="check"><input type="checkbox" checked={toAgent} onChange={(e) => setToAgent(e.target.checked)} />Send to the coding agent</label>
          <span className="spacer" />
          <button className="btn primary small" onClick={post}>Comment</button>
        </div>
      </div>
      {data.data?.comments.length === 0 && <p className="muted">No comments yet. Pin one to a moment and send it to your agent; it re-records and replies.</p>}
      {data.data?.comments.map((c) => (
        <div key={c.id} className={`comment ${c.by_agent ? "agent" : ""}`}>
          <div className="who">
            <button className="btn small ghost" onClick={() => seek(c.t)}>{fmtTime(c.t)}</button> {c.author}
            {c.sent_to_agent && " · sent to agent"} {c.resolved && <span className="pill ready">resolved</span>}
          </div>
          <div>{c.body}</div>
          {c.replies.map((r) => (
            <div key={r.id} className={`comment ${r.by_agent ? "agent" : ""}`} style={{ marginTop: 6 }}>
              <div className="who">{r.author}</div><div>{r.body}</div>
            </div>
          ))}
          {!c.resolved && (
            <button className="btn small ghost" onClick={async () => { await api(`films/${filmId}/comments/${c.id}`, { method: "PATCH", body: { resolved: true } }); void data.reload(); }}>Resolve</button>
          )}
        </div>
      ))}
    </div>
  );
}

function BoothPanel({ film, onDone }: { film: Film; onDone: () => void }) {
  const { toast } = useSession();
  const beats = film.latest_take?.beats ?? [];
  const [i, setI] = useState(0);
  const [camera, setCamera] = useState(false);
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const preview = useRef<HTMLVideoElement>(null);
  const chunks = useRef<Blob[]>([]);
  const beat = beats[i];
  const recorded = useMemo(() => new Set(film.booth.map((b) => b.beat_id)), [film.booth]);

  const start = async () => {
    setErr(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: camera ? { width: 480, height: 480 } : false });
      if (preview.current && camera) { preview.current.srcObject = stream; void preview.current.play(); }
      const mr = new MediaRecorder(stream);
      chunks.current = [];
      mr.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const blob = new Blob(chunks.current, { type: mr.mimeType || (camera ? "video/webm" : "audio/webm") });
        const form = new FormData();
        form.append("beat_id", beat.id);
        form.append("camera", camera ? "1" : "0");
        form.append("media", blob, `${beat.id}.webm`);
        try {
          await api(`films/${film.id}/booth`, { form });
          toast(`Saved your take of ${beat.id}`);
          onDone();
          if (i < beats.length - 1) setI(i + 1);
        } catch (e) {
          setErr((e as ApiError).message);
        }
      };
      mr.start();
      setRec(mr);
    } catch (e) {
      setErr(`Microphone${camera ? "/camera" : ""} not available: ${(e as Error).message}`);
    }
  };
  const stop = () => { rec?.stop(); setRec(null); };
  if (!beat) return null;
  return (
    <div className="stack">
      <p className="muted" style={{ fontSize: 14 }}>Read each line yourself. Your take replaces the AI voice for that line (and your camera appears in the corner). Render a new cut when you're done.</p>
      <div className="row wrap" style={{ gap: 6 }}>
        {beats.map((b, k) => (
          <button key={b.id} className={`btn small ${k === i ? "dark" : ""}`} onClick={() => setI(k)}>{b.id}{recorded.has(b.id) ? " ✓" : ""}</button>
        ))}
      </div>
      <div className="prompter" aria-live="polite">{beat.say}</div>
      {camera && <video ref={preview} muted playsInline style={{ width: 160, height: 160, objectFit: "cover", borderRadius: "50%" }} />}
      <div className="row">
        <label className="check"><input type="checkbox" checked={camera} disabled={!!rec} onChange={(e) => setCamera(e.target.checked)} />Camera</label>
        <span className="spacer" />
        {!rec ? <button className="btn primary" onClick={start}>Record this line</button> : <button className="btn dark" onClick={stop}><span className="rec-dot" /> Stop</button>}
      </div>
      {recorded.has(beat.id) && (
        <button className="btn small ghost" onClick={async () => { await api(`films/${film.id}/booth`, { method: "DELETE", body: { beat_id: beat.id } }); onDone(); }}>Use the AI voice for this line again</button>
      )}
      {err && <div className="notice err">{err}</div>}
    </div>
  );
}

function SharePanel({ film, onChange }: { film: Film; onChange: () => void }) {
  const { toast } = useSession();
  const setVis = async (visibility: string) => {
    await api(`films/${film.id}`, { method: "PATCH", body: { visibility } });
    onChange();
  };
  const md = `[![${film.title}](${film.share_url}/poster.jpg)](${film.share_url})`;
  return (
    <div className="stack">
      <label className="field">Who can watch
        <select className="select" value={film.visibility} onChange={(e) => setVis(e.target.value)}>
          <option value="private">Only my workspace</option>
          <option value="unlisted">Anyone with the link</option>
          <option value="public">Public</option>
        </select>
      </label>
      {[["Share link", film.share_url], ["Embed (HTML)", film.embed_html], ["Markdown (README, PRs)", md], ["oEmbed", `${new URL(film.share_url).origin}/oembed?url=${encodeURIComponent(film.share_url)}`]].map(([label, value]) => (
        <div key={label} className="stack" style={{ gap: 6 }}>
          <div className="row"><b style={{ fontSize: 13 }}>{label}</b><span className="spacer" /><button className="btn small" onClick={async () => { await copy(value); toast("Copied"); }}>Copy</button></div>
          <pre className="code" style={{ fontSize: 12 }}>{value}</pre>
        </div>
      ))}
      <a className="btn" href={new URL(film.share_url).pathname} target="_blank" rel="noreferrer">Open the share page</a>
      <p className="muted" style={{ fontSize: 13 }}>The link and embeds play the newest published take, so re-records update every docs page and post automatically.</p>
    </div>
  );
}

function VersionsPanel({ filmId, current, onPick, onPublished }: { filmId: string; current?: number; onPick: (v: Version) => void; onPublished: () => void }) {
  const versions = useLoad<Version[]>(`films/${filmId}/versions`);
  return (
    <div className="stack">
      {versions.data?.map((v) => (
        <div key={v.id} className={`line ${v.id === current ? "active" : ""}`}>
          <div className="row">
            <b>v{v.number}</b><span className="muted">take {v.take_number}</span><StatusPill status={v.status} />
            <span className="spacer" />
            {v.status === "ready" && <button className="btn small" onClick={() => onPick(v)}>Watch</button>}
            {v.status === "ready" && <button className="btn small" onClick={async () => { await api(`films/${filmId}/versions/${v.id}/publish`, { method: "POST" }); onPublished(); void versions.reload(); }}>Publish</button>}
          </div>
          <div className="muted" style={{ fontSize: 12 }}>{new Date(v.created_at).toLocaleString()} · {v.duration ? fmtTime(v.duration) : "–"}{v.awaiting_publish ? " · waiting to publish" : ""}</div>
        </div>
      ))}
    </div>
  );
}

function StatsPanel({ filmId }: { filmId: string }) {
  const s = useLoad<{ views: number; plays: number; completes: number; completionRate: number | null; embeds: number; topReferrers: [string, number][] }>(`films/${filmId}/stats`);
  if (!s.data) return null;
  return (
    <div className="stack">
      <div className="grid2">
        {[["Views", s.data.views], ["Plays", s.data.plays], ["Watched to the end", s.data.completes], ["Embed views", s.data.embeds]].map(([k, v]) => (
          <div key={k} className="card" style={{ padding: 14 }}><div className="muted" style={{ fontSize: 12 }}>{k}</div><div className="serif" style={{ fontSize: 30 }}>{v}</div></div>
        ))}
      </div>
      <div className="muted">Completion rate: {s.data.completionRate === null ? "–" : `${Math.round(s.data.completionRate * 100)}%`}</div>
      {s.data.topReferrers.length > 0 && (
        <table className="t"><tbody>{s.data.topReferrers.map(([h, n]) => <tr key={h}><td>{h}</td><td>{n}</td></tr>)}</tbody></table>
      )}
    </div>
  );
}
