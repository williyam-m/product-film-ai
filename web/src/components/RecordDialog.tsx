import { useModal } from "../ui/dialog";
import { Notice } from "../ui/Surfaces";
import { Button, Checkbox, Disclosure, TextArea } from "../ui/controls";
import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { api } from "../api";
import { CreativeBrief, type Brief } from "./Direction";
import { copy, useSession } from "../hooks";

interface PromptOut { prompt: string; requestId: string; token: string | null; install: string }
type Mode = "film" | "docs" | "missing";

const AGENTS = [
  { id: "claude", label: "Claude Code", cmd: (p: string) => `claude ${shq(p)}` },
  { id: "copilot", label: "GitHub Copilot (VS Code)", cmd: (p: string) => p },
  { id: "cursor", label: "Cursor", cmd: (p: string) => p },
  { id: "codex", label: "Codex", cmd: (p: string) => `codex ${shq(p)}` },
];

const HEADINGS: Record<Mode, string> = {
  film: "A film of your product",
  docs: "The films your docs need",
  missing: "Films of every feature without one",
};

function shq(s: string): string {
  return `'${s.replace(/'/g, `'\\''`)}'`;
}

export default function RecordDialog({
  onClose,
  brandId,
  featureIds = [],
  docsSectionIds = [],
  film,
  title,
  mode = "film",
}: {
  onClose: () => void;
  brandId?: number;
  featureIds?: string[];
  docsSectionIds?: string[];
  film?: string;
  title?: string;
  mode?: Mode;
}) {
  const { brand, me } = useSession();
  const [out, setOut] = useState<PromptOut | null>(null);
  const [planning, setPlanning] = useState(false);
  const [brief, setBrief] = useState<Brief>({});
  const [notes, setNotes] = useState("");
  const [ownLogin, setOwnLogin] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const dialog = useModal();
  const [feedback, setFeedback] = useState("");
  useEffect(() => {
    if (out) dialog.current!.scrollTop = 0;
  }, [out]);

  const copyPrompt = async (value: string, label: string) => {
    const ok = await copy(value);
    setFeedback(ok ? label : "Could not access the clipboard. Select and copy the prompt above.");
  };

  const make = async () => {
    setBusy(true);
    setError(null);
    try {
      setOut(await api<PromptOut>("record/prompt", { body: {
        brand: brandId ?? brand?.id, featureIds, docsSectionIds, film, instructions: notes, ownLogin, mode,
        ...(Object.keys(brief).length && { brief }),
      } }));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const heading = title ? (film ? `A new take of “${title}”` : `Film “${title}”`) : film ? "Record a new take" : HEADINGS[mode];

  return (
    <dialog ref={dialog} className="record" aria-label="Record a film" onCancel={onClose}
      onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="dialog">
        <div className="row between">
          <div className="kicker">Record {mode === "film" ? "a film" : "films"}</div>
          <Button variant="ghost" size="small" aria-label="Close" onClick={onClose}><X size={18} /></Button>
        </div>
        <h2>{heading}</h2>
        <p className="muted">
          Paste the prompt into your coding agent. It records a local demo and writes the script. After review, product-film-ai adds the voiceover and renders your film.
        </p>
        {!out ? (
          <div className="stack">
            <Disclosure className="brief" onToggle={e => setPlanning(e.currentTarget.open)} heading={<>Creative brief <small>{Object.values(brief).some(Boolean) ? "Included" : "Optional"}</small></>}>
              {planning && <CreativeBrief value={brief} change={setBrief} />}
            </Disclosure>
            <label className="field">
              Notes for the agent (optional)
              <TextArea maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Sign in as demo@example.test. Start it with npm run dev:demo. Keep it under 45 seconds." />
            </label>
            {!me?.localMode && <label className="check">
              <Checkbox checked={ownLogin} onChange={(e) => setOwnLogin(e.target.checked)} />
              Record it with my own login (no prompt token; re-records publish straight away)
            </label>}
            <ol className="muted" style={{ margin: 0, paddingLeft: 18, fontSize: 14 }}>
              <li>Before it starts anything, the agent runs a safety check and tells you what it found.</li>
              <li>It films a second copy of the app on a free port, with made-up data. Your dev server is left alone.</li>
              <li>Secrets on screen or in a line block the upload. Your source code never leaves your machine.</li>
            </ol>
            {error && <Notice tone="error">{error}</Notice>}
            <div className="row">
              <Button variant="primary" onClick={make} disabled={busy}>{busy ? "Making the prompt…" : "Make the prompt"}</Button>
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
            </div>
          </div>
        ) : (
          <div className="stack">
            <pre className="code" data-testid="prompt">{out.prompt}</pre>
            <div className="row wrap">
              <Button variant="primary" onClick={() => copyPrompt(out.prompt, "Prompt copied")}>Copy prompt</Button>
              <span className="muted" style={{ fontSize: 13 }}>Request {out.requestId}{out.token ? " · includes a 14-day token scoped to this brand" : ""}</span>
            </div>
            <div className="agent-buttons">
              {AGENTS.map((a) => (
                <Button key={a.id} size="small" onClick={() => copyPrompt(a.cmd(out.prompt), `Copied for ${a.label}`)}>
                  {a.label}
                </Button>
              ))}
            </div>
            {feedback && <Notice role="status">{feedback}</Notice>}
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>
              Claude Code and Codex: the button copies a terminal command. Copilot and Cursor: paste the prompt into agent chat.
              In Claude Code or Copilot with the tools installed you can also type <code>/record_film</code> (the server's slash commands).
              Follow the agent's progress on the Films page under “Agent activity”.
            </p>
            <div className="row"><Button onClick={onClose}>Done</Button></div>
          </div>
        )}
      </div>
    </dialog>
  );
}
