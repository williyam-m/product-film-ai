const LABELS: Record<string, string> = {
  ready: "Ready",
  rendering: "Rendering",
  queued: "Queued",
  failed: "Failed",
  stale: "Out of date",
  draft: "Draft",
  awaiting_publish: "Waiting to publish",
  sent: "Sent",
  scheduled: "Scheduled",
  continuing: "Recording",
  waiting: "Waiting for you",
  blocked: "Stuck",
  done: "Done",
};

export default function StatusPill({ status }: { status: string }) {
  const cls = status === "scheduled" ? "rendering" : status === "sent" || status === "done" || status === "continuing" ? "ready" : status === "waiting" ? "stale" : status === "blocked" ? "failed" : status;
  return (
    <span className={`pill ${cls}`}>
      <span className="dot" />
      {LABELS[status] ?? status}
    </span>
  );
}
