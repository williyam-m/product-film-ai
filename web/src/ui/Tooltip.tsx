import { useEffect, useRef } from "react";

/** One floating hint, outside clipped cards and timeline segments. */
export function Tooltip() {
  const hint = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const node = hint.current!;
    const events = new AbortController();
    const { signal } = events;
    let timer: number | undefined;
    function hide() {
      window.clearTimeout(timer);
      node.hidden = true;
    }
    function show(event: Event) {
      if ("pointerType" in event && event.pointerType === "touch") return;
      const source = event.target instanceof Element && event.target.closest<HTMLElement>("[data-hint]");
      if (!source) return;
      hide();
      timer = window.setTimeout(() => {
        if (!source.isConnected || !source.matches(":hover, :focus-visible")) return;
        const rect = source.getBoundingClientRect();
        node.textContent = source.dataset.hint || "";
        node.hidden = false;
        const left = rect.left + (rect.width - node.offsetWidth) / 2;
        node.style.left = Math.max(8, Math.min(left, innerWidth - node.offsetWidth - 8)) + "px";
        const above = rect.top - node.offsetHeight - 8;
        node.style.top = (above < 8 ? rect.bottom + 8 : above) + "px";
      }, 420);
    }
    for (const event of ["pointerover", "focusin"]) document.addEventListener(event, show, { signal });
    for (const event of ["pointerout", "focusout", "pointerdown", "keydown", "scroll"])
      document.addEventListener(event, hide, { capture: true, signal });
    window.addEventListener("resize", hide, { signal });
    return () => { hide(); events.abort(); };
  }, []);
  return <div className="tooltip" ref={hint} hidden aria-hidden />;
}
