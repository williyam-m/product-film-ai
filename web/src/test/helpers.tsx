import type { ReactNode } from "react";
import { vi } from "vitest";
import type { Brand } from "../api";
import { SessionContext, type Session } from "../hooks";

/** A fetch Response stand-in: what api() reads (status, ok, statusText, text). */
export function reply(status: number, body?: unknown) {
  return {
    status,
    ok: status >= 200 && status < 300,
    statusText: status === 404 ? "Not Found" : "",
    text: async () => (body === undefined ? "" : JSON.stringify(body)),
  };
}

/** The session a signed-in page sees, with spies for refresh and toast. */
export function session(over: Partial<Session> = {}): Session {
  return {
    me: null,
    brand: { id: 3, name: "Acme" } as Brand,
    setBrandId: vi.fn(),
    refresh: vi.fn(async () => {}),
    toast: vi.fn(),
    ...over,
  };
}

export function WithSession({ value, children }: { value: Session; children: ReactNode }) {
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

/** The JSON body of the n-th fetch call. */
export function sentBody(fetchMock: ReturnType<typeof vi.fn>, n = 0): unknown {
  const init = fetchMock.mock.calls[n][1] as RequestInit;
  return JSON.parse(String(init.body));
}
