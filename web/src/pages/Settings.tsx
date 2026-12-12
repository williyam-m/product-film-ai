import { useState } from "react";
import { api, ago, type Token } from "../api";
import { useLoad, useSession } from "../hooks";

interface Member { id: number; email: string; name: string; role: string }

export default function Settings() {
  const { me, toast } = useSession();
  const tokens = useLoad<Token[]>("tokens");
  const members = useLoad<Member[]>("members");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("editor");

  const invite = async () => {
    try {
      await api("members", { body: { email, role } });
      setEmail("");
      toast("Invited");
      void members.reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };

  return (
    <div>
      <div className="page-head"><div><h1>Settings</h1><p>{me?.workspace.name} · you are {me?.role}</p></div></div>
      <div className="grid2" style={{ alignItems: "start" }}>
        <div className="card stack">
          <h3>Team</h3>
          <table className="t"><tbody>{members.data?.map((m) => <tr key={m.id}><td>{m.name || m.email}<div className="muted">{m.email}</div></td><td>{m.role}</td></tr>)}</tbody></table>
          {me?.role === "owner" && (
            <div className="row">
              <input className="input" type="email" placeholder="teammate@company.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email to invite" />
              <select className="select" style={{ width: 120 }} value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role"><option value="editor">Editor</option><option value="viewer">Viewer</option><option value="owner">Owner</option></select>
              <button className="btn primary" disabled={!email} onClick={invite}>Invite</button>
            </div>
          )}
        </div>
        <div className="card stack">
          <h3>Tokens</h3>
          <p className="muted" style={{ fontSize: 13 }}>Personal tokens act as you. Prompt tokens are scoped to one brand, expire in 14 days, and their re-records wait for someone to publish.</p>
          <table className="t">
            <tbody>
              {tokens.data?.map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.prefix}…<div className="muted" style={{ fontFamily: "var(--sans)" }}>{t.name} · {t.kind}{t.brand_name ? ` · ${t.brand_name}` : ""}</div></td>
                  <td className="muted">used {ago(t.last_used_at)}</td>
                  <td><button className="btn small ghost danger" onClick={async () => { await api(`tokens/${t.id}`, { method: "DELETE" }); void tokens.reload(); }}>Revoke</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
