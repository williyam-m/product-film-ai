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
  const [sent, setSent] = useState(false);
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
      setSent(true);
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
        <p className="muted">No password. We email you a 6-digit code.</p>
        {!sent ? (
          <form className="stack" onSubmit={request}>
            <label className="field">Work email<input className="input" type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} /></label>
            {signup && <label className="field">Your name<input className="input" value={name} onChange={(e) => setName(e.target.value)} /></label>}
            {error && <div className="notice err">{error}</div>}
            <button className="btn primary" disabled={busy}>Email me a code</button>
          </form>
        ) : (
          <form className="stack" onSubmit={verify}>
            <div className="notice">Check {email} for “Your product-film-ai sign-in code”.</div>
            {devCode && <div className="notice ok">Development server: your code is <b className="mono">{devCode}</b></div>}
            <label className="field">Code<input className="input mono" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required autoFocus value={code} onChange={(e) => setCode(e.target.value)} /></label>
            {error && <div className="notice err">{error}</div>}
            <button className="btn primary" disabled={busy}>Continue</button>
            <button type="button" className="btn ghost small" onClick={() => setSent(false)}>Use another email</button>
          </form>
        )}
        <p className="muted" style={{ fontSize: 13, margin: 0 }}>
          Coding agents can sign you up themselves: tell yours “Sign me up for product-film-ai. Follow <a href="/skill.md">/skill.md</a>”.
        </p>
      </div>
    </div>
  );
}
