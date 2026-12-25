import { ButtonGroup } from "../ui/Surfaces";
import { Button, Disclosure } from "../ui/controls";
import { Link } from "react-router-dom";
import ExampleFilm from "../components/ExampleFilm";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUpRight, AudioLines, BookOpen, Check, Clapperboard, FileText, MousePointerClick, Play } from "lucide-react";
import Navigation, { Brandmark } from "../components/Navigation";
import "./landing.css";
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

const STEPS = [
  ["Describe the goal", "Ask your coding agent to show a task, such as sending an invoice."],
  ["Record locally", "Your agent drives a demo with sample data and writes a line of narration for each step."],
  ["Review the take", "Check the recording on your machine before upload. In Studio, refine the voice, captions and camera."],
  ["Publish and update", "Share the film, add it to a learning path or embed it in your docs. Future cuts keep the same link."],
];

const LINKS = [["how", "How it works"], ["features", "Features"], ["compare", "Formats"], ["faq", "FAQ"]];

function Walkthrough() {
  const [step, setStep] = useState(0);
  return <div className="walkthrough" data-step={step}>
    <div className="step-demo">
      <img key={step} src={`/example/steps/${step + 1}.jpg`} loading="lazy" alt={`Acme Invoices demo, step ${step + 1}`} />
    </div>
    <div className="steps">
      {STEPS.map(([title, description], i) => <div key={title}>
        <Button variant="plain" aria-expanded={i === step} aria-controls={`step-${i}`} onClick={() => setStep(i)}>
          <span>0{i + 1}</span>{title}
        </Button>
        <p hidden={step !== i} id={`step-${i}`}>{description}</p>
      </div>)}
    </div>
  </div>;
}

function Showcase() {
  return <div className="showcase">
    <div className="wing script-wing" aria-hidden="true">
      <div><strong><FileText /> Script <Check /></strong>
        <small>Scene 03</small>Add a line item. The total updates as you type.
      </div>
      <div><strong><AudioLines /> Voiceover</strong><div className="wave">
        {Array.from({ length: 36 }, (_, i) => <i key={i} style={{ height: 8 + (Math.sin(i * 3.8) + 1) * 15, animationDelay: i * -.15 + "s" }} />)}
      </div></div>
    </div>
    <ExampleFilm />
    <div className="wing guide-wing" aria-hidden="true">
      <div><strong><BookOpen /> Illustrated guide <Check /></strong>
        <img src="/example/steps/4.jpg" alt="" />
        <small>Step 04</small>Share the payment link
      </div>
      <div><strong><MousePointerClick /> Interactive tour <Check /></strong></div>
    </div>
  </div>;
}

function Capabilities() {
  const [group, setGroup] = useState(0);
  return <section className="features section container" id="features">
    <div className="kicker">Workspace features</div>
    <h2>From the first take to the next release</h2>
    <ButtonGroup label="Workspace features">
      {["Record", "Direct", "Teach", "Launch"].map((label, i) =>
        <Button variant="plain" key={label} aria-pressed={group === i} onClick={() => setGroup(i)}>{label}</Button>)}
    </ButtonGroup>
    <div className="feature-grid" key={group}>
      {FEATURES.slice(group * 4, group * 4 + 4).map(([title, text], i) =>
        <div key={title}><span>0{i + 1}</span><h3>{title}</h3><p>{text}</p></div>)}
    </div>
  </section>;
}

export default function Landing() {
  const { me } = useSession();
  const page = useRef<HTMLDivElement>(null);
  // Match the floating bar to the section behind its midpoint.
  useEffect(() => {
    const root = page.current!;
    const sections = root.querySelectorAll(".ink");
    const update = () => {
      const dark = Array.from(sections).some(section => {
        const { top, bottom } = section.getBoundingClientRect();
        return top <= 44 && bottom >= 44;
      });
      root.classList.toggle("dark-nav", dark);
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);
  const start = me ? "/films" : "/login?signup=1";
  const links = LINKS.map(([id, title]) => <a key={id} href={"#" + id}>{title}</a>);
  return (
    <div className="landing" ref={page}>
      <Navigation actions={<div className="auth-links">
        {!me && <Link className="btn ghost" to="/login">Sign in</Link>}
        <Link className="btn primary" to={start}>{me ? "Open films" : "Get started"}<ArrowRight size={16} /></Link>
      </div>}>
        {links}
        <a href="/skill.md">For agents</a>
      </Navigation>
      <main>
        <section className="hero">
          <div className="pitch container">
            <div className="kicker"><Clapperboard size={16} /> Open source · Apache 2.0</div>
            <h1>Product demos that<br /> keep up with your code.</h1>
            <p>Ask your coding agent to record a walkthrough. Turn one take into a narrated film, an interactive tour and a step-by-step guide.</p>
            <div className="cta">
              <Link className="btn primary big" to={start}>{me ? "Open your films" : "Make a film"} <ArrowRight size={18} /></Link>
              <a className="btn big" href="https://github.com/williyam-m/product-film-ai#quick-start">Self-hosting guide <ArrowUpRight size={17} /></a>
            </div>
          </div>
          <Showcase />
          <div className="agents container">
            {["Claude Code", "GitHub Copilot", "Cursor", "Codex", "MCP"].map(name => <span key={name}>{name}</span>)}
          </div>
        </section>
        <section id="how" className="section ink">
          <div className="container">
            <div className="kicker">How it works</div>
            <h2>From a feature request to a published walkthrough</h2>
            <Walkthrough />
            <Disclosure className="example-session" heading="See the recording commands">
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
            </Disclosure>
            <div className="safety">
              <div>
                <div className="kicker">Before upload</div>
                <h2>Review what leaves your machine</h2>
                <p>Run a read-only safety check. Record with a demo identity, then review the footage and scan results on your machine. Inspect images and sensitive screens yourself. The scanner can only check text it can read.</p>
              </div>
              <div className="terminal">
                <div>[ok] Repo <span className="dim">main · clean</span></div>
                <div>[ok] Data <span className="dim">demo database · local</span></div>
                <div>[ok] Ports <span className="dim">dev server left alone</span></div>
                <div>[ok] Tools <span className="dim">ffmpeg · chromium</span></div>
                <div><span className="tool">Secret scan</span> <span className="say">No secrets found in reviewed text.</span></div>
              </div>
            </div>
          </div>
        </section>
        <Capabilities />
        <section className="section formats" id="compare">
          <div className="container">
            <div className="kicker">Formats</div>
            <h2>Choose how people learn</h2>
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
        <section className="section faq container" id="faq">
          <div className="kicker">FAQ</div>
          <h2>Common questions</h2>
          {FAQ.map(([q, a]) => (
            <Disclosure key={q} heading={q}><p>{a}</p></Disclosure>
          ))}
        </section>
      </main>
      <footer className="ink site">
        <div className="container">
          <Brandmark />
          <nav>{links}<a href="/llms.txt">llms.txt</a><a href="/skill.md">skill.md</a></nav>
          <Link className="btn big" to={start}>{me ? "Open your films" : "Make a film"} <Play size={15} /></Link>
        </div>
        <div aria-hidden="true">product-film-ai.</div>
      </footer>
    </div>
  );
}
