import { Notice } from "../ui/Surfaces";
import { Button } from "../ui/controls";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import AuthPanel from "../components/AuthPanel";

export default function AgentApprove() {
  const [params] = useSearchParams();
  const r = params.get("r") ?? "";
  const t = params.get("t") ?? "";
  const [info, setInfo] = useState<{ email: string; client: string; status: string } | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ email: string; client: string; status: string }>(`agent/approve?r=${encodeURIComponent(r)}&t=${encodeURIComponent(t)}`)
      .then(setInfo)
      .catch((e) => setError((e as Error).message));
  }, [r, t]);

  const decide = async (decision: "approve" | "deny") => {
    try {
      const out = await api<{ status: string }>("agent/approve", { body: { r, t, decision } });
      setResult(out.status);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <AuthPanel title="Approve your coding agent">
      {error && <Notice tone="error">{error}</Notice>}
      {info && !result && info.status === "pending" && (
        <>
          <p><b>{info.client || "A coding agent"}</b> asked to sign <b>{info.email}</b> up for product-film-ai and get a key to record films.</p>
          <div className="row"><Button variant="primary" onClick={() => decide("approve")}>Approve</Button><Button onClick={() => decide("deny")}>Deny</Button></div>
        </>
      )}
      {info && !result && info.status !== "pending" && <Notice>This request is {info.status}.</Notice>}
      {result && <div className={`notice ${result === "approved" ? "ok" : ""}`}>{result === "approved" ? "Approved. Your agent picks up the key in a few seconds." : "Denied. Your agent was told to stop."}</div>}
    </AuthPanel>
  );
}
