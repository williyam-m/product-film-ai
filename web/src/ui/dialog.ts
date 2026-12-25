import { useLayoutEffect, useRef } from "react";
export { confirmAction, showCopy } from "../../../agent/pfa/assets/ui/dialog.js";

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
