import { useSyncExternalStore } from "react";
import type { Me } from "./api";

const update = "pfa-device-name";
function subscribe(refresh: () => void) {
  window.addEventListener(update, refresh);
  window.addEventListener("storage", refresh);
  return () => {
    window.removeEventListener(update, refresh);
    window.removeEventListener("storage", refresh);
  };
}

/** The device nickname is per browser and workspace. It never becomes a brand name. */
export function useDeviceName(me: Me | null) {
  const key = me?.localMode ? `pfa.deviceName.${me.workspace.id}` : null;
  const fallback = me?.deviceName || "Local workspace";
  const custom = useSyncExternalStore(subscribe, () => {
    try { return key ? localStorage.getItem(key) || "" : ""; } catch { return ""; }
  });
  function save(value: string) {
    if (!key) return false;
    try {
      if (value.trim()) localStorage.setItem(key, value.trim());
      else localStorage.removeItem(key);
      window.dispatchEvent(new Event(update));
      return true;
    } catch { return false; }
  }
  return { custom, fallback, name: custom || fallback, save };
}
