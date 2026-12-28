import { useId, useState, type ComponentProps, type CSSProperties } from "react";
import { ChevronDown, Search, Upload } from "lucide-react";
import { Notice } from "./Surfaces";
import { bindSelect } from "../../../agent/pfa/assets/ui/select.js";

type ButtonProps = ComponentProps<"button"> & {
  variant?: "primary" | "ghost" | "plain";
  size?: "small" | "big";
  danger?: boolean;
};

export function Button({ variant, size, danger, className, ...props }: ButtonProps) {
  const classes = [variant === "plain" ? "" : "btn", variant, size, danger && "danger", className];
  return <button className={classes.filter(Boolean).join(" ")} {...props} />;
}

export function Select({ className = "", ...props }: Omit<ComponentProps<"select">, "multiple" | "size" | "ref">) {
  return <select ref={bindSelect} className={`select ${className}`.trim()} {...props} />;
}

export function Input({ className = "", ...props }: ComponentProps<"input">) {
  return <input className={`input ${className}`.trim()} {...props} />;
}

export function SearchInput({ label, ...props }: ComponentProps<"input"> & { label: string }) {
  return <label className="search">
    <Search size={17} aria-hidden />
    <Input type="search" aria-label={label} placeholder={label} {...props} />
  </label>;
}

export function TextArea({ className = "", ...props }: ComponentProps<"textarea">) {
  return <textarea className={`textarea ${className}`.trim()} {...props} />;
}

export function Checkbox(props: Omit<ComponentProps<"input">, "type">) {
  return <input type="checkbox" {...props} />;
}

export function Slider({ min = 0, max = 100, value, style, ...props }: Omit<ComponentProps<"input">, "type">) {
  const progress = (Number(value) - Number(min)) / (Number(max) - Number(min) || 1);
  return <input type="range" min={min} max={max} value={value} {...props}
    style={{ ...style, "--fill": Math.min(1, Math.max(0, progress)) * 100 + "%" } as CSSProperties} />;
}

export function FileButton({ children, ...props }: Omit<ComponentProps<"input">, "type">) {
  return <label className="btn small file-button">
    <Upload size={15} />{children}<input className="sr-only" type="file" {...props} />
  </label>;
}

export function Disclosure({ heading, children, ...props }: ComponentProps<"details"> & { heading: React.ReactNode }) {
  return <details {...props}>
    <summary><span>{heading}</span><ChevronDown size={17} aria-hidden /></summary>
    {children}
  </details>;
}

/** Keep platform validation and focus behavior while displaying errors in the form. */
export function Form({ children, ...props }: ComponentProps<"form">) {
  const [error, setError] = useState("");
  const id = useId();
  return <form {...props} onInvalid={event => {
    event.preventDefault();
    const field = event.target as HTMLInputElement;
    if (field.form?.querySelector("input:invalid,textarea:invalid,select:invalid") !== field) return;
    field.focus();
    setError(field.validationMessage);
  }} onInput={() => setError("")} aria-describedby={error ? id : undefined}>
    {children}
    {error && <Notice id={id} tone="error">{error}</Notice>}
  </form>;
}
