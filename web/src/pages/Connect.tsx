import { ButtonGroup, Card, Notice } from "../ui/Surfaces";
import { Button } from "../ui/controls";
import PageHeader from "../components/PageHeader";
import { useState } from "react";
import { api } from "../api";
import { copy, useSession } from "../hooks";

function Block({ title, code }: { title: string; code: string }) {
  const { toast } = useSession();
  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row"><b>{title}</b><span className="spacer" /><Button size="small" onClick={async () => { toast(await copy(code) ? "Copied" : "Select the command and copy it manually."); }}>Copy</Button></div>
      <pre className="code">{code}</pre>
    </div>
  );
}

export default function Connect() {
  const { toast, brand, me } = useSession();
  const [agent, setAgent] = useState("Claude Code");
  const [token, setToken] = useState<string | null>(null);
  const origin = me?.publicUrl ?? location.origin;
  const local = Boolean(me?.localMode);
  const mint = async () => {
    try {
      const out = await api<{ token: string }>("tokens", { body: { name: "pfa install", client: "web", brand: brand?.id } });
      setToken(out.token);
    } catch (e) {
      toast((e as Error).message);
    }
  };
  const install = local
    ? `curl -fsSL ${origin}/install.sh | bash`
    : `curl -fsSL ${origin}/install.sh | PFA_TOKEN=${token ?? "<token>"} bash`;
  return (
    <div>
      <PageHeader title="Connect your coding agent" description="Install the local MCP server so your coding agent can plan, record and narrate films." />
      <div className="stack setup">
        {!local && <Card className="stack">
          <div className="kicker">Step 1</div>
          <h3>Make a token</h3>
          {token ? <Notice tone="success">Your token (shown once): <b className="mono">{token}</b></Notice> : <div><Button variant="primary" onClick={mint}>Make a token for this machine</Button></div>}
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Or run <code>pfa login</code> and approve the code in this browser.</p>
        </Card>}
        <Card className="stack">
          <div className="kicker">{local ? "Step 1" : "Step 2"}</div>
          <Block title="Install and configure every agent it finds" code={install} />
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Installs the <code>pfa</code> CLI and MCP server (the build that matches this server) and Chromium, then adds the <code>product-film-ai</code> server to Claude Code, VS Code (GitHub Copilot), Cursor and Codex. Needs Python 3.11+ and ffmpeg.</p>
        </Card>
        <Card className="stack">
          <div className="kicker">Manual setup</div>
          <ButtonGroup label="Coding agent">
            {["Claude Code", "VS Code", "Cursor", "Codex"].map(name => (
              <Button variant="plain" key={name} aria-pressed={agent === name} onClick={() => setAgent(name)}>{name}</Button>
            ))}
          </ButtonGroup>
          {agent === "Claude Code" && <Block title="Claude Code" code={`claude mcp add product-film-ai --scope user -- pfa serve`} />}
          {agent === "VS Code" && <Block title="VS Code · GitHub Copilot (.vscode/mcp.json)" code={JSON.stringify({ servers: { "product-film-ai": { type: "stdio", command: "pfa", args: ["serve"] } } }, null, 2)} />}
          {agent === "Cursor" && <Block title="Cursor (~/.cursor/mcp.json)" code={JSON.stringify({ mcpServers: { "product-film-ai": { command: "pfa", args: ["serve"] } } }, null, 2)} />}
          {agent === "Codex" && <Block title="Codex (~/.codex/config.toml)" code={`[mcp_servers.product-film-ai]\ncommand = "pfa"\nargs = ["serve"]`} />}
        </Card>
        <Card className="stack">
          <div className="kicker">{local ? "Step 2" : "Step 3"}</div>
          <h3>Ask for a film</h3>
          <pre className="code">Use product-film-ai to record a launch film of the feature I just built.</pre>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Check the setup any time with <code>pfa doctor</code>. Agents can read <a href="/skill.md">/skill.md</a> and <a href="/llms.txt">/llms.txt</a>.</p>
        </Card>
      </div>
    </div>
  );
}
