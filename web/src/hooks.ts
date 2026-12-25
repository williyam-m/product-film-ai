import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, type Brand, type Me } from "./api";

export function useLoad<T>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const generation = useRef(0);
  const reload = useCallback(async () => {
    const current = ++generation.current;
    if (!path) return;
    try {
      const result = await api<T>(path);
      if (current !== generation.current) return;
      setData(result);
      setError(null);
    } catch (e) {
      if (current === generation.current) setError((e as Error).message);
    } finally {
      if (current === generation.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  // Clear the previous result before painting a new set of filters or a different workspace.
  useLayoutEffect(() => {
    setLoading(!!path);
    setError(null);
    setData(null);
    void reload();
    return () => { ++generation.current; };
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export function useInterval(fn: () => void, ms: number | null) {
  const saved = useRef(fn);
  saved.current = fn;
  useEffect(() => {
    if (ms === null) return;
    const id = window.setInterval(() => saved.current(), ms);
    return () => window.clearInterval(id);
  }, [ms]);
}

export interface Session {
  me: Me | null;
  brand: Brand | null;
  setBrandId: (id: number) => void;
  refresh: () => Promise<void>;
  toast: (msg: string) => void;
}

export const SessionContext = createContext<Session>({
  me: null,
  brand: null,
  setBrandId: () => {},
  refresh: async () => {},
  toast: () => {},
});

export const useSession = () => useContext(SessionContext);

export async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { return document.execCommand("copy"); } catch { return false; } finally { ta.remove(); }
  }
}

/** Close before React removes the dialog so the browser can restore trigger focus. */
export function useModal() {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return dialog;
}
