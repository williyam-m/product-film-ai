import { Button } from "../ui/controls";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Menu, X } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

export function Brandmark() {
  return (
    <Link to="/" className="brandmark" aria-label="product-film-ai home">
      <img src="/favicon.svg" width="29" height="29" alt="" />
      <span>product-film-ai<span>.</span></span>
    </Link>
  );
}

/** The same links are available in the compact menu and in the desktop bar. */
export default function Navigation({ children, actions, menu, label }: {
  children: ReactNode;
  actions?: ReactNode;
  menu?: ReactNode;
  label?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();

  useEffect(() => {
    setOpen(false);
    if (!window.location.hash && window.scrollY) window.scrollTo({ top: 0, behavior: "instant" });
  }, [pathname]);

  useEffect(() => {
    if (!open) return;
    function dismiss(e: Event) {
      if (!header.current?.contains(e.target as Node)) setOpen(false);
    }
    function escape(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      setOpen(false);
      trigger.current?.focus();
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  return <header className="mast" ref={header} onClick={e => {
    if ((e.target as Element).closest("a")) setOpen(false);
  }}>
    <Brandmark />
    <nav className="mast-links" aria-label="Main">{children}</nav>
    {actions}
    <Button variant="plain" className={menu ? "menu-toggle" : "menu-toggle compact-only"} ref={trigger}
      aria-label="Toggle navigation" aria-expanded={open} aria-controls="navigation-panel" onClick={() => setOpen(!open)}>
      {label}
      <span className="compact-only">{open ? <X size={18} /> : <Menu size={18} />}</span>
    </Button>
    <div id="navigation-panel" className="menu-panel" hidden={!open}>
      <nav className="compact-only" aria-label="Main">{children}</nav>
      {menu}
    </div>
  </header>;
}
