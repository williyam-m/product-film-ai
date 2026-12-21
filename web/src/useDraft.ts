import { useEffect, useState } from "react";
import type { Edits } from "./api";

interface History { past: Edits[]; edits: Edits; future: Edits[] }
const empty = (): History => ({ past: [], edits: {}, future: [] });

// Mounted per workspace, editor, film and base version. Never replay edits on a different take.
export function useDraft(key: string) {
  const [history, update] = useState<History>(() => {
    try {
      const saved = sessionStorage.getItem(key);
      const edits = saved && JSON.parse(saved);
      return edits && typeof edits === "object" && !Array.isArray(edits) ? { ...empty(), edits } : empty();
    } catch { return empty(); }
  });
  const [saved, setSaved] = useState(true);
  const { past, edits, future } = history;
  const dirty = Object.keys(edits).length > 0;
  useEffect(() => {
    try {
      if (dirty) sessionStorage.setItem(key, JSON.stringify(edits));
      else sessionStorage.removeItem(key);
      setSaved(true);
    } catch { setSaved(false); }
  }, [key, dirty, edits]);

  const setEdits = (next: Edits | ((old: Edits) => Edits)) => update(h => ({
    past: [...h.past.slice(-59), h.edits],
    edits: typeof next === "function" ? next(h.edits) : next,
    future: [],
  }));
  const undo = () => update(h => h.past.length ? {
    past: h.past.slice(0, -1), edits: h.past.at(-1)!, future: [h.edits, ...h.future],
  } : h);
  const redo = () => update(h => h.future.length ? {
    past: [...h.past, h.edits], edits: h.future[0], future: h.future.slice(1),
  } : h);
  const clear = () => {
    try { sessionStorage.removeItem(key); } catch { /* Storage unavailable. */ }
    update(empty());
  };
  return { dirty, edits, setEdits, saved, undo, redo, canUndo: !!past.length, canRedo: !!future.length, clear };
}
