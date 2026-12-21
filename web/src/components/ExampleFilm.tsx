import { BookOpen, Download, MousePointerClick } from "lucide-react";
import demo from "../../../docs/film/product-film-ai.mp4?url";
import poster from "../../../docs/film/poster.jpg?url";
import captions from "../../../docs/film/captions.vtt?url";

export default function ExampleFilm() {
  return <figure className="example-film">
    <video controls playsInline preload="none" poster={poster} src={demo} aria-label="Example product film">
      <track kind="captions" srcLang="en" label="English" src={captions} />
    </video>
    <figcaption>
      <strong>Try Acme Invoices</strong>
      <a href="/example/tour.html" target="_blank" rel="noopener noreferrer"><MousePointerClick size={15} /> Take the tour</a>
      <a href="/example/index.html" target="_blank" rel="noopener noreferrer"><BookOpen size={15} /> Read guide</a>
      <a href="/example/acme-guide.zip" download><Download size={15} /> Offline ZIP</a>
    </figcaption>
  </figure>;
}
