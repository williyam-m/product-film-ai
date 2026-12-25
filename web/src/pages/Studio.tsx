import "./studio.css";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChartNoAxesColumn, ChevronLeft, Compass, Clapperboard, FileText, History, Languages, MessageSquare, Mic, Palette, Redo2, RotateCw, Share2, Undo2 } from "lucide-react";
import { ClipPreview, DirectionPanel } from "../components/Direction";
import { SharePanel, StatsPanel, VersionsPanel } from "../components/StudioInsights";
import { useDraft } from "../useDraft";
import { api, ApiError, downloadGuide, fmtTime, MUSIC, VOICES, type BeatEdit, type Comment, type Edits, type Film, type FilmStyle, type Segment, type Version } from "../api";
import LanguagesPanel from "../components/LanguagesPanel";
import PublishDialog from "../components/PublishDialog";
import FrameSelect from "../components/FrameSelect";
import ShotEditor from "../components/ShotEditor";
import RecordDialog from "../components/RecordDialog";
import StatusPill from "../components/StatusPill";
import { useInterval, useLoad, useSession } from "../hooks";

type Tab = "direct" | "languages" | "script" | "look" | "comments" | "booth" | "share" | "versions" | "stats";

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
  const { me } = useSession();
  const film = useLoad<Film>(`films/${filmId}`);
  const latest = film.data?.latest_version;
  useInterval(() => void film.reload(), latest?.status === "rendering" || latest?.status === "queued" ? 2000 : null);
  if (film.error && !film.data) return <div className="notice err">{film.error} <button onClick={film.reload}>Retry</button></div>;
  if (!film.data || film.data.id !== filmId && film.data.slug !== filmId) return <p>Loading Studio…</p>;
  const key = `pfa.draft.${me?.id}.${me?.workspace.id}.${film.data.id}.${latest?.id}`;
  return <>
    {film.error && <div className="notice err">{film.error} <button onClick={film.reload}>Retry</button></div>}
    <Editor key={key} storageKey={key} f={film.data} refresh={film.reload} />
  </>;
}

const tabs = [
  ["script", FileText], ["direct", Compass], ["look", Palette], ["booth", Mic], ["languages", Languages], ["comments", MessageSquare],
  ["versions", History], ["share", Share2], ["stats", ChartNoAxesColumn],
] as const;

function Editor({ f, storageKey, refresh }: { f: Film; storageKey: string; refresh: () => Promise<void> }) {
  const filmId = f.id;
  const { me, toast } = useSession();
  const brand = me?.brands.find(b => b.id === f.brand);
  const nav = useNavigate();
  const [params] = useSearchParams();
  const canEdit = me?.role !== "viewer";
  const [tab, setTab] = useState<Tab>(tabs.find(([id]) => (canEdit || id !== "direct" && id !== "booth") && id === params.get("tab"))?.[0] ?? "script");
  const draft = useDraft(storageKey);
  const { edits, setEdits, dirty } = draft;
  const [t, setT] = useState(0);
  const [viewing, setViewing] = useState<Version | null>(null);
  const [review, setReview] = useState<Version | null>(null);
  const [rerecord, setRerecord] = useState(false);
  const [pending, setPending] = useState(false);
  const [boothChanged, setBoothChanged] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [captionPreview, setCaptionPreview] = useState<HTMLDivElement | null>(null);
  const pendingSeek = useRef<number | null>(null);
  const [dubSrc, setDubSrc] = useState<string | null>(null);
  const resume = useRef<{ time: number; play: boolean } | null>(null);
  const switchAudio = useCallback((src: string | null, play?: boolean) => {
    const player = video.current;
    if (player) {
      resume.current = { time: player.ended ? 0 : player.currentTime, play: play ?? !player.paused };
      player.pause();
    }
    setDubSrc(src);
  }, []);
  const latest = f.latest_version;
  const live = f.published_version;
  const shown = viewing ?? (latest?.status === "ready" ? latest : live ?? latest);
  const rendering = latest?.status === "queued" || latest?.status === "rendering";
  const busy = pending || rendering;
  const older = !!viewing && viewing.id !== latest?.id;
  const locked = older || !canEdit || busy;
  const segments: Segment[] = shown?.timeline?.segments ?? [];
  const duration = shown?.duration || 1;
  const activeSeg = segments.find(s => t >= s.out_start && t < s.out_end);
  const take = f.latest_take;
  const baseEdits = latest?.edits ?? {};
  const cta = edits.cta !== undefined ? edits.cta : baseEdits.cta;
  const style: Partial<FilmStyle> = { ...(brand?.style ?? latest?.style ?? {}), ...(baseEdits.style ?? {}), ...(edits.style ?? {}) };
  const setStyle = (patch: Partial<FilmStyle>) => setEdits({ ...edits, style: { ...edits.style, ...patch } });
  const requested = edits.payoff === undefined ? baseEdits.payoff : edits.payoff;
  const visible = take?.beats.filter(b => !(edits.beats?.[b.id]?.hidden ?? baseEdits.beats?.[b.id]?.hidden)) ?? [];
  const payoff = visible.find(b => b.id === requested)?.id ?? visible.find(b => b.payoff)?.id;
  const silent = Object.entries(shown?.timeline?.voices ?? {}).filter(([, engine]) => engine === "silent").map(([id]) => id);
  const title = edits.title ?? baseEdits.title ?? take?.title ?? f.title;

  const seek = (s: number, play = true) => {
    if (!video.current) return;
    video.current.currentTime = Math.min(duration, Math.max(0, s));
    if (play) void video.current.play().catch(() => {});
  };
  const watch = (v: Version | null, start?: number) => {
    if (start !== undefined && shown?.id === v?.id) return seek(start);
    pendingSeek.current = start ?? null;
    setT(0);
    setViewing(v);
    video.current?.pause();
  };
  const setBeat = (id: string, patch: BeatEdit) =>
    setEdits(e => ({ ...e, beats: { ...(e.beats ?? {}), [id]: { ...(e.beats?.[id] ?? {}), ...patch } } }));

  const perform = async (action: () => Promise<void>) => {
    setPending(true);
    setError(null);
    try {
      await action();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally { setPending(false); }
  };
  const render = () => perform(async () => {
    await api(`films/${filmId}/versions`, { body: { edits, draft: true, baseVersion: latest?.id } });
    draft.clear();
    setBoothChanged(false);
    toast("Rendering a draft for review");
  });
  const publish = (v: Version) => {
    video.current?.pause();
    setReview(v);
  };
  const downloads = [
    [dubSrc ? "Original MP4" : "MP4", shown?.video_url], ["Social clip", shown?.social_url], ["GIF", shown?.gif_url],
    ["Poster", shown?.poster_url], ["Captions", shown?.captions_url], ["Chapters", shown?.chapters_url],
    ["Guide ZIP", shown?.status === "ready" ? `/api/v1/versions/${shown.id}/guide.zip` : null],
  ] as const;
  return (
    <div className="editor">
      <div className="edit-head">
        <div>
          <Link className="back" to="/films"><ChevronLeft size={15} /> Films</Link>
          <h1>{older ? viewing.title || f.title : title}</h1>
          <div className="row wrap subhead">
            <StatusPill status={f.status} />
            <span>{f.kind} · {f.visibility}</span>
            <span>{live ? `Live v${live.number}` : "Unpublished"}</span>
          </div>
        </div>
        {canEdit && <div className="row wrap">
          <button className="btn" onClick={() => setRerecord(true)} disabled={busy}><RotateCw size={15} /> Re-record</button>
          {shown?.status === "ready" && shown.id !== live?.id && !dirty && !boothChanged && (
            <button className="btn dark" disabled={busy} onClick={() => publish(shown)}>Publish v{shown.number}</button>
          )}
          <button className="btn primary" disabled={locked || (!dirty && !boothChanged && latest?.status !== "failed" && !f.booth.length)} onClick={render}>
            <Clapperboard size={16} /> {busy ? "Working…" : latest?.status === "failed" ? "Retry as draft" : "Render draft"}
          </button>
        </div>}
      </div>

      {f.stale && (
        <div className="notice" style={{ marginBottom: 16 }}>
          <b>This film may be out of date.</b>{" "}
          {f.stale_reasons.slice(-3).map((r, i) => (
            <span key={i} className="muted">{r.type === "code" ? `${r.path} changed in ${r.commit?.slice(0, 7)} “${r.message}”` : `Docs section “${r.heading}” changed`}{i < 2 ? " · " : ""}</span>
          ))}{" "}
          Ask your agent to run <code>film_changes</code> and re-record, or mark it accurate.
          {canEdit && <button className="btn small" onClick={() => perform(async () => {
            await api(`films/${filmId}/still-accurate`, { body: { reason: "Checked in the studio" } });
          })}>Still accurate</button>}
        </div>
      )}
      {error && <div className="notice err" style={{ marginBottom: 12 }}>{error}</div>}

      {latest?.status === "failed" && <div className="notice err">Render failed. {latest.error.slice(-300)}</div>}
      {rendering && <div className="notice" role="status">
        {latest.stage || "Queued"} · {Math.round(latest.progress * 100)}%
        <div className="progress"><div style={{ width: latest.progress * 100 + "%" }} /></div>
      </div>}
      <div className="studio">
        <div className="preview">
          <div className="monitor">
            <div className="player-box">
              {shown?.video_url ? (
                <video
                  ref={video}
                  key={shown.id}
                  src={dubSrc ?? rel(shown.video_url)}
                  poster={rel(shown.poster_url)}
                  controls
                  playsInline
                  onLoadedMetadata={() => {
                    if (pendingSeek.current !== null) seek(pendingSeek.current);
                    else if (resume.current) seek(resume.current.time, resume.current.play);
                    resume.current = null;
                    pendingSeek.current = null;
                  }}
                  onTimeUpdate={(e) => setT(e.currentTarget.currentTime)}
                >
                  {!dubSrc && shown.captions_url && <track kind="captions" src={rel(shown.captions_url)} srcLang="en" label="English" />}
                </video>
              ) : null}
              {!shown?.video_url && (
                <div className="overlay">
                  {latest?.status === "failed" ? (
                    <div><b>The render failed.</b><div style={{ fontSize: 13, opacity: .8, maxWidth: 520 }}>{latest.error.slice(-300)}</div></div>
                  ) : (
                    <div className="render-summary">
                      <div className="render-stage">{latest?.stage || "Queued"}</div>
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
              aria-valuenow={Math.min(t, duration)}
              aria-valuetext={fmtTime(t)}
              tabIndex={0}
              onKeyDown={e => {
                const positions: Record<string, number> = { ArrowLeft: t - 1, ArrowRight: t + 1, Home: 0, End: duration };
                if (Object.hasOwn(positions, e.key)) { e.preventDefault(); seek(positions[e.key], false); }
              }}
              onClick={(e) => {
                const r = e.currentTarget.getBoundingClientRect();
                seek(((e.clientX - r.left) / r.width) * duration);
              }}
            >
              {segments.map((s, i) => (
                <div
                  key={i}
                  className={`seg ${s.kind !== "beat" ? "bookend" : ""} ${activeSeg === s ? "active" : ""} ${s.payoff ? "payoff" : ""}`}
                  style={{ left: `${(s.out_start / duration) * 100}%`, width: `calc(${((s.out_end - s.out_start) / duration) * 100}% - 2px)` }}
                  title={s.say || s.kind}
                >
                  {s.kind === "beat" ? s.say : s.kind === "title" ? "Title" : "End"}
                </div>
              ))}
              <div className="head" style={{ left: `${(t / duration) * 100}%` }} />
            </div>
            <div ref={setCaptionPreview} />
            <div className="row wrap preview-meta">
              <span>Take {shown?.take_number} · v{shown?.number}</span>
              {shown?.status === "ready" && shown.id !== live?.id && <span className="pill">Off air</span>}
              <span className="spacer" />
              <span className="muted mono">{fmtTime(t)} / {fmtTime(duration)}</span>
              {older && <button className="btn small" onClick={() => watch(null)}>Back to latest</button>}
            </div>
          </div>
          {!dubSrc && silent.length > 0 && shown?.style.voice !== "none" &&
            <div className="notice" role="status">No narrator audio for {silent.join(", ")}. Check the voice engine or record in Booth.</div>}
          <div className="row wrap downloads" role="group" aria-label="Film downloads">
            {shown?.social_url && <ClipPreview cut={shown} src={rel(shown.social_url)!} pause={() => video.current?.pause()} />}
            {downloads.map(([label, url]) => url && <a key={label} className="btn small" href={rel(url)} download
              onClick={label === "Guide ZIP" ? e => void downloadGuide(e, toast) : undefined}>{label}</a>)}
          </div>
          {canEdit && tab !== "languages" && <div className="edit-strip row wrap">
            <button className="btn small" disabled={locked || !draft.canUndo} onClick={draft.undo}><Undo2 size={14} /> Undo</button>
            <button className="btn small" disabled={locked || !draft.canRedo} onClick={draft.redo}><Redo2 size={14} /> Redo</button>
            <span className="spacer" />
            {dirty && <button className="btn small ghost" disabled={locked} onClick={() => {
              if (confirm("Discard the edits in this tab?")) draft.clear();
            }}>Discard edits</button>}
            <div className="muted" role="status">
              {older ? "Watching a previous version. Return to the latest cut to edit." :
                dirty ? (draft.saved ? "Edits saved in this tab. Render a draft to review with your team." : "Storage unavailable. Render before leaving.") :
                boothChanged ? "Voice takes updated. Render to hear them in the film." :
                latest?.awaiting_publish ? "This draft stays in Studio until you publish it." : "Rendering a draft keeps the live version unchanged."}
            </div>
          </div>}
        </div>

        <div className="tabs studio-tabs" role="group" aria-label="Studio tools">
          {tabs.filter(([key]) => canEdit || (key !== "booth" && key !== "direct")).map(([key, Icon]) => (
            <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>
              <Icon size={16} />{key[0].toUpperCase() + key.slice(1)}
            </button>
          ))}
        </div>
        <div className="inspector">
          {older && (tab === "script" || tab === "direct" || tab === "look" || tab === "booth") && <div className="notice">
            Editing is paused. The settings below belong to the latest take.
          </div>}
          {tab === "direct" && take && canEdit && <DirectionPanel film={f} edits={edits} setEdits={setEdits}
            style={style} title={title} onChange={setStyle} locked={locked} onEdit={id => {
              setTab("script");
              requestAnimationFrame(() => document.querySelector<HTMLTextAreaElement>(`textarea[aria-label="Line ${id}"]`)?.focus());
            }} />}
          {tab === "script" && take && (
            <fieldset className="stack" disabled={locked}>
              <h3>Script · Take {take.number}</h3>
              <label className="field">Title<input className="input" maxLength={120} value={title} onChange={(e) => setEdits({ ...edits, title: e.target.value })} /></label>
              <div className="grid2">
                <label className="field">Kicker<input className="input" maxLength={60} value={edits.kicker ?? baseEdits.kicker ?? take.kicker ?? ""} onChange={(e) => setEdits({ ...edits, kicker: e.target.value })} /></label>
                <label className="field">Subtitle<input className="input" maxLength={160} value={edits.subtitle ?? baseEdits.subtitle ?? take.subtitle ?? ""} onChange={(e) => setEdits({ ...edits, subtitle: e.target.value })} /></label>
              </div>
              <div className="line">
                <label className="check"><input type="checkbox" checked={!!cta} onChange={e => setEdits({ ...edits, cta: e.target.checked ?
                  { label: take.cta?.label || "Try it now", url: take.cta?.url || brand?.website || "" } : null })} />Action button</label>
                {cta ? <>
                  <label className="field">Button label<input maxLength={60} className="input" value={cta.label}
                    onChange={e => setEdits({ ...edits, cta: { ...cta, label: e.target.value } })} /></label>
                  <label className="field">Destination URL<input type="url" maxLength={500} placeholder="https://" className="input" value={cta.url}
                    onChange={e => setEdits({ ...edits, cta: { ...cta, url: e.target.value } })} /></label>
                  <span className="muted">Appears on the share page, at the end of embeds and on enabled end cards.</span>
                </> : take.cta && edits.cta === undefined && baseEdits.cta === undefined &&
                  <span className="muted">The recorded end card says “{take.cta.label}”. Enable to make it clickable on the player.</span>}
              </div>
              {take.beats.map((b) => {
                const be = { ...(baseEdits.beats?.[b.id] ?? {}), ...(edits.beats?.[b.id] ?? {}) };
                const seg = shown?.id === latest?.id && segments.find(s => s.beat_id === b.id);
                return (
                  <div key={b.id} className={`line ${activeSeg?.beat_id === b.id ? "active" : ""} ${be.hidden ? "hidden" : ""}`}>
                    <div className="meta">
                      <span className="mono">{b.id}</span>
                      {seg && <button className="btn small ghost" onClick={() => seek(seg.out_start)}>{fmtTime(seg.out_start)}</button>}
                      {payoff === b.id && <span className="pill rendering">payoff</span>}
                      <span>{b.steps.map((s) => s.intent || s.action).join(" → ") || "hold"}</span>
                    </div>
                    {take.footage_url && canEdit && <ShotEditor beat={b} edit={be} src={rel(take.footage_url) || take.footage_url}
                      apply={patch => setBeat(b.id, patch)} pause={() => video.current?.pause()} />}
                    <textarea className="textarea" maxLength={400} aria-label={`Line ${b.id}`} value={be.say ?? b.say} onChange={(e) => setBeat(b.id, { say: e.target.value })} />
                    <div className="grid2">
                      <input className="input" aria-label={`Caption ${b.id}`} maxLength={400} placeholder="Caption (if different)" value={be.caption ?? b.caption ?? ""} onChange={(e) => setBeat(b.id, { caption: e.target.value })} />
                      <input className="input" aria-label={`Callout ${b.id}`} maxLength={120} placeholder="Callout" value={be.callout ?? b.callout ?? ""} onChange={(e) => setBeat(b.id, { callout: e.target.value })} />
                    </div>
                    <div className="row wrap" style={{ gap: 14 }}>
                      <input className="input" style={{ maxWidth: 170 }} aria-label={`Chapter ${b.id}`} maxLength={120} placeholder="Chapter" value={be.chapter ?? b.chapter ?? ""} onChange={(e) => setBeat(b.id, { chapter: e.target.value })} />
                      <label className="check"><input type="checkbox" checked={(be.zoom ?? style.zoom ?? "auto") === "auto"} onChange={(e) => setBeat(b.id, { zoom: e.target.checked ? "auto" : "off" })} />Zoom</label>
                      <label className="check"><input type="checkbox" checked={be.highlight ?? (payoff === b.id)} onChange={(e) => setBeat(b.id, { highlight: e.target.checked })} />Highlight</label>
                      <label className="check"><input type="checkbox" checked={!!be.hidden} onChange={(e) => setBeat(b.id, { hidden: e.target.checked })} />Cut</label>
                    </div>
                  </div>
                );
              })}
            </fieldset>
          )}
          {tab === "look" && <fieldset disabled={locked}><LookPanel style={style} kind={take?.kind ?? f.kind} onChange={setStyle} /></fieldset>}
          {tab === "languages" && (shown?.status === "ready" ?
            <LanguagesPanel key={shown.id} switchAudio={switchAudio} film={f} cut={shown} seek={seek} active={activeSeg?.beat_id} preview={captionPreview} /> :
            <p>Finish rendering a cut to translate it.</p>)}
          {tab === "comments" && <CommentsPanel version={shown} filmId={filmId} t={t} line={activeSeg?.say} watch={watch} />}
          {tab === "booth" && take && !locked && <BoothPanel film={f} edits={edits} onDone={() => { setBoothChanged(true); void refresh(); }} />}
          {tab === "share" && <SharePanel film={f} time={live && live.id === shown?.id ? t : undefined} onChange={() => void refresh()} />}
          {tab === "versions" && <VersionsPanel film={f} current={shown?.id} onPick={watch} onPublish={publish} disabled={busy || dirty || boothChanged} />}
          {tab === "stats" && <StatsPanel filmId={filmId} onSeek={(id, start) => {
            if (live && live.id === id) watch(live, start);
            else { toast("The live version changed. Refreshing…"); void refresh(); }
          }} />}
        </div>
      </div>
      {review && canEdit && <PublishDialog filmId={filmId} cut={review} close={() => setReview(null)}
        inspect={target => { watch(review); setTab(target); setReview(null); }}
        published={() => {
          toast(`Published v${review.number}`);
          setReview(null);
          void refresh();
        }} />}
      {rerecord && <RecordDialog film={f.id} brandId={f.brand} featureIds={f.features.map((x) => x.id)} docsSectionIds={f.docs_sections.map((s) => s.id)} title={f.title} onClose={() => setRerecord(false)} />}
      {canEdit && <div style={{ marginTop: 40 }}>
        <button className="btn small danger" onClick={async () => { if (confirm("Move this film to Trash? Its share link and embeds stop playing.")) { await api(`films/${filmId}`, { method: "DELETE" }); nav("/films"); } }}>
          Move to Trash
        </button>
      </div>}
    </div>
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

function CommentsPanel({ filmId, version, t, line, watch }: {
  filmId: string; version: Version | null; t: number; line?: string; watch: (v: Version, t: number) => void;
}) {
  const data = useLoad<{ comments: Comment[]; agentWatching: boolean; agent: string | null }>(`films/${filmId}/comments`);
  useInterval(() => void data.reload(), 5000);
  const [body, setBody] = useState("");
  const [toAgent, setToAgent] = useState(true);
  const [posting, setPosting] = useState(false);
  const { toast } = useSession();
  const jump = async (c: Comment) => {
    if (!c.version) return;
    try {
      const cut = version?.id === c.version ? version : await api<Version>(`versions/${c.version}`);
      if (cut.status !== "ready") return toast("This version is unavailable.");
      watch(cut, c.t);
    } catch (e) { toast((e as Error).message); }
  };
  const resolve = async (id: string) => {
    try {
      await api(`films/${filmId}/comments/${id}`, { method: "PATCH", body: { resolved: true } });
      void data.reload();
    } catch (e) { toast((e as Error).message); }
  };
  const post = async () => {
    if (!body.trim()) return;
    setPosting(true);
    try {
      await api(`films/${filmId}/comments`, { body: { body, version: version?.id, t, send_to_agent: toAgent } });
      setBody("");
      void data.reload();
    } catch (e) { toast((e as Error).message); }
    finally { setPosting(false); }
  };
  return (
    <div className="stack">
      {data.error && <div className="notice err">{data.error}</div>}
      {data.data?.agentWatching && <div className="notice ok"><b>{data.data.agent}</b> is watching comments and will re-record.</div>}
      <div className="card flat stack" style={{ padding: 14 }}>
        <div className="muted" style={{ fontSize: 13 }}>v{version?.number} · {fmtTime(t)}{line ? ` · “${line}”` : ""}</div>
        <textarea className="textarea" placeholder="What should change here?" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Comment" />
        <div className="row">
          <label className="check"><input type="checkbox" checked={toAgent} onChange={(e) => setToAgent(e.target.checked)} />Send to the coding agent</label>
          <span className="spacer" />
          <button className="btn primary small" disabled={posting || !body.trim() || version?.status !== "ready"} onClick={post}>Comment</button>
        </div>
      </div>
      {data.data?.comments.length === 0 && <p className="muted">No comments yet. Pin a note to a moment and send it to your agent for the next take.</p>}
      {data.data?.comments.map((c) => (
        <div key={c.id} className={`comment ${c.by_agent ? "agent" : ""}`}>
          <div className="who">
            <button className="btn small ghost" disabled={!c.version} onClick={() => void jump(c)}>
              {c.version && c.version !== version?.id && "Switch version · "}{fmtTime(c.t)}
            </button> {c.author}
            {c.sent_to_agent && " · sent to agent"} {c.resolved && <span className="pill ready">resolved</span>}
          </div>
          <div>{c.body}</div>
          {c.replies.map((r) => (
            <div key={r.id} className={`comment ${r.by_agent ? "agent" : ""}`} style={{ marginTop: 6 }}>
              <div className="who">{r.author}</div><div>{r.body}</div>
            </div>
          ))}
          {!c.resolved && (
            <button className="btn small ghost" onClick={() => void resolve(c.id)}>Resolve</button>
          )}
        </div>
      ))}
    </div>
  );
}

function BoothPanel({ film, edits, onDone }: { film: Film; edits: Edits; onDone: () => void }) {
  const { toast } = useSession();
  const beats = film.latest_take?.beats ?? [];
  const [i, setI] = useState(0);
  const [camera, setCamera] = useState(false);
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const preview = useRef<HTMLVideoElement>(null);
  const current = useRef<MediaStream | null>(null);
  const mounted = useRef(false);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      current.current?.getTracks().forEach(tr => tr.stop());
    };
  }, []);
  const beat = beats[i];
  const recorded = useMemo(() => new Set(film.booth.map((b) => b.beat_id)), [film.booth]);

  const start = async () => {
    setErr(null);
    setSaving(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: camera ? { width: 480, height: 480 } : false });
      if (!mounted.current) { stream.getTracks().forEach(tr => tr.stop()); return; }
      current.current = stream;
      if (preview.current && camera) { preview.current.srcObject = stream; void preview.current.play(); }
      const mr = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      mr.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
      mr.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        if (!mounted.current) return;
        setRec(null);
        const blob = new Blob(chunks, { type: mr.mimeType || (camera ? "video/webm" : "audio/webm") });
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
        } finally { setSaving(false); }
      };
      mr.start();
      setRec(mr);
    } catch (e) {
      current.current?.getTracks().forEach(tr => tr.stop());
      setSaving(false);
      setErr(`Microphone${camera ? "/camera" : ""} not available: ${(e as Error).message}`);
    }
  };
  const stop = () => { if (rec?.state === "recording") rec.stop(); };
  if (!beat) return null;
  return (
    <div className="stack">
      <p className="muted" style={{ fontSize: 14 }}>Read each line yourself. Your take replaces the AI voice for that line (and your camera appears in the corner). Render a new cut when you're done.</p>
      <div className="row wrap" style={{ gap: 6 }}>
        {beats.map((b, k) => (
          <button key={b.id} className={`btn small ${k === i ? "dark" : ""}`} disabled={saving} onClick={() => setI(k)}>{b.id}{recorded.has(b.id) ? " ✓" : ""}</button>
        ))}
      </div>
      <div className="prompter" aria-live="polite">{edits.beats?.[beat.id]?.say ?? film.latest_version?.edits.beats?.[beat.id]?.say ?? beat.say}</div>
      {camera && <video ref={preview} muted playsInline style={{ width: 160, height: 160, objectFit: "cover", borderRadius: "50%" }} />}
      <div className="row">
        <label className="check"><input type="checkbox" checked={camera} disabled={saving} onChange={(e) => setCamera(e.target.checked)} />Camera</label>
        <span className="spacer" />
        {!rec ? <button className="btn primary" disabled={saving} onClick={start}>Record this line</button> : <button className="btn dark" onClick={stop}><span className="rec-dot" /> Stop</button>}
      </div>
      {recorded.has(beat.id) && (
        <>
          <audio aria-label="Your voice take" controls src={rel(film.booth.find(b => b.beat_id === beat.id)!.url)} />
          <button className="btn small ghost" disabled={saving} onClick={async () => {
            try {
              await api(`films/${film.id}/booth`, { method: "DELETE", body: { beat_id: beat.id } });
              onDone();
            } catch (e) { setErr((e as Error).message); }
          }}>Use the AI voice for this line again</button>
        </>
      )}
      {err && <div className="notice err">{err}</div>}
    </div>
  );
}
