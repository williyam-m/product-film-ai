import { Card } from "../ui/Surfaces";
import { Button, Input } from "../ui/controls";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import PageHeader from "../components/PageHeader";
import { api } from "../api";

export default function Device() {
  const [params] = useSearchParams();
  const [code, setCode] = useState(params.get("code") ?? "");
  const [state, setState] = useState<string | null>(null);
  const decide = async (decision: "approve" | "deny") => {
    try {
      const out = await api<{ status: string }>("device/approve", { body: { userCode: code, decision } });
      setState(out.status);
    } catch (e) {
      setState((e as Error).message);
    }
  };
  return (
    <div className="device">
      <PageHeader title="Sign in a machine" description={<>A terminal ran <code>pfa login</code>. Approve only if the code below matches the one it shows.</>} />
      <Card className="stack">
        <Input className="mono" style={{ fontSize: 26, letterSpacing: ".2em", textAlign: "center" }} value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} aria-label="Device code" />
        {state ? <div className={`notice ${state === "approved" ? "ok" : ""}`}>{state === "approved" ? "Approved. You can close this tab; the terminal is signed in." : state}</div> : (
          <div className="row"><Button variant="primary" onClick={() => decide("approve")}>Approve</Button><Button onClick={() => decide("deny")}>Deny</Button></div>
        )}
      </Card>
    </div>
  );
}
