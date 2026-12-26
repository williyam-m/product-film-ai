import { Notice } from "../ui/Surfaces";
import { Video } from "../ui/Media";
import { Button, Checkbox, Input, Select } from "../ui/controls";
import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, Check, CirclePlay, Clapperboard, Clock3, Film as FilmIcon, Flag, Smartphone, X } from "lucide-react";
import { api, type Edits, type Film, type FilmStyle, type ProductIdentity, type SocialCut, type Version } from "../api";
import { useLoad } from "../hooks";
import "./direction.css";

interface Options {
  profiles: Record<string, { label: string; story: string; style: Partial<FilmStyle> }>;
  hooks: Record<string, string>;
  formats: Record<string, string>;
  targets: number[];
}
export interface Brief {
  profile?: string; hook?: string; audience?: string; outcome?: string; seconds?: number; format?: string;
}

export function CreativeBrief({ value, change }: { value: Brief; change: (v: Brief) => void }) {
  const options = useLoad<Options>("record/direction");
  const data = options.data;
  if (options.error) return <div role="alert">{options.error} <Button size="small" onClick={options.reload}>Retry</Button></div>;
  if (!data) return <div role="status">Loading styles…</div>;
  const update = (key: keyof Brief, text: string) =>
    change({ ...value, [key]: text ? (key === "seconds" ? Number(text) : text) : undefined });
  return <div className="stack brief-fields">
    <div className="grid2">
      <label className="field">Objective
        <Select value={value.profile ?? ""} onChange={e => update("profile", e.target.value)}>
          <option value="">Brand defaults</option>
          {Object.entries(data.profiles).map(([id, p]) => <option key={id} value={id}>{p.label}</option>)}
        </Select>
      </label>
      <label className="field">Target length
        <Select value={value.seconds ?? ""} onChange={e => update("seconds", e.target.value)}>
          <option value="">Let the agent choose</option>
          {data.targets.map(n => <option key={n} value={n}>{n} seconds</option>)}
        </Select>
      </label>
    </div>
    {value.profile && <span className="muted">{data.profiles[value.profile].story} This sets the initial cut’s style.</span>}
    <label className="field">Audience<Input value={value.audience ?? ""} maxLength={120}
      onChange={e => update("audience", e.target.value)} placeholder="Freelancers sending their first invoice" /></label>
    <label className="field">Viewers should be able to<Input value={value.outcome ?? ""} maxLength={120}
      onChange={e => update("outcome", e.target.value)} placeholder="Create an invoice and share its payment link" /></label>
    <div className="grid2">
      <label className="field">Opening hook
        <Select value={value.hook ?? ""} onChange={e => update("hook", e.target.value)}>
          <option value="">Let the agent choose</option>
          {Object.keys(data.hooks).map(id => <option key={id} value={id}>{id[0].toUpperCase() + id.slice(1).replaceAll("-", " ")}</option>)}
        </Select>
      </label>
      <label className="field">Social cut
        <Select value={value.format ?? ""} onChange={e => update("format", e.target.value)}>
          <option value="">Brand default</option>
          {Object.entries(data.formats).map(([id, label]) => <option key={id} value={id}>{id} · {label}</option>)}
        </Select>
      </label>
    </div>
    {value.hook && <span className="muted">{data.hooks[value.hook]}</span>}
  </div>;
}

type StyleProps = { style: Partial<FilmStyle>; onChange: (patch: Partial<FilmStyle>) => void };

export function LabelToggle({ style, onChange }: StyleProps) {
  return <label className="check"><Checkbox checked={!!style.show_labels}
    onChange={e => onChange({ show_labels: e.target.checked })} />Show callouts, chapter names and shortcut keys</label>;
}

export function DirectionControls({ style, onChange }: StyleProps) {
  return <>
    <div className="grid2">
      <label className="field">Opening
        <Select value={style.title_card === false ? "action" : style.opening ?? "title"}
          onChange={e => onChange({ title_card: e.target.value !== "action", opening: e.target.value === "result" ? "result" : "title" })}>
          <option value="title">Title card</option><option value="result">Result first</option><option value="action">Straight to action</option>
        </Select>
      </label>
      <label className="field">Pace
        <Select value={style.pace ?? "standard"} onChange={e => onChange({ pace: e.target.value as FilmStyle["pace"] })}>
          <option value="brisk">Brisk</option><option value="standard">Standard</option><option value="guided">Guided</option>
        </Select>
      </label>
    </div>
    <div className="grid2">
      <label className="field">Caption style
        <Select value={style.burn_captions ? style.caption_mode ?? "classic" : "off"}
          onChange={e => onChange(e.target.value === "off" ? { burn_captions: false }
            : { burn_captions: true, caption_mode: e.target.value === "phrase" ? "phrase" : "classic" })}>
          <option value="off">On demand</option>
          <option value="classic">Classic below video</option><option value="phrase">Short phrases below video</option>
        </Select>
      </label>
      <label className="check"><Checkbox checked={!!style.spotlight} onChange={e => onChange({ spotlight: e.target.checked })} />Dim around highlights</label>
    </div>
    <div className="row wrap">
      <label className="check"><Checkbox checked={!!style.progress} onChange={e => onChange({ progress: e.target.checked })} />Step progress</label>
      <LabelToggle style={style} onChange={onChange} />
    </div>
    <div>
      <div className="row between"><strong>Social cut</strong><small className="muted">Up to 30s</small></div>
      <div className="format-picker" role="group" aria-label="Social aspect ratio">
        {([["4:5", "Feed"], ["9:16", "Shorts"], ["1:1", "Square"]] as const).map(([id, name]) =>
          <Button variant="plain" key={id} type="button" aria-pressed={(style.social_format ?? "4:5") === id} onClick={() => onChange({ social_format: id })}>
            <i style={{ aspectRatio: id.replace(":", "/") }} />{name}<small>{id}</small>
          </Button>)}
      </div>
    </div>
  </>;
}

type PlanningFilm = Pick<Film, "id"> & {
  latest_version: Pick<Version, "id" | "edits"> | null;
  latest_take: { product_name?: string; beats: { id: string; say: string }[] } | null;
};

interface Storyboard {
  identity?: ProductIdentity; duration: number; payoff: string; social: SocialCut; notes: string[];
  beats: { id: string; say: string; seconds: number; notes: string[] }[];
}

function Plan({ film, edits, onEdit }: { film: PlanningFilm; edits: Edits; onEdit: (id: string) => void }) {
  const [plan, setPlan] = useState<Storyboard>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const baseVersion = film.latest_version?.id;
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setError("");
    setPlan(undefined);
    const timer = window.setTimeout(() => {
      api<Storyboard>(`films/${film.id}/plan`, { body: { edits, baseVersion }, signal })
        .then(data => { if (!signal.aborted) setPlan(data); })
        .catch(e => { if (!signal.aborted) setError(e.message); });
    }, 300);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [film.id, baseVersion, edits, retry]);
  if (error) return <Notice tone="error" role="alert">{error} <Button size="small" onClick={() => setRetry(n => n + 1)}>Retry</Button></Notice>;
  if (!plan) return <span role="status">Estimating timing…</span>;
  return <section className="storyboard">
    <h3>Storyboard</h3>
    {plan.identity && <div className="direction-identity" aria-live="polite">
      <i style={{ backgroundColor: plan.identity.primary }} />{plan.identity.name}
      <small>{plan.identity.monochrome ? "Monochrome" : plan.identity.primary}</small>
    </div>}
    <div className="plan-summary" role="status">
      <span><FilmIcon size={16} />{plan.duration}s film</span><span><Smartphone size={16} />{plan.social.seconds.toFixed(1)}s clip</span>
    </div>
    <p className="muted">Estimated from the script and footage. Voice recordings can change these times. Orange marks the social cut.</p>
    {plan.beats.map(b => <div key={b.id} className={plan.social.beats.includes(b.id) ? "in-clip" : ""}>
      <Button variant="plain" onClick={() => onEdit(b.id)} aria-label={`Edit line ${b.id}`}>
        <span><b>{b.id}</b> {b.id === plan.payoff && <Flag size={14} aria-label="Payoff" />}<Clock3 size={13} />{b.seconds}s <ArrowUpRight size={15} /></span>
        {b.say}
      </Button>
      {b.notes.map(note => <p key={note}>{note}</p>)}
    </div>)}
    {plan.notes.map(note => <p className="muted" key={note}>{note}</p>)}
  </section>;
}

export function DirectionPanel({ film, edits, setEdits, style, title, onChange, onEdit, locked }: StyleProps & {
  film: PlanningFilm; edits: Edits; setEdits: (edits: Edits) => void; title: string; onEdit: (id: string) => void; locked: boolean;
}) {
  const { data, error, reload } = useLoad<Options>("record/direction");
  const base = film.latest_version?.edits ?? {};
  const visible = (film.latest_take?.beats ?? []).filter(b => !(edits.beats?.[b.id]?.hidden ?? base.beats?.[b.id]?.hidden));
  const selected = edits.payoff === undefined ? base.payoff : edits.payoff;
  return <fieldset className="stack" disabled={locked}>
    <h3>Creative direction</h3>
    {error && <Notice tone="error">{error} <Button size="small" onClick={reload}>Retry</Button></Notice>}
    {data && <div className="style-picker" role="group" aria-label="Apply a style">
      {Object.entries(data.profiles).map(([id, p]) => {
        const active = Object.entries(p.style).every(([k, v]) => style[k as keyof FilmStyle] === v);
        return <Button variant="plain" key={id} type="button" aria-pressed={active} className={id} onClick={() => onChange(p.style)} data-hint={p.story} aria-description={p.story}>
          <span aria-hidden="true"><i/><i/><i/>{active && <Check size={14}/>}</span>{p.label}
        </Button>;
      })}
    </div>}
    <span className="muted">A style sets the opening, pace, captions, highlights, progress, music and background. Adjust any setting or undo in one step.</span>
    <div className="grid2">
      <label className="field">Product name
        <Input maxLength={80} placeholder={film.latest_take?.product_name || "Brand name"}
          value={edits.product_name ?? base.product_name ?? ""}
          onChange={e => setEdits({ ...edits, product_name: e.target.value })} />
      </label>
      <label className="field">Film palette
        <Select aria-label="Film palette" value={edits.palette ?? base.palette ?? "auto"}
          onChange={e => setEdits({ ...edits, palette: e.target.value as Edits["palette"] })}>
          <option value="auto">Automatic</option><option value="monochrome">Black and white</option>
          <option value="brand">Brand colors</option>
        </Select>
      </label>
    </div>
    <span className="muted">This name and palette apply to the film, player and guides. Choose custom colours in <a href="/brand">Brand &amp; look</a>. The recorded app keeps its original colours.</span>
    <label className="field">Opening and social headline
      <Input value={edits.headline ?? base.headline ?? ""} placeholder={title} maxLength={90}
        onChange={e => setEdits({ ...edits, headline: e.target.value })} />
    </label>
    <label className="field">Payoff shot
      <Select value={visible.some(b => b.id === selected) ? selected ?? "" : ""}
        onChange={e => setEdits({ ...edits, payoff: e.target.value || null })}>
        <option value="">Automatic · recorded or last</option>
        {visible.map(b => <option key={b.id} value={b.id}>{b.id} · {edits.beats?.[b.id]?.say || base.beats?.[b.id]?.say || b.say}</option>)}
      </Select>
    </label>
    <span className="muted">This shot supplies the poster, result-first opening and final step of the social cut.</span>
    <DirectionControls style={style} onChange={onChange} />
    {!locked && <Plan film={film} edits={edits} onEdit={onEdit} />}
  </fieldset>;
}

export function ClipPreview({ cut, src, pause }: { cut: Version; src: string; pause: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const clip = cut.timeline.social;
  const subtitles = `/api/v1/versions/${cut.id}/social`;
  const [open, setOpen] = useState(false);
  return <>
    <Button size="small" onClick={() => { pause(); setOpen(true); dialog.current?.showModal(); }}>
      <CirclePlay size={15} />Preview {clip?.format ?? "4:5"}
    </Button>
    <dialog ref={dialog} aria-labelledby="clip-title" className="social-preview" onClose={() => setOpen(false)}>
      <div className="row between">
        <h3 id="clip-title"><Clapperboard size={16}/> Social cut · v{cut.number}</h3>
        <Button size="small" variant="ghost" aria-label="Close preview" onClick={() => dialog.current?.close()}><X size={18} /></Button>
      </div>
      {open && <Video playsInline autoPlay src={src} aria-label="Rendered social cut">
        {clip && <track kind="captions" label="Original" src={subtitles + ".vtt"} />}
      </Video>}
      <div className="row between wrap">
        {clip && <span>{clip.width} × {clip.height} · {clip.seconds.toFixed(1)}s</span>}
        {clip && <div className="row">Captions
          <a href={subtitles + ".vtt?download=1"} download>VTT</a>
          <a href={subtitles + ".srt"} download>SRT</a>
        </div>}
        <a href={src} download className="btn primary small">Download clip</a>
      </div>
    </dialog>
  </>;
}
