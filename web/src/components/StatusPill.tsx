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
  // Record requests (what the agent told its person)
  continuing: "Recording",
  waiting: "Waiting for you",
  blocked: "Stuck",
  done: "Done",
  // Runner jobs
  running: "Recording",
  succeeded: "Film uploaded",
  skipped: "Skipped",
  cancelled: "Stopped",
  // Runners
  online: "Online",
  offline: "Offline",
  disabled: "Paused",
};

const CLASSES: Record<string, string> = {
  scheduled: "rendering",
  running: "rendering",
  continuing: "ready",
  sent: "ready",
  done: "ready",
  succeeded: "ready",
  online: "ready",
  waiting: "stale",
  disabled: "stale",
  blocked: "failed",
  offline: "failed",
  skipped: "draft",
  cancelled: "draft",
};

export default function StatusPill({ status }: { status: string }) {
  return (
    <span className={`pill ${CLASSES[status] ?? status}`}>
      <span className="dot" />
      {LABELS[status] ?? status}
    </span>
  );
}
