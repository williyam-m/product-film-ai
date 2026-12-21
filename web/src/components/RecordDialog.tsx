import { useEffect, useState } from "react";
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
  const { brand, toast, me } = useSession();
  const [out, setOut] = useState<PromptOut | null>(null);
  const [planning, setPlanning] = useState(false);
  const [brief, setBrief] = useState<Brief>({});
  const [notes, setNotes] = useState("");
  const [ownLogin, setOwnLogin] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const heading = title ? (film ? `A new take of “${title}”` : `Film “${title}”`) : film ? "Record a new take" : HEADINGS[mode];

  return (
    <div className="backdrop" onClick={onClose}>
      <div className="dialog" role="dialog" aria-modal="true" aria-label="Record a film" onClick={(e) => e.stopPropagation()}>
        <div className="kicker">Record {mode === "film" ? "a film" : "films"}</div>
        <h2>{heading}</h2>
        <p className="muted">
          Paste the prompt into the coding agent you already use. It records a throwaway copy of your app on your machine, writes the
          voiceover with its own model, and uploads a take that passed every check. product-film-ai voices and renders it.
        </p>
        {!out ? (
          <div className="stack">
            <details className="brief" onToggle={e => setPlanning(e.currentTarget.open)}>
              <summary>Creative brief <small>{Object.values(brief).some(Boolean) ? "Included" : "Optional"}</small></summary>
              {planning && <CreativeBrief value={brief} change={setBrief} />}
            </details>
            <label className="field">
              Notes for the agent (optional)
              <textarea className="textarea" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Sign in as demo@acme.test. Start it with npm run dev:demo. Keep it under 45 seconds." />
            </label>
            {!me?.localMode && <label className="check">
              <input type="checkbox" checked={ownLogin} onChange={(e) => setOwnLogin(e.target.checked)} />
              Record it with my own login (no prompt token; re-records publish straight away)
            </label>}
            <ol className="muted" style={{ margin: 0, paddingLeft: 18, fontSize: 14 }}>
              <li>Before it starts anything, the agent runs a safety check and tells you what it found.</li>
              <li>It films a second copy of the app on a free port, with made-up data. Your dev server is left alone.</li>
              <li>Secrets on screen or in a line block the upload. Your source code never leaves your machine.</li>
            </ol>
            {error && <div className="notice err">{error}</div>}
            <div className="row">
              <button className="btn primary" onClick={make} disabled={busy}>{busy ? "Making the prompt…" : "Make the prompt"}</button>
              <button className="btn ghost" onClick={onClose}>Cancel</button>
            </div>
          </div>
        ) : (
          <div className="stack">
            <pre className="code" data-testid="prompt">{out.prompt}</pre>
            <div className="row wrap">
              <button className="btn primary" onClick={async () => { await copy(out.prompt); toast("Prompt copied"); }}>Copy prompt</button>
              <span className="muted" style={{ fontSize: 13 }}>Request {out.requestId}{out.token ? " · includes a 14-day token scoped to this brand" : ""}</span>
            </div>
            <div className="agent-buttons">
              {AGENTS.map((a) => (
                <button key={a.id} className="btn small" onClick={async () => { await copy(a.cmd(out.prompt)); toast(`Copied for ${a.label}`); }}>
                  {a.label}
                </button>
              ))}
            </div>
            <p className="muted" style={{ fontSize: 13, margin: 0 }}>
              Claude Code and Codex: the button copies a terminal command. Copilot and Cursor: paste the prompt into agent chat.
              In Claude Code or Copilot with the tools installed you can also type <code>/record_film</code> (the server's slash commands).
              Follow the agent's progress on the Films page under “Agents at work”.
            </p>
            <div className="row"><button className="btn" onClick={onClose}>Done</button></div>
          </div>
        )}
      </div>
    </div>
  );
}
