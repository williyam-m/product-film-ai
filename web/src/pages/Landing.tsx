import { Link } from "react-router-dom";
import ExampleFilm from "../components/ExampleFilm";
import { Brandmark } from "../components/Shell";
import { useSession } from "../hooks";

const FEATURES: [string, string][] = [
  ["Coding agents", "Use the model that already knows your codebase to plan and narrate each step."],
  ["Recording review", "Inspect the take on your machine and check the script and captured text for secrets before upload."],
  ["Web, desktop and terminal", "Record Chromium, Electron or a real terminal session on your machine."],
  ["Camera and sound", "Follow clicks with a smooth cursor, camera moves, highlights and music that softens under speech."],
  ["Your brand", "Apply colours and type from the recorded app. Set your own defaults in the workspace."],
  ["Voice and captions", "Choose a narrator or read the script yourself, one line at a time."],
  ["Creative direction", "Pick a hook, preview the storyboard and choose a real result for the opening shot."],
  ["Social cuts", "Export square, feed or vertical video with captions timed to the clip."],
  ["Studio review", "Edit scripts, compare cuts and send time-stamped comments to your agent."],
  ["Languages", "Review translated titles, subtitles and guide text against the actual recording."],
  ["Learning paths", "Give viewers one link to search across lessons and pick up where they left off."],
  ["Offline training", "Export a course with step-by-step guides, captions and practice tours for offline use."],
  ["Release checks", "Find stale lessons and translation gaps in the editor or check them from the terminal."],
  ["Docs embeds", "Link to the relevant moment under a heading. Publish a new cut in place."],
  ["Launch planner", "Review social posts from your agent alongside each film’s clip and GIF."],
  ["Playback stats", "See which steps viewers reached, how many tours they finished and which actions they clicked."],
];

const COMPARE = [
  ["Narrated film", "See a workflow from start to finish", "Video, transcript and timed links"],
  ["Interactive tour", "Practise a browser or Electron workflow", "Clickable screenshots of captured controls"],
  ["Illustrated guide", "Follow instructions while working", "Checklist, printable steps and offline files"],
  ["Learning path", "Learn a product across several sessions", "Ordered films, step search and local progress"],
];

const FAQ = [
  ["Which agents can record?", "Claude Code, GitHub Copilot in VS Code, Cursor and Codex have setup commands. Other MCP clients can use the same tools. Agents with a shell can also run the pfa CLI."],
  ["What goes to the server?", "The upload includes footage, a poster and a manifest with the script, actions and recording checks. Review it locally first. The recorder does not upload your repository. Your coding agent, online narration and integrations have their own network requirements."],
  ["Can I work locally?", "Yes. Run scripts/local.sh on your machine, keep the server on loopback and open localhost:8010. Local mode has no sign-in. For a team, use authenticated self-hosting."],
  ["What happens when the product changes?", "A push to a watched file or an update to a linked docs section can flag a film for review. Your agent can record a replacement. Publishing it updates the film, guide and learning paths that reference it."],
];

export default function Landing() {
  const { me } = useSession();
  return (
    <div className="landing">
      <header className="topbar">
        <div className="inner">
          <Brandmark />
          <nav>
            <a href="#how">How it works</a>
            <a href="#features">Features</a>
            <a href="#compare">Formats</a>
            <a href="#faq">FAQ</a>
            <a href="/skill.md">For agents</a>
          </nav>
          <span className="spacer" />
          {me ? (
            <Link className="btn primary" to="/films">Open your films</Link>
          ) : (
            <>
              <Link className="btn ghost" to="/login">Sign in</Link>
              <Link className="btn primary" to="/login?signup=1">Get started</Link>
            </>
          )}
        </div>
      </header>

      <section className="hero container">
        <div className="pitch">
          <div className="kicker">Open source · Apache 2.0</div>
          <h1>Product demos that keep up with your code.</h1>
          <p className="lede">Ask your coding agent to record a walkthrough. Publish a narrated film, an interactive tour and a step-by-step guide. Keep the same links when you ship an update.</p>
          <div className="cta">
            <Link className="btn primary big" to={me ? "/films" : "/login?signup=1"}>{me ? "Open your films" : "Make a film"}</Link>
            <a className="btn big" href="https://github.com/williyam-m/product-film-ai#quick-start">Self-hosting guide ↗</a>
          </div>
          <div className="agents">Claude Code · GitHub Copilot · Cursor · Codex · MCP</div>
        </div>
        <div className="showcase">
          <div className="demo-label">Made with product-film-ai <span>48 seconds</span></div>
          <ExampleFilm />
        </div>
        <details className="example-session">
          <summary>See the recording commands</summary>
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
        </details>
      </section>

      <section className="section white" id="how">
        <div className="container">
          <div className="head">
            <div className="kicker">How it works</div>
            <h2>From a feature request to a published walkthrough</h2>
          </div>
          <div className="steps">
            <div><div className="n">1</div><h3>Describe the goal</h3><p className="muted">Ask your agent to show a real task, such as sending an invoice.</p></div>
            <div><div className="n">2</div><h3>Record locally</h3><p className="muted">The agent drives a demo instance with sample data and writes a line for each step.</p></div>
            <div><div className="n">3</div><h3>Review the take</h3><p className="muted">Check the recording before upload. Your server renders the film with voice, captions and brand styling.</p></div>
            <div><div className="n">4</div><h3>Publish and update</h3><p className="muted">Share a link, embed the film in your docs or add it to a learning path.</p></div>
          </div>
        </div>
      </section>

      <section className="section" id="features">
        <div className="container">
          <div className="head">
            <div className="kicker">Workspace features</div>
            <h2>Record, review and share with your team</h2>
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
            <div className="kicker">Before upload</div>
            <h2>Review what leaves your machine</h2>
            <p style={{ color: "#c9c5b6" }}>
              Run a read-only safety check. Record with a demo identity, then review the footage and scan results
              on your machine. The scanner checks text it can read, so inspect images and sensitive screens yourself.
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
            <div className="kicker">Formats</div>
            <h2>Choose how people learn</h2>
          </div>
          <table className="t compare">
            <thead><tr><th>Format</th><th>Viewer goal</th><th>What they get</th></tr></thead>
            <tbody>
              {COMPARE.map(([format, goal, features]) => (
                <tr key={format}><th scope="row">{format}</th><td>{goal}</td><td>{features}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="section white faq" id="faq">
        <div className="container" style={{ maxWidth: 860 }}>
          <div className="kicker">FAQ</div>
          <h2>Common questions</h2>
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
