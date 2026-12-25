import type { ReactNode } from "react";
import { Brandmark } from "./Navigation";

export default function AuthPanel({ title, children }: { title: string; children: ReactNode }) {
  return <main className="auth">
    <section className="card stack">
      <Brandmark />
      <h1>{title}</h1>
      {children}
    </section>
  </main>;
}
