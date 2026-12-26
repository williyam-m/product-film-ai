import { Video } from "../ui/Media";
import { Button } from "../ui/controls";
import { useRef, useState } from "react";
import { BookOpen, Download, Play, MonitorPlay, MousePointerClick, Smartphone, X } from "lucide-react";
import demo from "../../../docs/film/product-film-ai.mp4?url";
import poster from "../assets/studio.jpg?url";
import "./example.css";
import captions from "../../../docs/film/captions.vtt?url";
import chapters from "../../../docs/film/chapters.vtt?url";
import landscape from "../../../docs/film/acme-launch.mp4?url";
import landscapeText from "../../../docs/film/acme-launch.vtt?url";
import vertical from "../../../docs/film/acme-vertical.mp4?url";
import verticalText from "../../../docs/film/acme-vertical.vtt?url";

// The clip starts on frame 72 of the 30 fps master, after the result card.
const examples = {
  launch: { label: "Launch film", size: "16:9", icon: MonitorPlay, src: landscape, text: landscapeText, start: 0 },
  vertical: { label: "Social clip", size: "9:16", icon: Smartphone, src: vertical, text: verticalText, start: 2.4 },
};
type Format = keyof typeof examples;

export default function ExampleFilm() {
  const main = useRef<HTMLVideoElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [started, setStarted] = useState(false);
  const [format, setFormat] = useState<Format>();
  const position = useRef(0);
  const playing = useRef(true);
  const sample = format && examples[format];

  function show(next: Format) {
    if (next === format) return;
    const current = player.current;
    if (current && sample) {
      position.current = current.ended ? 0 : Math.max(0, current.currentTime + sample.start - examples[next].start);
      playing.current = current.ended || !current.paused;
      current.pause();
    } else {
      main.current?.pause();
      position.current = 0;
      playing.current = true;
      dialog.current?.showModal();
    }
    setFormat(next);
  }

  const options = (Object.keys(examples) as Format[]).map(id => {
    const { label, size, icon: Icon } = examples[id];
    return <Button type="button" key={id} size="small" onClick={() => show(id)} aria-pressed={format === id}>
      <Icon size={16} /> {label} <small>{size}</small>
    </Button>;
  });

  return <>
    <figure className="example-film">
      <div className="example-screen">
        <Video ref={main} cover={!started} playsInline preload="none" poster={poster} src={demo} aria-label="Example product film"
          onPlay={() => setStarted(true)} onEnded={() => setStarted(false)}>
          <track kind="captions" srcLang="en" label="English" src={captions} />
          <track kind="chapters" srcLang="en" label="Chapters" src={chapters} />
        </Video>
        {!started && <Button variant="plain" className="demo-play" onClick={() => {
          setStarted(true);
          void main.current?.play().catch(() => { /* The play button remains available. */ });
        }}>
          <span><Play size={18} fill="currentColor" /> Watch film</span>
        </Button>}
      </div>
      <figcaption>
        <div className="sample-options"><strong>Try Acme Invoices</strong>{options}</div>
        <a href="/example/tour.html" target="_blank" rel="noopener noreferrer"><MousePointerClick size={15} /> Take the tour</a>
        <a href="/example/index.html" target="_blank" rel="noopener noreferrer"><BookOpen size={15} /> Read guide</a>
        <a href="/example/acme-guide.zip" download><Download size={15} /> Offline ZIP</a>
      </figcaption>
    </figure>
    <dialog ref={dialog} aria-label="Acme Invoices examples" className="sample-player" onClose={() => setFormat(undefined)}>
      <div className="row between">
        <strong>Acme Invoices</strong>
        <Button size="small" variant="ghost" aria-label="Close example" onClick={() => dialog.current?.close()}><X size={18} /></Button>
      </div>
      {sample && <Video ref={player} key={format} src={sample.src} aria-label={sample.label} playsInline
        onLoadedMetadata={e => {
          const video = e.currentTarget;
          if (position.current < video.duration) video.currentTime = position.current;
          if (playing.current) void video.play().catch(() => { /* Browser requires a manual play. */ });
        }}>
        <track kind="captions" srcLang="en" label="English" src={sample.text} />
      </Video>}
      <div className="sample-options" role="group" aria-label="Compare formats">{options}</div>
    </dialog>
  </>;
}
