import { CalendarDays, PenLine } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { useState } from "react";
import { api, type Post } from "../api";
import StatusPill from "../components/StatusPill";
import { useLoad, useSession } from "../hooks";

interface Postable { films: { film: string; title: string; shareUrl: string; socialClipReady: boolean; posts: unknown[]; lines: string[] }[]; postWebhookConfigured: boolean }
const LIMIT: Record<string, number> = { x: 280, bluesky: 300, mastodon: 500, linkedin: 3000 };

function localInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export default function Planner() {
  const { brand, toast } = useSession();
  const posts = useLoad<Post[]>("posts");
  const postable = useLoad<Postable>(brand ? `posts/postable?brandId=${brand.id}` : null);
  const [draft, setDraft] = useState({ film: "", platform: "x", text: "" });
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setError(null);
    try {
      await api("posts", { body: { posts: [draft] } });
      setDraft({ ...draft, text: "" });
      void posts.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const patch = async (p: Post, body: Partial<Post>) => {
    try {
      await api(`posts/${p.id}`, { method: "PATCH", body });
      void posts.reload();
    } catch (e) {
      toast((e as Error).message);
    }
  };
  const drafts = (posts.data ?? []).filter(p => p.status === "draft" && p.scheduled_at);
  const scheduleAll = async () => {
    for (const p of drafts) await patch(p, { status: "scheduled" });
    toast(`${drafts.length} post(s) scheduled`);
  };

  return (
    <div>
      <PageHeader title="Launch planner" description="Write posts or review your agent’s drafts. Your webhook sends each post with its film’s social clip." />
      {postable.data && !postable.data.postWebhookConfigured && (
        <div className="notice" style={{ marginBottom: 16 }}>No post webhook yet. Add one on <a href="/brand">Brand & look</a> so scheduled posts can go out.</div>
      )}
      <div className="collection">
        <div className="card stack composer">
          <h3><PenLine size={18} /> Write a post</h3>
          <div className="grid2">
            <select className="select" value={draft.film} onChange={(e) => setDraft({ ...draft, film: e.target.value })} aria-label="Film">
              <option value="">Choose a film</option>
              {postable.data?.films.map((f) => <option key={f.film} value={f.film}>{f.title}</option>)}
            </select>
            <select className="select" value={draft.platform} onChange={(e) => setDraft({ ...draft, platform: e.target.value })} aria-label="Platform">
              <option value="x">X</option><option value="linkedin">LinkedIn</option><option value="bluesky">Bluesky</option><option value="mastodon">Mastodon</option>
            </select>
          </div>
          <textarea className="textarea" value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} placeholder="Or ask your agent: “write launch posts for our newest films with film_plan_posts”." aria-label="Post text" />
          <div className="row"><span className="muted" style={{ fontSize: 13 }}>{draft.text.length}/{LIMIT[draft.platform]}</span><span className="spacer" />
            <button className="btn primary" disabled={!draft.film || !draft.text} onClick={save}>Save draft</button></div>
          {error && <div className="notice err">{error}</div>}
        </div>
        <section className="stack">
          <div className="row between wrap">
            <h3><CalendarDays size={18} /> Posts</h3>
            <button className="btn small" disabled={!drafts.length} onClick={scheduleAll}>Schedule all drafts with a time</button>
          </div>
          {posts.error && <div role="alert" className="notice err">{posts.error}</div>}
          {postable.error && <div role="alert" className="notice err">{postable.error}</div>}
          {posts.data?.length === 0 && <div className="card empty">No posts yet.</div>}
          {posts.data?.map((p) => (
            <div key={p.id} className="card stack">
              <div className="row wrap">
                <b>{p.film_title}</b><span className="pill">{p.platform}</span><StatusPill status={p.status} />
                {p.written_by && <span className="muted" style={{ fontSize: 12 }}>written by {p.written_by}</span>}
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{p.text}</div>
              <div className="row wrap item-tools">
                <input className="input" style={{ width: 210 }} type="datetime-local" value={localInput(p.scheduled_at)} disabled={p.status === "sent"}
                  onChange={(e) => patch(p, { scheduled_at: e.target.value ? new Date(e.target.value).toISOString() : null })} aria-label="When" />
                {p.status === "draft" && <button className="btn small" disabled={!p.scheduled_at} onClick={() => patch(p, { status: "scheduled" })}>Schedule</button>}
                {p.status === "scheduled" && <button className="btn small" onClick={() => patch(p, { status: "draft" })}>Unschedule</button>}
                <button className="btn small danger ghost" onClick={async () => { await api(`posts/${p.id}`, { method: "DELETE" }); void posts.reload(); }}>Delete</button>
              </div>
              {p.error && <div className="notice err">{p.error}</div>}
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}
