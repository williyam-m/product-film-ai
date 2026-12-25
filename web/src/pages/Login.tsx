import { Notice } from "../ui/Surfaces";
import { Button, Form, Input } from "../ui/controls";
import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import AuthPanel from "../components/AuthPanel";
import { useSession } from "../hooks";

export default function Login() {
  const [params] = useSearchParams();
  const { refresh } = useSession();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "sent" | "existing">("email");
  const [devCode, setDevCode] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const signup = params.get("signup") === "1";

  const request = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ status: string; devCode?: string }>("auth/login", { body: { email } });
      setStep("sent");
      setDevCode(out.devCode ?? null);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const verify = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("auth/verify", { body: { email, code, name } });
      await refresh();
      const next = params.get("next");
      nav(next && next.startsWith("/") && !next.startsWith("//") ? next : "/films", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthPanel title={signup ? "Start free" : "Sign in"}>
      {step === "email" ? (
        <Form className="stack" onSubmit={request}>
          <p className="muted">Sign in with a 6-digit code from your email or server setup.</p>
          <label className="field">Work email<Input type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          {signup && <label className="field">Your name<Input value={name} onChange={(e) => setName(e.target.value)} /></label>}
          {error && <Notice tone="error">{error}</Notice>}
          <Button variant="primary" disabled={busy}>Email me a code</Button>
          <Button variant="ghost" type="button" disabled={busy} onClick={(e) => {
            if (!e.currentTarget.form?.reportValidity()) return;
            setError(null);
            setStep("existing");
          }}>I already have a code</Button>
        </Form>
      ) : (
        <Form className="stack" onSubmit={verify}>
          <Notice>{step === "sent"
            ? `Check ${email} for “Your product-film-ai sign-in code”.`
            : `Enter the latest code for ${email}.`}</Notice>
          {devCode && <Notice tone="success">Development server: your code is <b className="mono">{devCode}</b></Notice>}
          <label className="field">Code<Input className="mono" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></label>
          {error && <Notice tone="error">{error}</Notice>}
          <Button variant="primary" disabled={busy}>Continue</Button>
          <Button type="button" variant="ghost" size="small" disabled={busy} onClick={() => {
            setStep("email");
            setError(null);
            setDevCode(null);
            setCode("");
          }}>Back to email</Button>
        </Form>
      )}
      <p className="muted" style={{ fontSize: 13, margin: 0 }}>
        Coding agents can sign you up themselves: tell yours “Sign me up for product-film-ai. Follow <a href="/skill.md">/skill.md</a>”.
      </p>
    </AuthPanel>
  );
}
