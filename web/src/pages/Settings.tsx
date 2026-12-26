import { Card, Notice } from "../ui/Surfaces";
import { confirmAction } from "../ui/dialog";
import { Button, Form, Input, Select } from "../ui/controls";
import PageHeader from "../components/PageHeader";
import { useState } from "react";
import { api, ago, chooseWorkspace, type Me, type Token } from "../api";
import { copy, useLoad, useSession } from "../hooks";
import { useDeviceName } from "../deviceName";

interface Member { id: number; user: number; email: string; name: string; role: string }

const KIND_LABEL: Record<Token["kind"], string> = { personal: "personal", capture: "prompt", ci: "GitHub Action" };

function workflow(apiUrl: string): string {
  return `# .github/workflows/product-film.yml
name: Product film
on:
  pull_request:
    types: [closed]
jobs:
  film:
    if: github.event.pull_request.merged == true
    runs-on: ubuntu-latest
    permissions:
      pull-requests: write   # to comment the film's link on the PR
    steps:
      - uses: williyam-m/product-film-ai/github-action@main
        with:
          api-url: ${apiUrl}
          key: \${{ secrets.PFA_KEY }}
          wait: "true"        # wait for the film and comment its link`;
}

function DeviceName({ me }: { me: Me }) {
  const device = useDeviceName(me);
  const [custom, setCustom] = useState<string>();
  const [error, setError] = useState(false);
  const { toast } = useSession();
  function save(name: string) {
    if (device.save(name)) {
      setCustom(undefined);
      setError(false);
      toast("Display name saved");
    } else setError(true);
  }
  return <Card className="stack device-name">
    <h3>Local workspace</h3>
    <Form className="row wrap" onSubmit={event => { event.preventDefault(); save(custom ?? device.custom); }}>
      <label className="field">Display name
        <Input value={custom ?? device.custom} placeholder={device.fallback} maxLength={60}
          onChange={event => setCustom(event.target.value)} />
      </label>
      <Button variant="primary" disabled={(custom ?? device.custom).trim() === device.custom}>Save name</Button>
      <Button type="button" disabled={!device.custom && !custom} onClick={() => save("")}>Use computer name</Button>
    </Form>
    {error && <Notice tone="error">Allow site storage to save a name in this browser.</Notice>}
    <p className="muted">This name appears in the navigation on this browser. Change your product name in <a href="/brand">Brand &amp; look</a>.</p>
  </Card>;
}

export default function Settings() {
  const { me, brand, refresh, toast } = useSession();
  const tokens = useLoad<Token[]>("tokens");
  const ciKeys = useLoad<Token[]>("ci/keys");
  const members = useLoad<Member[]>("members");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("editor");
  const [newKey, setNewKey] = useState<string | null>(null);
  const canPublish = me?.role === "owner" || me?.role === "editor";
  const isOwner = me?.role === "owner";
  const apiUrl = me?.publicUrl ?? location.origin;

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
  const setMemberRole = async (m: Member, next: string) => {
    try {
      await api(`members/${m.id}`, { method: "PATCH", body: { role: next } });
      toast(`${m.name || m.email} is now ${next}`);
      await members.reload();
      if (m.user === me?.id) await refresh(); // your own role: what this page lets you do changes too
    } catch (e) {
      toast((e as Error).message);
      void members.reload();
    }
  };
  const removeMember = async (m: Member) => {
    const self = m.user === me?.id;
    const question = self
      ? `Leave ${me?.workspace.name}? You lose its films, and your tokens for it stop working.`
      : `Remove ${m.email} from ${me?.workspace.name}? Their tokens for this workspace stop working.`;
    if (!await confirmAction(question, self ? "Leave workspace" : "Remove member")) return;
    try {
      await api(`members/${m.id}`, { method: "DELETE" });
      if (self) {
        chooseWorkspace(null);
        await refresh();
      } else {
        toast("Removed");
        void members.reload();
      }
    } catch (e) {
      toast((e as Error).message);
    }
  };
  const mintKey = async () => {
    try {
      const out = await api<Token & { token: string }>("ci/keys", { body: { brand: brand?.id, name: `GitHub Action (${brand?.name ?? "brand"})` } });
      setNewKey(out.token);
      void ciKeys.reload();
      void tokens.reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };
  const revoke = async (t: Token) => {
    if (!await confirmAction(`Revoke ${t.name} (${t.prefix}…)? Anything using it stops working.`, "Revoke token")) return;
    try {
      await api(`tokens/${t.id}`, { method: "DELETE" });
      void tokens.reload();
      void ciKeys.reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };

  return (
    <div>
      <PageHeader title="Settings" description={<>{me?.localMode ? "Local workspace" : me?.workspace.name} · {me?.role}</>} />
      {me?.localMode && <DeviceName me={me} />}
      <div className="grid2" style={{ alignItems: "start" }}>
        <Card className="stack">
          <h3>Team</h3>
          <table className="t responsive-table">
            <tbody>
              {members.data?.map((m) => {
                const self = m.user === me?.id;
                return (
                  <tr key={m.id}>
                    <td>{m.name || m.email}{self && <span className="muted"> (you)</span>}<div className="muted">{m.email}</div></td>
                    <td>
                      {isOwner ? (
                        <Select style={{ width: 110 }} value={m.role} onChange={(e) => setMemberRole(m, e.target.value)} aria-label={`Role of ${m.email}`}>
                          <option value="owner">Owner</option><option value="editor">Editor</option><option value="viewer">Viewer</option>
                        </Select>
                      ) : m.role}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {(self || isOwner) && <Button size="small" variant="ghost" danger onClick={() => removeMember(m)}>{self ? "Leave" : "Remove"}</Button>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {isOwner && (
            <div className="row">
              <Input type="email" placeholder="teammate@company.com" value={email} onChange={(e) => setEmail(e.target.value)} aria-label="Email to invite" />
              <Select style={{ width: 120 }} value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role"><option value="editor">Editor</option><option value="viewer">Viewer</option><option value="owner">Owner</option></Select>
              <Button variant="primary" disabled={!email} onClick={invite}>Invite</Button>
            </div>
          )}
        </Card>

        <Card className="stack">
          <h3>Tokens</h3>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Personal tokens act as you. Prompt tokens are scoped to one brand, expire in 14 days, and their re-records wait for someone to publish. GitHub Action keys can only queue pull-request films.</p>
          <table className="t responsive-table">
            <tbody>
              {tokens.data?.filter((t) => t.kind !== "ci").map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.prefix}…<div className="muted" style={{ fontFamily: "var(--sans)" }}>{t.name} · {KIND_LABEL[t.kind] ?? t.kind}{t.brand_name ? ` · ${t.brand_name}` : ""}</div></td>
                  <td className="muted">used {ago(t.last_used_at)}</td>
                  <td style={{ textAlign: "right" }}><Button size="small" variant="ghost" danger onClick={() => revoke(t)}>Revoke</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {tokens.data?.filter((t) => t.kind !== "ci").length === 0 && <p className="muted">No tokens. <code>pfa login</code> makes one for a machine.</p>}
        </Card>

        <Card className="stack" style={{ gridColumn: "1 / -1" }}>
          <h3>GitHub Action: a film of every merged pull request</h3>
          <p className="muted" style={{ fontSize: 14, margin: 0 }}>
            The Action tells product-film-ai when a pull request is merged; a runner with the repo records the film with its own coding agent and the Action comments the link on the pull request. Nothing from your repo leaves GitHub except the pull request's title, description and merge commit.
          </p>
          <div className="grid2" style={{ alignItems: "start" }}>
            <div className="stack">
              <b style={{ fontSize: 13 }}>1. Make a key for {brand?.name ?? "this brand"}</b>
              {newKey ? (
                <Notice tone="success" className="stack" style={{ gap: 6 }}>
                  <span>Add it to your repo as the secret <code>PFA_KEY</code> (Settings → Secrets and variables → Actions). It is shown once.</span>
                  <div className="row"><code className="mono" style={{ wordBreak: "break-all" }}>{newKey}</code><Button size="small" onClick={async () => { await copy(newKey); toast("Copied"); }}>Copy</Button></div>
                </Notice>
              ) : (
                <div><Button variant="primary" disabled={!canPublish} onClick={mintKey}>Make a GitHub Action key</Button></div>
              )}
              {!canPublish && <p className="muted" style={{ fontSize: 13 }}>Owners and editors make keys.</p>}
              {(ciKeys.data?.length ?? 0) > 0 && (
                <table className="t responsive-table">
                  <tbody>
                    {ciKeys.data?.map((t) => (
                      <tr key={t.id}>
                        <td className="mono">{t.prefix}…<div className="muted" style={{ fontFamily: "var(--sans)" }}>{t.name}{t.brand_name ? ` · ${t.brand_name}` : ""}</div></td>
                        <td className="muted">used {ago(t.last_used_at)}</td>
                        <td style={{ textAlign: "right" }}>{canPublish && <Button size="small" variant="ghost" danger onClick={() => revoke(t)}>Revoke</Button>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <b style={{ fontSize: 13, marginTop: 6 }}>3. Start a runner</b>
              <p className="muted" style={{ fontSize: 13, margin: 0 }}>On a machine with a checkout of the repo and a coding agent: <code>pfa runner</code>. See Runners.</p>
            </div>
            <div className="stack" style={{ gap: 6 }}>
              <div className="row"><b style={{ fontSize: 13 }}>2. Add the workflow</b><span className="spacer" /><Button size="small" onClick={async () => { await copy(workflow(apiUrl)); toast("Copied"); }}>Copy</Button></div>
              <pre className="code" style={{ fontSize: 11.5 }}>{workflow(apiUrl)}</pre>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
