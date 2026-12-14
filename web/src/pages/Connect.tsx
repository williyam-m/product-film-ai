import { useState } from "react";
import { api } from "../api";
import { copy, useSession } from "../hooks";

export default function Connect() {
  const { toast, brand, me } = useSession();
  const [token, setToken] = useState<string | null>(null);
  const origin = me?.publicUrl ?? location.origin;
    const local = Boolean(me?.localMode);
  const mint = async () => {
    const out = await api<{ token: string }>("tokens", { body: { name: "pfa install", client: "web", brand: brand?.id } });
    setToken(out.token);
  };
    const install = local
        ? `curl -fsSL ${origin}/install.sh | bash`
        : `curl -fsSL ${origin}/install.sh | PFA_TOKEN=${token ?? "<token>"} bash`;
  const Block = ({ title, code }: { title: string; code: string }) => (
    <div className="stack" style={{ gap: 6 }}>
      <div className="row"><b>{title}</b><span className="spacer" /><button className="btn small" onClick={async () => { await copy(code); toast("Copied"); }}>Copy</button></div>
      <pre className="code">{code}</pre>
    </div>
  );
  return (
    <div>
      <div className="page-head">
        <div><h1>Connect your coding agent</h1><p>product-film-ai runs as an MCP server on your machine. Your agent's own model writes and directs the film; nothing else to pay for.</p></div>
      </div>
      <div className="stack" style={{ maxWidth: 860 }}>
        {!local && <div className="card stack">
          <div className="kicker">Step 1</div>
          <h3>Make a token</h3>
          {token ? <div className="notice ok">Your token (shown once): <b className="mono">{token}</b></div> : <div><button className="btn primary" onClick={mint}>Make a token for this machine</button></div>}
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Or run <code>pfa login</code> and approve the code in this browser.</p>
        </div>}
        <div className="card stack">
          <div className="kicker">{local ? "Step 1" : "Step 2"}</div>
          <Block title="Install and configure every agent it finds" code={install} />
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Installs the <code>pfa</code> CLI and MCP server (the build that matches this server) and Chromium, then adds the <code>product-film-ai</code> server to Claude Code, VS Code (GitHub Copilot), Cursor and Codex. Needs Python 3.11+ and ffmpeg.</p>
        </div>
        <div className="card stack">
          <div className="kicker">Or by hand</div>
          <Block title="Claude Code" code={`claude mcp add product-film-ai --scope user -- pfa serve`} />
          <Block title="VS Code · GitHub Copilot (.vscode/mcp.json)" code={JSON.stringify({ servers: { "product-film-ai": { type: "stdio", command: "pfa", args: ["serve"] } } }, null, 2)} />
          <Block title="Cursor (~/.cursor/mcp.json)" code={JSON.stringify({ mcpServers: { "product-film-ai": { command: "pfa", args: ["serve"] } } }, null, 2)} />
          <Block title="Codex (~/.codex/config.toml)" code={`[mcp_servers.product-film-ai]\ncommand = "pfa"\nargs = ["serve"]`} />
        </div>
        <div className="card stack">
                    <div className="kicker">{local ? "Step 2" : "Step 3"}</div>
          <h3>Ask for a film</h3>
          <pre className="code">Use product-film-ai to record a launch film of the feature I just built.</pre>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>Check the setup any time with <code>pfa doctor</code>. Agents can read <a href="/skill.md">/skill.md</a> and <a href="/llms.txt">/llms.txt</a>.</p>
        </div>
      </div>
    </div>
  );
}
