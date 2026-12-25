import type { ComponentPropsWithoutRef } from "react";

type Block = ComponentPropsWithoutRef<"div">;

export function Card({ as: Element = "div", className, ...props }: Block & { as?: "div" | "section" | "article" }) {
  return <Element className={["card", className].filter(Boolean).join(" ")} {...props} />;
}

export function Notice({ as: Element = "div", tone, className, ...props }: Block & {
  as?: "div" | "span" | "p";
  tone?: "error" | "success";
}) {
  const kind = tone === "error" ? "err" : tone === "success" ? "ok" : "";
  return <Element className={["notice", kind, className].filter(Boolean).join(" ")}
    role={tone === "error" ? "alert" : tone === "success" ? "status" : undefined} {...props} />;
}

export function ButtonGroup({ label, className, ...props }: Block & { label: string }) {
  return <div className={["tabs", className].filter(Boolean).join(" ")} aria-label={label} role="group" {...props} />;
}

export function Progress({ label, value }: { label: string; value: number }) {
  return <progress className="render-progress" aria-label={label} value={value} max={1} />;
}
