import { Card, Notice } from "../ui/Surfaces";
import { DateTimePicker } from "../ui/Pickers";
import { Button, Select, TextArea } from "../ui/controls";
import { CalendarDays, PenLine } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { useState } from "react";
import { api, type Post } from "../api";
import StatusPill from "../components/StatusPill";
import { useLoad, useSession } from "../hooks";

interface Postable { films: { film: string; title: string; shareUrl: string; socialClipReady: boolean; posts: unknown[]; lines: string[] }[]; postWebhookConfigured: boolean }
const LIMIT: Record<string, number> = { x: 280, bluesky: 300, mastodon: 500, linkedin: 3000 };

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
        <Notice style={{ marginBottom: 16 }}>No post webhook yet. Add one on <a href="/brand">Brand & look</a> so scheduled posts can go out.</Notice>
      )}
      <div className="collection">
        <Card className="stack composer">
          <h3><PenLine size={18} /> Write a post</h3>
          <div className="grid2">
            <Select value={draft.film} onChange={(e) => setDraft({ ...draft, film: e.target.value })} aria-label="Film">
              <option value="">Choose a film</option>
              {postable.data?.films.map((f) => <option key={f.film} value={f.film}>{f.title}</option>)}
            </Select>
            <Select value={draft.platform} onChange={(e) => setDraft({ ...draft, platform: e.target.value })} aria-label="Platform">
              <option value="x">X</option><option value="linkedin">LinkedIn</option><option value="bluesky">Bluesky</option><option value="mastodon">Mastodon</option>
            </Select>
          </div>
          <TextArea value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} placeholder="Or ask your agent: “write launch posts for our newest films with film_plan_posts”." aria-label="Post text" />
          <div className="row"><span className="muted" style={{ fontSize: 13 }}>{draft.text.length}/{LIMIT[draft.platform]}</span><span className="spacer" />
            <Button variant="primary" disabled={!draft.film || !draft.text} onClick={save}>Save draft</Button></div>
          {error && <Notice tone="error">{error}</Notice>}
        </Card>
        <section className="stack">
          <div className="row between wrap">
            <h3><CalendarDays size={18} /> Posts</h3>
            <Button size="small" disabled={!drafts.length} onClick={scheduleAll}>Schedule all drafts with a time</Button>
          </div>
          {posts.error && <Notice role="alert" tone="error">{posts.error}</Notice>}
          {postable.error && <Notice role="alert" tone="error">{postable.error}</Notice>}
          {posts.data?.length === 0 && <Card className="empty">No posts yet.</Card>}
          {posts.data?.map((p) => (
            <Card key={p.id} className="stack">
              <div className="row wrap">
                <b>{p.film_title}</b><span className="pill">{p.platform}</span><StatusPill status={p.status} />
                {p.written_by && <span className="muted" style={{ fontSize: 12 }}>written by {p.written_by}</span>}
              </div>
              <div style={{ whiteSpace: "pre-wrap" }}>{p.text}</div>
              <div className="row wrap item-tools">
                <DateTimePicker value={p.scheduled_at} disabled={p.status === "sent"}
                  change={scheduled_at => patch(p, { scheduled_at })} />
                {p.status === "draft" && <Button size="small" disabled={!p.scheduled_at} onClick={() => patch(p, { status: "scheduled" })}>Schedule</Button>}
                {p.status === "scheduled" && <Button size="small" onClick={() => patch(p, { status: "draft" })}>Unschedule</Button>}
                <Button size="small" danger variant="ghost" onClick={async () => { await api(`posts/${p.id}`, { method: "DELETE" }); void posts.reload(); }}>Delete</Button>
              </div>
              {p.error && <Notice tone="error">{p.error}</Notice>}
            </Card>
          ))}
        </section>
      </div>
    </div>
  );
}
