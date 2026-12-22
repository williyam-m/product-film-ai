import { useEffect, useRef, useState, type PointerEvent } from "react";
import { Scan, X } from "lucide-react";
import type { BeatEdit, FocusBox, TakeBeat } from "../api";

const clamp = (n: number) => Math.min(1, Math.max(0, n));
const center = { x: 0.25, y: 0.25, w: 0.5, h: 0.5 };
const values = [["x", "Left"], ["y", "Top"], ["w", "Width"], ["h", "Height"]] as const;

function point(event: PointerEvent<HTMLDivElement>) {
  const r = event.currentTarget.getBoundingClientRect();
  return { x: clamp((event.clientX - r.left) / r.width), y: clamp((event.clientY - r.top) / r.height) };
}

type Props = { beat: TakeBeat; edit: BeatEdit; src: string; apply: (patch: BeatEdit) => void; pause: () => void };

export default function ShotEditor(props: Props) {
  const [open, setOpen] = useState(false);
  const { beat, edit } = props;
  return <>
    <button type="button" className="btn small" disabled={edit.hidden} aria-label={`Frame and trim ${beat.id}`} aria-haspopup="dialog"
      onClick={() => { props.pause(); setOpen(true); }}>
      <Scan size={15} />{edit.framing ? "Custom framing" : "Frame and trim"}
      {!!edit.trim_end && <small>−{edit.trim_end.toFixed(2)}s</small>}
    </button>
    {open && <Editor {...props} close={() => setOpen(false)} />}
  </>;
}

function Editor({ beat, edit, src, apply, close }: Props & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const start = useRef<{x: number; y: number} | null>(null);
  const [box, setBox] = useState(edit.framing ?? null);
  const [trim, setTrim] = useState(edit.trim_end ?? 0);
  const [error, setError] = useState(false);
  const [ready, setReady] = useState(false);
  const duration = beat.footage_end - beat.footage_start;
  const [time, setTime] = useState(Math.max(0, duration - trim - 0.2));
  useEffect(() => { dialog.current?.showModal(); }, []);

  function seek(seconds: number) {
    setTime(seconds);
    if (video.current?.readyState) video.current.currentTime = beat.footage_start + seconds;
  }
  function drag(e: PointerEvent<HTMLDivElement>) {
    if (!start.current || !e.isPrimary) return;
    const a = start.current, b = point(e);
    const w = Math.abs(a.x - b.x), h = Math.abs(a.y - b.y);
    if (w >= 0.01 && h >= 0.01) setBox({ x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w, h });
  }
  function resize(key: keyof FocusBox, value: number) {
    const next = { ...(box || center), [key]: value / 100 };
    next.x = Math.min(next.x, 1 - next.w);
    next.y = Math.min(next.y, 1 - next.h);
    setBox(next);
  }
  return <dialog className="shot-editor" aria-label={`Frame and trim ${beat.id}`} ref={dialog} onClose={close}>
    <div className="row between"><h3>Frame and trim · {beat.id}</h3>
      <button className="btn small ghost" aria-label="Close framing" onClick={() => dialog.current?.close()}><X size={16}/></button></div>
    <p>Drag around the detail to keep in focus. The camera leaves room for captions. Use the sliders for fine adjustments.</p>
    {error && <p role="alert">Could not open the original recording. Check the source file and reload.</p>}
    <div className="shot-stage" onPointerDown={e => {
      if (!e.isPrimary || e.button !== 0) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      start.current = point(e);
    }} onPointerMove={drag} onPointerUp={e => { drag(e); start.current = null; }} onPointerCancel={() => { start.current = null; }}>
      <video ref={video} muted playsInline preload="auto" src={src} aria-label="Original recording"
        onLoadedMetadata={() => seek(time)} onLoadedData={() => setReady(true)} onError={() => setError(true)} />
      {box && <i style={{ left: box.x * 100 + "%", top: box.y * 100 + "%", width: box.w * 100 + "%", height: box.h * 100 + "%" }}/>}
    </div>
    <label>Inspect frame · {time.toFixed(2)}s
      <input type="range" min={0} step="any" value={time} max={Math.max(0, duration - trim - 0.04)}
        onChange={e => seek(Number(e.target.value))} /></label>
    <div className="shot-settings">
      {values.map(([key, label]) => <label key={key}>{label} · {Math.round((box || center)[key] * 100)}%
        <input type="range" min={key === "w" || key === "h" ? 1 : 0} max={100}
          value={Math.round((box || center)[key] * 100)} onChange={e => resize(key, Number(e.target.value))} /></label>)}
    </div>
    {!!beat.max_trim && <label>Remove from end · {Number(trim.toFixed(3))}s
      <input type="range" min={0} step="0.001" aria-valuetext={trim.toFixed(3) + " seconds"} max={beat.max_trim} value={trim} onChange={e => {
        const end = Number(e.target.value);
        setTrim(end);
        seek(Math.max(0, duration - end - 0.04));
      }} /></label>}
    <p>Trimming keeps every interaction. If the narration runs longer, the last frame holds.</p>
    <div className="row between wrap">
      <button className="btn small" onClick={() => setBox(null)} disabled={!box}>Use automatic framing</button>
      <button className="btn primary" disabled={error || !ready} onClick={() => {
        apply({ framing: box, trim_end: trim, ...(box ? { zoom: "auto" } : {}) });
        dialog.current?.close();
      }}>Apply to draft</button>
    </div>
  </dialog>;
}
