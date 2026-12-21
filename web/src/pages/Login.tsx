import { useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Brandmark } from "../components/Shell";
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
    <div className="auth">
      <div className="card stack">
        <Brandmark />
        <h2 style={{ marginTop: 10 }}>{signup ? "Start free" : "Sign in"}</h2>
        {step === "email" ? (
          <form className="stack" onSubmit={request}>
            <p className="muted">Sign in with a 6-digit code from your email or server setup.</p>
            <label className="field">Work email<input className="input" type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            {signup && <label className="field">Your name<input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>}
            {error && <div className="notice err">{error}</div>}
            <button className="btn primary" disabled={busy}>Email me a code</button>
            <button className="btn ghost" type="button" disabled={busy} onClick={(e) => {
              if (!e.currentTarget.form?.reportValidity()) return;
              setError(null);
              setStep("existing");
            }}>I already have a code</button>
          </form>
        ) : (
          <form className="stack" onSubmit={verify}>
            <div className="notice">{step === "sent"
              ? `Check ${email} for “Your product-film-ai sign-in code”.`
              : `Enter the latest code for ${email}.`}</div>
            {devCode && <div className="notice ok">Development server: your code is <b className="mono">{devCode}</b></div>}
            <label className="field">Code<input className="input mono" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></label>
            {error && <div className="notice err">{error}</div>}
            <button className="btn primary" disabled={busy}>Continue</button>
            <button type="button" className="btn ghost small" disabled={busy} onClick={() => {
              setStep("email");
              setError(null);
              setDevCode(null);
              setCode("");
            }}>Back to email</button>
          </form>
        )}
        <p className="muted" style={{ fontSize: 13, margin: 0 }}>
          Coding agents can sign you up themselves: tell yours “Sign me up for product-film-ai. Follow <a href="/skill.md">/skill.md</a>”.
        </p>
      </div>
    </div>
  );
}
