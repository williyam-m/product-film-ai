import { Button, Select } from "../ui/controls";
import { useState } from "react";
import { AudioLines, Download, Headphones } from "lucide-react";
import type { Segment } from "../api";
import "./dubs.css";

export interface Dub {
  id: string;
  voice: string;
  status: "queued" | "rendering" | "overflow" | "ready" | "failed";
  done: number;
  error?: string;
  steps?: Record<string, { seconds: number; window: number; speed: number | null }>;
}

interface Props {
  dub: Dub | null;
  released: string;
  voices: Record<string, string>;
  rows: Segment[];
  edit: boolean;
  busy: boolean;
  complete: boolean;
  matches: boolean;
  playing: boolean;
  language: string;
  src: string;
  listen: (play: boolean) => void;
  render: (voice: string) => void;
  cancel: () => void;
}

export function running(dub: Dub | null) {
  return dub?.status === "queued" || dub?.status === "rendering";
}

export function Timing({ timing }: { timing: NonNullable<Dub["steps"]>[string] }) {
  const { seconds, window, speed } = timing;
  return <div className={speed ? "dub-timing" : "dub-timing over"}>
    <span>{speed ? speed > 1 ? `Fitted at ${speed.toFixed(2)}×` : "Natural pace" : "Shorten this line"}</span>
    <span>{seconds.toFixed(1)}s voice · {window.toFixed(1)}s shot</span>
  </div>;
}

export default function DubPanel({ dub, released, voices, rows, edit, busy, complete, matches, playing, language,
  src, listen, render, cancel }: Props) {
  const [voice, choose] = useState(() => dub && voices[dub.voice] ? dub.voice : Object.keys(voices)[0]);
  const active = running(dub);
  const ready = dub?.status === "ready" && matches;
  const long = rows.flatMap((row, i) => dub?.steps?.[row.beat_id!]?.speed === null ? [i + 1] : []);

  if (!edit && !dub && !released) return null;
  return <section className="dub-panel" aria-label="Translated narration">
    <div className="row between wrap">
      <strong className="row"><AudioLines size={18} /> Voiceover</strong>
      <span className="dub-state">{released ? "Voice published" : "Optional"}</span>
    </div>
    {active && dub ? <>
      <span role="status">{dub.status === "queued" ? "Waiting for the voice worker…" :
        dub.done === rows.length ? "Mixing the soundtrack…" : `Voicing step ${dub.done + 1} of ${rows.length}…`}</span>
      <progress max={rows.length + 1} value={dub.done} aria-label="Dubbing progress" />
      {edit && <Button size="small" disabled={busy} onClick={cancel}>Cancel dub</Button>}
    </> : <>
      {ready && dub && <>
        <div className="dub-ready">
          <strong>{released === dub.id ? "Released" : "Private preview"} · {voices[dub.voice] || dub.voice}</strong>
          <div className="row wrap">
            <Button size="small" variant="primary" aria-pressed={playing} onClick={() => listen(!playing)}>
              <Headphones size={15} /> {playing ? "Use original audio" : "Play dub"}
            </Button>
            <a className="btn small" href={src + "?download=1"} download><Download size={14} /> Dubbed MP4</a>
          </div>
          {playing && <span role="status">Playing in <bdi>{language}</bdi></span>}
        </div>
      </>}
      {dub?.status === "failed" && <div role="alert" className="dub-error">{dub.error}</div>}
      {dub?.status === "overflow" && matches && <div className="dub-error" role="alert">
        Shorten {long.length === 1 ? "step" : "steps"} {long.join(", ")} to fit the picture. No audio was cut.
        <Button size="small" onClick={() => {
          const field = document.getElementById("translate-step-" + long[0]);
          if (field) { field.focus(); field.scrollIntoView({ block: "center" }); }
        }}>Go to step {long[0]}</Button>
      </div>}
      {edit && (voice ? <>
        <label className="field">Local voice
          <Select disabled={busy} value={voice} onChange={e => choose(e.target.value)}>
            {Object.entries(voices).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select>
        </label>
        <div className="row wrap">
          <Button size="small" disabled={busy || !complete} onClick={() => render(voice)}>
            <AudioLines size={15} /> {dub ? "Render new dub" : "Render dub"}
          </Button>
          <span className="muted">{complete ? "Private until published" : "Finish the translation first"}</span>
        </div>
        <span className="muted">Speech stays on your server. The picture and timing stay unchanged.</span>
      </> : <span className="muted">No local voice for {language}. Install a matching macOS or eSpeak NG voice on the server and restart it. You can still publish subtitles.</span>)}
    </>}
  </section>;
}
