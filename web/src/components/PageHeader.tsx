import type { ReactNode } from "react";

export default function PageHeader({ title, description, children }: {
  title: string;
  description?: ReactNode;
  children?: ReactNode;
}) {
  return <header className="page-head">
    <h1>{title}</h1>
    {description && <p>{description}</p>}
    {children && <div className="page-actions">{children}</div>}
  </header>;
}
