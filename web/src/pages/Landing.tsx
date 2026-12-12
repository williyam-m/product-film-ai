import { Link } from "react-router-dom";
import { Brandmark } from "../components/Shell";
import { useSession } from "../hooks";

const FEATURES: [string, string][] = [
  ["Your agent, your model", "Claude Code, GitHub Copilot, Cursor, Codex or any MCP client writes the script with the LLM you already pay for."],
  ["Narrator voices", "Neural voices with per-line regeneration, or read the lines yourself in the booth."],
  ["Captions", "Timed to the voice, burned in or as WebVTT for players and docs."],
  ["Auto zoom & smooth cursor", "The camera follows every click and the cursor glides on a natural arc."],
  ["Click & key sounds", "Subtle, generated, and never off-beat."],
  ["Callouts, key caps, highlights", "Labels above what matters, ⌘K on screen, a glow on the payoff."],
  ["Chapters", "Name a chapter on any beat; players and docs embeds jump straight to it."],
  ["Title & end cards", "Your logo, colours and call to action, read from your website."],
  ["Music beds", "Generated pads that duck under the voice. No licences to track."],
  ["Web apps & terminals", "Headless Chromium at HiDPI, or a real shell in a pty for CLIs."],
  ["Secrets blocked", "Lines, steps and every word on screen are scanned before anything uploads."],
  ["Persona swap", "Your name, email and machine name become a made-up persona on screen."],
  ["Outbound guard", "Writes from the window to hosted services are blocked while filming."],
  ["Stale film alerts", "A GitHub push touching a film's code flags it; the agent checks and re-records."],
  ["Docs embeds", "Reads your docs, finds sections that need a film, embeds the newest take forever."],
  ["Launch planner", "Your agent writes the posts; a 4:5 social clip and GIF ship with every film."],
];

const COMPARE: [string, string, string][] = [
  ["Open source, self-hostable", "yes", "no"],
  ["Records with the coding agent you already use", "yes", "yes"],
  ["Script written by your own model", "yes", "yes"],
  ["Free voices, unlimited films (self-hosted)", "yes", "no"],
  ["Durable, parallel render pipeline (Temporal)", "yes", "—"],
  ["Secret scan, persona, outbound guard", "yes", "yes"],
  ["Stale-film detection from GitHub pushes", "yes", "paid plans"],
  ["Comments pinned to a moment, answered by the agent", "yes", "yes"],
  ["Runner: record from anywhere with your own agent", "yes", "Mac only"],
  ["Pasted-link unfurl + oEmbed, no key", "yes", "yes"],
  ["Post webhooks to any scheduler (Zapier, n8n, Buffer)", "yes", "X & LinkedIn"],
];

const FAQ: [string, string][] = [
  ["What is a product film?", "A short narrated video of your product in use: title card, walkthrough with cursor, zoom and captions, and an end card with your call to action. product-film-ai makes one from a single prompt to your coding agent."],
  ["Which coding agents does it work with?", "Any MCP client. `pfa install` configures Claude Code, VS Code (GitHub Copilot agent mode), Cursor and Codex automatically and prints the config for anything else."],
  ["What leaves my machine?", "The raw footage of a throwaway demo instance, a poster frame, and a manifest of the lines, steps and checks. Never your source code, .env files, cookies or network traffic. The take is scanned for secrets on your machine before it uploads, and a local review page records exactly what was sent."],
  ["Do I need an account?", "Self-host the whole stack with Docker Compose for free, or use a hosted server. Your agent can sign you up itself: it emails you a code and you read it back."],
  ["How is it rendered?", "A Temporal workflow voices each line, plans the camera and cursor, renders video chunks in parallel across workers, mixes the soundtrack and publishes. Any step can fail and retry without starting over."],
];

export default function Landing() {
  const { me } = useSession();
  return (
    <div>
      <header className="topbar">
        <div className="inner">
          <Brandmark />
          <nav>
            <a href="#how">How it works</a>
            <a href="#features">Features</a>
            <a href="#compare">Compare</a>
            <a href="#pricing">Pricing</a>
            <a href="#faq">FAQ</a>
            <a href="/skill.md">For agents</a>
          </nav>
          <span className="spacer" />
          {me ? (
            <Link className="btn primary" to="/films">Open your films</Link>
          ) : (
            <>
              <Link className="btn ghost" to="/login">Sign in</Link>
              <Link className="btn primary" to="/login?signup=1">Start free</Link>
            </>
          )}
        </div>
      </header>

      <section className="hero container">
        <div className="kicker">Open source · Apache-2.0 · Self-hostable</div>
        <h1>Launch films for every feature, recorded by your coding agent.</h1>
        <p className="lede">
          product-film-ai is the open-source agentic OS for product and feature films. Paste one prompt into Claude Code, Copilot or
          Cursor. Your agent films your app on your machine; product-film-ai voices, styles and ships it.
        </p>
        <div className="cta">
          <Link className="btn primary big" to={me ? "/films" : "/login?signup=1"}>Make your first film</Link>
          <a className="btn big" href="https://github.com/product-film-ai/product-film-ai">Star on GitHub</a>
        </div>
        <div className="agents">
          Works with <span className="chip">Claude Code</span><span className="chip">GitHub Copilot</span><span className="chip">Cursor</span>
          <span className="chip">Codex</span><span className="chip">any MCP client</span>
        </div>
        <div style={{ maxWidth: 860, margin: "44px auto 0" }}>
          <div className="terminal" aria-label="Example coding agent session">
            <div className="bar"><i /><i /><i /></div>
            <div><span className="dim">~/acme $</span> claude</div>
            <div>&gt; Use product-film-ai to make a launch film of the invoice feature I just built</div>
            <div><span className="tool">product-film-ai · film_check</span> <span className="dim">data local · keys in test mode · port 5199 free</span></div>
            <div><span className="tool">product-film-ai · film_start</span> <span className="dim">web · persona: 3 swaps · outbound guard on</span></div>
            <div><span className="tool">film_beat</span> <span className="say">"Open a new invoice and pick Northwind."</span></div>
            <div><span className="tool">film_beat</span> <span className="say">"Add a line item. The total updates as you type."</span></div>
            <div><span className="tool">film_beat</span> <span className="say">"Send it, and Northwind gets a payment link."</span> <span className="dim">payoff</span></div>
            <div><span className="tool">film_review</span> <span className="dim">3 lines · no secrets on screen · code 3f9c2a71be04</span></div>
            <div><span className="tool">film_upload</span> <span className="dim">voiced, rendered in 21s →</span> <span style={{ color: "#fff" }}>/f/ab12cd34</span></div>
          </div>
        </div>
      </section>

      <section className="section white" id="how">
        <div className="container">
          <div className="head">
            <div className="kicker">How it works</div>
            <h2>No recording. No script. No editing.</h2>
            <p className="muted">The model that wrote the feature knows it best. Let it direct the film.</p>
          </div>
          <div className="steps">
            <div><div className="n">1</div><h3>Paste the prompt</h3><p className="muted">Into Claude Code, Copilot, Cursor or Codex. Or just ask: “record a film of this feature”.</p></div>
            <div><div className="n">2</div><h3>Your agent films</h3><p className="muted">A throwaway copy of your app, one narrated beat at a time. Thinking time is cut.</p></div>
            <div><div className="n">3</div><h3>We finish it</h3><p className="muted">Voice, cursor, zoom, captions, music, cards and your brand. Rendered on Temporal.</p></div>
            <div><div className="n">4</div><h3>Launch it</h3><p className="muted">Share links, docs embeds, social clips and posts your agent drafts for you.</p></div>
          </div>
        </div>
      </section>

      <section className="section" id="features">
        <div className="container">
          <div className="head">
            <div className="kicker">Everything a launch film needs</div>
            <h2>From commit to launch post, in one loop.</h2>
          </div>
          <div className="features">
            {FEATURES.map(([t, d]) => (
              <div key={t}><b>{t}</b><p>{d}</p></div>
            ))}
          </div>
        </div>
      </section>

      <section className="section ink">
        <div className="container grid2" style={{ alignItems: "center", gap: 40 }}>
          <div>
            <div className="kicker">Safe by default</div>
            <h2>Records on your machine. Your code never leaves.</h2>
            <p style={{ color: "#c9c5b6" }}>
              A read-only safety check before anything starts. A second app instance with made-up data. A persona instead of your name.
              Outbound writes blocked. Every line and every word on screen scanned for secrets before upload. A local review page as the
              record of what was sent.
            </p>
          </div>
          <div className="terminal" style={{ background: "#0f0e0a" }}>
            <div>[ok   ] Repo     <span className="dim">branch main · clean</span></div>
            <div>[ok   ] Data     <span className="dim">sqlite:///tmp/acme_demo.db · on this machine</span></div>
            <div>[check] Server keys <span className="dim">STRIPE_SECRET_KEY in .env (test mode)</span></div>
            <div>[ok   ] Ports    <span className="dim">dev :3000 left alone · demo :5199</span></div>
            <div>[ok   ] Tools    <span className="dim">ffmpeg · chromium</span></div>
            <div style={{ marginTop: 8 }}><span className="tool">Secret scan</span> <span className="say">no secrets or env values on screen</span></div>
          </div>
        </div>
      </section>

      <section className="section white" id="compare">
        <div className="container">
          <div className="head">
            <div className="kicker">Compared</div>
            <h2>Everything you liked about hosted demo tools, open.</h2>
          </div>
          <table className="t compare">
            <thead><tr><th /><th>product-film-ai</th><th>Hosted demo-video SaaS</th></tr></thead>
            <tbody>
              {COMPARE.map(([f, a, b]) => (
                <tr key={f}><td>{f}</td><td className={a === "yes" ? "yes" : ""}>{a === "yes" ? "✓" : a}</td><td className={b === "no" ? "no" : ""}>{b === "yes" ? "✓" : b === "no" ? "✗" : b}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section" id="pricing">
        <div className="container">
          <div className="head">
            <div className="kicker">Pricing</div>
            <h2>Free forever when you host it.</h2>
          </div>
          <div className="pricing">
            <div className="card">
              <h3>Self-hosted</h3>
              <div className="price">$0</div>
              <ul><li>Unlimited films and re-records</li><li>Every feature, no badge required</li><li>docker compose up</li></ul>
              <a className="btn dark" href="https://github.com/product-film-ai/product-film-ai">Get the code</a>
            </div>
            <div className="card" style={{ borderColor: "var(--orange)" }}>
              <h3>Cloud</h3>
              <div className="price">$19<span className="muted" style={{ fontSize: 16 }}>/mo</span></div>
              <ul><li>We run Temporal, workers and storage</li><li>Premium neural voices</li><li>Stale-film alerts and runners</li></ul>
              <Link className="btn primary" to="/login?signup=1">Start free</Link>
            </div>
            <div className="card">
              <h3>Enterprise</h3>
              <div className="price">Talk to us</div>
              <ul><li>SSO, audit log, private render fleet</li><li>Embed the studio in your product</li><li>Support SLA</li></ul>
              <a className="btn" href="mailto:hello@product-film-ai.dev">Contact</a>
            </div>
          </div>
        </div>
      </section>

      <section className="section white faq" id="faq">
        <div className="container" style={{ maxWidth: 860 }}>
          <div className="kicker">FAQ</div>
          <h2>The usual questions.</h2>
          {FAQ.map(([q, a]) => (
            <details key={q}><summary>{q}</summary><p>{a}</p></details>
          ))}
        </div>
      </section>

      <footer className="site">
        <div className="container row between wrap">
          <div>
            <div className="tag">Make something people want. Then show them.</div>
            <div>product-film-ai · open source · <a href="/llms.txt">llms.txt</a> · <a href="/skill.md">skill.md</a></div>
          </div>
          <Link className="btn primary" to={me ? "/films" : "/login?signup=1"}>Make a film</Link>
        </div>
      </footer>
    </div>
  );
}
