import { Card } from "../ui/Surfaces";
import type { ReactNode } from "react";
import { Brandmark } from "./Navigation";

export default function AuthPanel({ title, children }: { title: string; children: ReactNode }) {
  return <main className="auth">
    <Card as="section" className="stack">
      <Brandmark />
      <h1>{title}</h1>
      {children}
    </Card>
  </main>;
}
