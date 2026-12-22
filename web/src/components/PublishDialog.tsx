import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, CheckCircle2, Globe2, History, ListVideo, X } from "lucide-react";
import { api, ApiError, fmtTime, type Version } from "../api";
import { useLoad } from "../hooks";
import "./publish.css";

type Summary = Pick<Version, "id" | "number" | "title" | "duration"> & {
  steps: number; tour: boolean; action: { label: string; url: string } | null;
};
interface Impact {
  film: string;
  live: Summary | null;
  candidate: Summary;
  review: string;
  visibility: string;
  video_available: boolean;
  path_count: number;
  paths: { id: string; title: string; lesson: number }[];
  docs_sections: number;
  open_threads: number;
  lost_languages: string[];
  dubbed: string[];
  lost_dubs: string[];
  missing_dubs: string[];
  added_languages: string[];
  languages: string[];
}

const languageNames = Intl.DisplayNames && new Intl.DisplayNames(["en"], { type: "language" });
const names = (codes: string[]) => codes.map(code => languageNames?.of(code) || code).join(", ");

function ImpactSummary({ data, inspect }: { data: Impact; inspect: (tab: "languages" | "comments") => void }) {
  const { live, candidate: cut } = data;
  const loss = data.lost_languages.length;
  const actionChanged = live?.action?.url !== cut.action?.url || live?.action?.label !== cut.action?.label;
  return <>
    <div className="cut-comparison">
      {([live, cut] as const).map((version, i) => <div key={i}>
        <span className="kicker">{i ? "After publishing" : "Live now"}</span>
        {version ? <>
          <strong>v{version.number} · <bdi>{version.title}</bdi></strong>
          <span>{fmtTime(version.duration)} · {version.steps} {version.steps === 1 ? "step" : "steps"}{version.tour && " · Tour"}</span>
        </> : <strong>Unpublished</strong>}
      </div>)}
    </div>
    {!!data.missing_dubs?.length && <div className="notice err" role="alert">
      Missing audio for {names(data.missing_dubs)}. Render a new dub or publish these translations with original audio.
      <button type="button" className="btn small" onClick={() => inspect("languages")}>Repair audio</button>
    </div>}
    {!data.video_available && !data.missing_dubs?.length &&
      <div className="notice err" role="alert">This video is missing or unreadable. Restore it before publishing.</div>}
    <section>
      <h3><ListVideo size={17} /> Where this cut will appear</h3>
      <p>{data.visibility === "private" ? "Only workspace members can view this private film." :
        "Existing links, embeds and guides will switch to this cut."}</p>
      {data.path_count > 0 && <>
        <p>{data.path_count} live {data.path_count === 1 ? "path" : "paths"} will update. Viewers will need to complete this lesson again. Re-export any offline courses.</p>
        <ul>{data.paths.map(p => <li key={p.id}>
          <Link to={"/paths/" + p.id} target="_blank" rel="noopener noreferrer"><bdi>{p.title}</bdi> <ArrowUpRight size={13} /></Link>
          <span>Lesson {p.lesson}</span>
        </li>)}</ul>
        {data.path_count > data.paths.length && <small>And {data.path_count - data.paths.length} more</small>}
      </>}
      {data.docs_sections > 0 && <p>Linked documentation sections · {data.docs_sections}</p>}
    </section>
    <section>
      <h3><Globe2 size={17} /> Languages</h3>
      <p>{data.languages.length ? "Original plus " + names(data.languages) : "Original language only"}</p>
      {!!data.dubbed?.length && <p>Dubbed audio · {names(data.dubbed)}</p>}
      {!!data.lost_dubs?.length && <div className="notice">
        <strong>{names(data.lost_dubs)}</strong> will switch back to the original audio.
        <button type="button" className="btn small" onClick={() => inspect("languages")}>Review audio</button>
      </div>}
      {loss > 0 && <div className="notice">
        <strong>{names(data.lost_languages)}</strong> {loss === 1 ? "is" : "are"} missing on this cut.
        Viewers using these translations will see the original text.
        <button type="button" className="btn small" onClick={() => inspect("languages")}>Review translations</button>
      </div>}
    </section>
    {live?.tour && !cut.tour && <div className="notice">The interactive tour will be unavailable on this cut.</div>}
    {actionChanged && <div className="notice">{cut.action ? <>
      The viewer button will read <strong>{cut.action.label}</strong> and open <bdi>{cut.action.url}</bdi>.
    </> : "The viewer action button will be removed."}</div>}
    {data.open_threads > 0 && <div className="notice">
      {data.open_threads} unresolved {data.open_threads === 1 ? "thread" : "threads"} on this cut.
      <button type="button" className="btn small" onClick={() => inspect("comments")}>Review comments</button>
    </div>}
  </>;
}

export default function PublishDialog({ filmId, cut, close, inspect, published }: {
  filmId: string; cut: Pick<Version, "id" | "number">; close: () => void;
  inspect: (tab: "languages" | "comments") => void; published: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const report = useLoad<Impact>("versions/" + cut.id + "/impact");
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const [changed, setChanged] = useState(false);
  const data = report.data;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  const publish = async () => {
    if (!data || busy || changed || !data.video_available) return;
    setBusy(true);
    try {
      await api("films/" + filmId + "/versions/" + cut.id + "/publish", { body: { review: data.review } });
      published();
    } catch (e) {
      setIssue((e as Error).message);
      setChanged(e instanceof ApiError && e.status === 409);
      setBusy(false);
    }
  };
  const refresh = async () => {
    setBusy(true);
    setIssue("");
    await report.reload();
    dialog.current?.querySelector(".review-body")?.scrollTo?.(0, 0);
    setChanged(false);
    setBusy(false);
  };
  const rollback = data?.live && data.live.number > cut.number;
  return <dialog className="publish-review" ref={dialog} aria-labelledby="publish-title"
    onCancel={e => { e.preventDefault(); if (!busy) close(); }}>
    <header>
      <div><div className="kicker">Publication review</div>
        <h2 id="publish-title">{rollback ? "Restore" : "Publish"} version {cut.number}?</h2></div>
      <button className="btn ghost small" aria-label="Close review" disabled={busy} onClick={close}><X size={18} /></button>
    </header>
    <div className="review-body">
      {report.error ? <div className="notice err" role="alert">{report.error}</div> :
        !data ? <p role="status">Checking the live film…</p> :
        data.live?.id === cut.id ? <p role="status">This version is already live.</p> :
        <ImpactSummary data={data} inspect={inspect} />}
    </div>
    <footer>
      {issue && <div className="notice err" role="alert">{issue}</div>}
      <div className="row between wrap">
        <button className="btn" disabled={busy} onClick={close}>Cancel</button>
        {report.error || changed || (data && !data.video_available) ?
          <button className="btn dark" disabled={busy} onClick={refresh}>Recheck impact</button> :
          data?.live?.id !== cut.id && <button className="btn dark" disabled={busy || !data} onClick={publish}>
            {rollback ? <History size={15} /> : <CheckCircle2 size={15} />}
            {busy ? "Publishing…" : "Confirm publication"}
          </button>}
      </div>
    </footer>
  </dialog>;
}
