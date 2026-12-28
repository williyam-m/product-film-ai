// Typed client for the product-film-ai API (session cookie + CSRF).

export type Status = "ready" | "rendering" | "failed" | "stale" | "draft" | "awaiting_publish";

export type LookSource = "you" | "app" | "website" | "default";

export interface BrandLook {
  colors: { primary: string; accent: string; background: string; text: string };
  fonts: { heading: string; body: string };
  design: { radius: number | null; heading_weight: number | null };
  sources: Record<string, LookSource>;
}

export interface Brand {
  id: number;
  name: string;
  website: string;
  logo_url: string | null;
  colors: { primary: string; accent: string; background: string; text: string };
  fonts: { heading: string; body: string };
  /** Look values set by hand ("colors.primary", "fonts.heading"…); nothing learned replaces them. */
  locked?: string[];
  /** What films are actually cut in, and where each value came from. */
  look?: BrandLook;
  style: FilmStyle;
  badge: boolean;
  repo_remotes: string[];
  notify_webhook_url: string;
  post_webhook_url: string;
  auto_refresh: "off" | "docs" | "all";
  auto_refresh_publish: boolean;
  pr_films: boolean;
  embed_key: string;
  read_status: string;
  read_error: string;
  github_webhook_secret?: string;
}

export interface SocialCut {
  format: "4:5" | "9:16" | "1:1";
  width: number;
  height: number;
  seconds: number;
  beats: string[];
  partial: boolean;
}

export interface FilmStyle {
  opening?: "title" | "result";
  pace?: "standard" | "brisk" | "guided";
  caption_mode?: "classic" | "phrase";
  progress?: boolean;
  spotlight?: boolean;
  social_format?: SocialCut["format"];
  voice: string;
  music: string;
  music_volume: number;
  burn_captions: boolean;
  show_labels?: boolean;
  zoom: string;
  zoom_strength: number;
  cursor: boolean;
  click_sounds: boolean;
  key_sounds: boolean;
  title_card: boolean;
  end_card: boolean;
  background: string;
  frame: "auto" | "browser" | "window" | "none";
  quality: string;
}

export interface Me {
  id: number;
  email: string;
  name: string;
  role: string | null;
  workspace: { id: number; name: string };
  workspaces: { id: number; name: string; role: string }[];
  brands: Brand[];
  publicUrl: string;
  /** The server runs on this machine without sign-in (PFA_LOCAL_MODE, the default). */
  localMode?: boolean;
  deviceName?: string;
}

export interface Segment {
  kind: "title" | "beat" | "end";
  out_start: number;
  out_end: number;
  beat_id: string | null;
  say: string;
  caption: string;
  chapter: string | null;
  payoff: boolean;
}

export interface Version {
  id: number;
  number: number;
  take_number: number;
  title: string;
  status: "queued" | "rendering" | "ready" | "failed";
  progress: number;
  stage: string;
  error: string;
  edits: Edits;
  style: Partial<FilmStyle>;
  duration: number;
  timeline: { identity?: ProductIdentity; social?: SocialCut; voices?: Record<string, string>; tour?: { step: number; x: number; y: number; frame: number }[]; duration?: number; segments?: Segment[]; chapters?: { start: number; end: number; title: string }[] };
  awaiting_publish: boolean;
  video_url: string | null;
  poster_url: string | null;
  captions_url: string | null;
  chapters_url: string | null;
  social_url: string | null;
  gif_url: string | null;
  created_at: string;
}

export interface FocusBox { x: number; y: number; w: number; h: number }
export interface ProductIdentity { name: string; primary: string; monochrome: boolean }
export interface BeatEdit { framing?: FocusBox | null; trim_end?: number; say?: string; caption?: string; hidden?: boolean; callout?: string; zoom?: "auto" | "off"; highlight?: boolean; chapter?: string }
export interface Action { label: string; url: string }
export interface Edits { product_name?: string; palette?: "auto" | "monochrome" | "brand"; headline?: string; payoff?: string | null; cta?: Action | null; title?: string; kicker?: string; subtitle?: string; beats?: Record<string, BeatEdit>; style?: Partial<FilmStyle>; unbooth?: string[] }

export interface TakeBeat {
  id: string;
  say: string;
  caption: string | null;
  payoff: boolean;
  chapter: string | null;
  callout: string | null;
  footage_start: number;
  footage_end: number;
  max_trim?: number;
  steps: { action: string; intent: string | null }[];
}

export interface FilmSummary {
  id: string;
  cut?: number | null;
  slug: string;
  title: string;
  kind: string;
  brand: number;
  visibility: "private" | "unlisted" | "public";
  status: Status;
  published: boolean;
  comments_open?: number;
  progress: { status: string; progress: number; stage: string; error: string } | null;
  stale: boolean;
  poster_url: string | null;
  duration: number;
  share_url: string;
  studio_url: string;
  views: number;
  updated_at: string;
  deleted_at: string | null;
}

export interface Feature { id: string; title: string; description: string; routes: string[]; source: string; external_ref: string; films: { id: string; title: string; status: Status }[]; created_at: string }

export interface Film extends FilmSummary {
  published_version: Version | null;
  latest_version: Version | null;
  latest_take: { footage_url?: string | null; product_name?: string; title: string; kicker?: string; subtitle?: string; kind: string; cta?: Action | null; id: number; number: number; footage_seconds: number; beats: TakeBeat[]; created_at: string; token_kind: string } | null;
  features: Feature[];
  docs_sections: { id: string; heading: string; page_url: string }[];
  watch_paths: string[];
  stale_reasons: { type: string; commit?: string; message?: string; path?: string; heading?: string; at?: string }[];
  embed_url: string;
  embed_html: string;
  booth: { id: number; beat_id: string; camera: boolean; url: string }[];
}

export interface Comment { id: string; version: number | null; t: number; beat_id: string; line: string; body: string; author: string; by_agent: string; sent_to_agent: boolean; resolved: boolean; replies: Comment[]; created_at: string }

export interface DocsSource { id: string; url: string; platform: string; status: string; error: string; pages_read: number; last_read_at: string | null; sections: { total: number; show_action: number; with_film: number } }

export type SectionState = "covered" | "in_progress" | "docs_changed" | "unfinished" | "no_video" | "not_needed";
export interface DocsSection {
  id: string; source: string; page_url: string; page_title: string; heading: string; anchor: string; text: string;
  shows_action: boolean; detected: boolean; overridden: boolean; state: SectionState;
  films: { id: string; title: string; slug: string }[];
}
export interface DocsTodoItem {
  kind: "retake" | "new"; title: string; page?: string; reason?: string; sections: string[];
  start: { title: string; docsSectionIds: string[]; filmId?: string };
}
export interface DocsTodo {
  sources: DocsSource[]; toRecord: DocsTodoItem[]; more: number; reading: boolean;
  counts: Record<Exclude<SectionState, "not_needed">, number>; sectionsShowingAction: number;
}

export interface Post { id: string; film: string; film_title: string; platform: string; account: string; text: string; scheduled_at: string | null; status: string; error: string; written_by: string; created_at: string; sent_at: string | null }

export interface PullRequestInfo { number?: number; title?: string; url?: string; repo?: string; mergeCommit?: string; author?: string }

export interface RecordRequest { id: string; film: string | null; film_title: string | null; features: string[]; source: "prompt" | "runner" | "auto" | "github"; pull_request: PullRequestInfo; agent: string; state: string; reason: string; note: string; check_summary: Record<string, string>; instructions: string; created_at: string; updated_at: string }

export interface Runner { id: string; name: string; agents: string[]; repos: string[]; remotes: string[]; enabled: boolean; online: boolean; last_seen: string }
export interface RunnerJob {
  id: string; runner: string; runner_name: string; agent: string; repo: string; status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | "skipped";
  step: string; error: string; film: string | null; request: string; source: RecordRequest["source"]; pull_request: PullRequestInfo;
  studio_url: string | null; share_url: string | null; log: string; created_at: string; updated_at: string; started_at: string | null; finished_at: string | null;
}

export interface Token { id: number; name: string; kind: "personal" | "capture" | "ci"; client: string; prefix: string; brand: number | null; brand_name: string | null; created_at: string; last_used_at: string | null; expires_at: string | null }

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

let csrf: string | null = null;

const WORKSPACE_KEY = "pfa.workspace";
let workspaceFallback: string | null | undefined;

/** The workspace this browser works in (sent as X-Workspace); null: the person's first. */
export function currentWorkspace(): string | null {
  if (workspaceFallback !== undefined) return workspaceFallback;
  try {
    return localStorage.getItem(WORKSPACE_KEY);
  } catch {
    return null;
  }
}

export function chooseWorkspace(id: number | null): void {
  try {
    if (id === null) localStorage.removeItem(WORKSPACE_KEY);
    else localStorage.setItem(WORKSPACE_KEY, String(id));
    workspaceFallback = undefined;
  } catch {
    workspaceFallback = id === null ? null : String(id);
  }
}

// Use a writable file where available for large courses. The fallback is a browser download.
type SavePicker = (options: { suggestedName: string }) => Promise<FileSystemFileHandle>;

export async function downloadCourse(
  url: string, filename: string, bytes: number, signal: AbortSignal, onProgress: (percent: number) => void,
) {
  const picker = (window as Window & { showSaveFilePicker?: SavePicker }).showSaveFilePicker;
  const handle = picker && bytes >= 32 * 1024 ** 2
    ? await picker.call(window, { suggestedName: filename }) : null;
  const workspace = currentWorkspace();
  const response = await fetch(url, {
    signal, credentials: "same-origin", headers: workspace ? { "X-Workspace": workspace } : {},
  });
  if (!response.ok) {
    const data = await response.json().catch(() => undefined);
    throw new ApiError(response.status, message(data, "Export failed. Recheck the course and try again."), data?.code);
  }
  if (response.status !== 200 || !response.body || !response.headers.get("Content-Type")?.startsWith("application/zip")) {
    throw new Error("The server did not return a course ZIP.");
  }
  const total = Number(response.headers.get("Content-Length"));
  let received = 0;
  let percent = -1;
  const stream = response.body.pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
    transform(chunk, controller) {
      received += chunk.byteLength;
      const next = total ? Math.min(99, Math.floor(received / total * 100)) : 0;
      if (next !== percent) onProgress(percent = next);
      controller.enqueue(chunk);
    },
    flush() {
      if (!received || (total && total !== received)) throw new Error("The download ended early. Please retry.");
    },
  }));
  if (handle) {
    await stream.pipeTo(await handle.createWritable(), { signal });
  } else {
    const file = await new Response(stream).blob();
    signal.throwIfAborted();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(file);
    a.download = filename;
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  }
}

// Direct downloads lack the X-Workspace header. Supply it when a team has been selected.
export async function downloadGuide(event: React.MouseEvent<HTMLAnchorElement>, onError: (text: string) => void) {
  const workspace = currentWorkspace();
  if (!workspace) return;
  event.preventDefault();
  const url = event.currentTarget.href;
  try {
    const res = await fetch(url, { credentials: "same-origin", headers: { "X-Workspace": workspace } });
    if (!res.ok) throw new Error();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = res.headers.get("Content-Disposition")?.match(/filename="([^"]+)"/)?.[1] ?? "guide.zip";
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  } catch { onError("Could not download the guide. Reload this cut and try again."); }
}

function cookie(name: string): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return m ? decodeURIComponent(m[1]) : null;
}

async function ensureCsrf(): Promise<string> {
  csrf = cookie("csrftoken") ?? csrf;
  if (csrf) return csrf;
  const r = await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
  csrf = (await r.json()).csrfToken as string;
  return csrf;
}

function message(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const b = body as Record<string, unknown>;
    if (typeof b.detail === "string") return b.detail;
    const parts = Object.entries(b)
      .filter(([k]) => k !== "code")
      .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(" ") : String(v)}`);
    if (parts.length) return parts.join("; ");
  }
  return fallback;
}

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown; form?: FormData; signal?: AbortSignal } = {}): Promise<T> {
  const method = opts.method ?? (opts.body || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") headers["X-CSRFToken"] = await ensureCsrf();
  const ws = currentWorkspace();
  if (ws) headers["X-Workspace"] = ws;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  const res = await fetch(`/api/v1/${path}`, { method, headers, body, credentials: "same-origin", ...(opts.signal && { signal: opts.signal }) });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : undefined; }
  catch {
    throw new ApiError(res.status, `Unexpected server response (${res.status}). Please try again.`);
  }
  if (!res.ok) throw new ApiError(res.status, message(data, res.statusText), data?.code);
  return data as T;
}

export const VOICES = [
  { id: "en-US-AndrewNeural", label: "Andrew (US, warm)" },
  { id: "en-US-AvaNeural", label: "Ava (US, bright)" },
  { id: "en-US-BrianNeural", label: "Brian (US, casual)" },
  { id: "en-US-EmmaNeural", label: "Emma (US, clear)" },
  { id: "en-GB-RyanNeural", label: "Ryan (UK)" },
  { id: "en-GB-SoniaNeural", label: "Sonia (UK)" },
  { id: "en-AU-WilliamNeural", label: "William (AU)" },
  { id: "en-IN-NeerjaNeural", label: "Neerja (IN)" },
  { id: "none", label: "No voice (step notes only)" },
];

export const MUSIC = [
  { id: "calm", label: "Calm" },
  { id: "upbeat", label: "Upbeat" },
  { id: "focus", label: "Focus" },
  { id: "none", label: "No music" },
];

export function fmtTime(s: number): string {
  const m = Math.floor(s / 60);
  const r = Math.floor(s % 60);
  return `${m}:${String(r).padStart(2, "0")}`;
}

export function ago(iso: string | null): string {
  if (!iso) return "never";
  const d = (Date.now() - new Date(iso).getTime()) / 1000;
  if (d < 60) return "just now";
  if (d < 3600) return `${Math.floor(d / 60)}m ago`;
  if (d < 86400) return `${Math.floor(d / 3600)}h ago`;
  return `${Math.floor(d / 86400)}d ago`;
}
