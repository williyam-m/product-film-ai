import "../test/dialog";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { chooseWorkspace, currentWorkspace, type Me } from "../api";
import { reply, session, WithSession } from "../test/helpers";
import Settings from "./Settings";

const FOUNDER = { id: 1, user: 10, email: "founder@acme.test", name: "Founder", role: "owner" };
const MATE = { id: 2, user: 11, email: "mate@acme.test", name: "", role: "viewer" };

function me(role: string, id = 10): Me {
  return {
    id, email: "x@acme.test", name: "", role, workspace: { id: 5, name: "Acme" },
    workspaces: [{ id: 5, name: "Acme", role }], brands: [], publicUrl: "http://pfa.test",
  };
}

type Handler = (init: RequestInit) => ReturnType<typeof reply>;

describe("Settings: the team", () => {
  const fetchMock = vi.fn();
  let members = [FOUNDER, MATE];
  const serve = (routes: Record<string, Handler>) => {
    const all: Record<string, Handler> = {
      "GET tokens": () => reply(200, []),
      "GET ci/keys": () => reply(200, []),
      "GET members": () => reply(200, members),
      ...routes,
    };
    fetchMock.mockImplementation(async (url: string, init: RequestInit) => {
      const handler = all[`${init.method} ${url.replace("/api/v1/", "")}`];
      if (!handler) throw new Error(`unexpected ${init.method} ${url}`);
      return handler(init);
    });
  };
  const roleOf = (email: string) => screen.getByLabelText(`Role of ${email}`) as HTMLSelectElement;

  beforeEach(() => {
    members = [FOUNDER, MATE];
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = "csrftoken=tok123";
  });
  afterEach(() => {
    cleanup();
    fetchMock.mockReset();
    vi.unstubAllGlobals();
    chooseWorkspace(null);
  });

  it("saves a browser nickname for the local workspace and resets to the computer name", async () => {
    serve({});
    const s = session({ me: { ...me("owner"), localMode: true, deviceName: "Personal laptop" } });
    const view = render(<WithSession value={s}><Settings /></WithSession>);
    const input = await screen.findByLabelText("Display name") as HTMLInputElement;
    expect(input.placeholder).toBe("Personal laptop");
    fireEvent.change(input, { target: { value: "  Design studio  " } });
    fireEvent.click(screen.getByText("Save name"));
    view.unmount();
    render(<WithSession value={s}><Settings /></WithSession>);
    const saved = screen.getByLabelText("Display name") as HTMLInputElement;
    expect(saved.value).toBe("Design studio");
    fireEvent.click(screen.getByText("Use computer name"));
    expect(saved.value).toBe("");
    expect(saved.placeholder).toBe("Personal laptop");
    expect(s.brand?.name).toBe("Acme");
  });

  it("lets owners change someone's role", async () => {
    serve({
      "PATCH members/2": (init) => {
        expect(JSON.parse(String(init.body))).toEqual({ role: "editor" });
        members = [FOUNDER, { ...MATE, role: "editor" }];
        return reply(200, members[1]);
      },
    });
    const s = session({ me: me("owner") });
    render(<WithSession value={s}><Settings /></WithSession>);
    fireEvent.change(await screen.findByLabelText("Role of mate@acme.test"), { target: { value: "editor" } });
    await vi.waitFor(() => expect(s.toast).toHaveBeenCalledWith("mate@acme.test is now editor"));
    await vi.waitFor(() => expect(roleOf("mate@acme.test").value).toBe("editor"));
    expect(s.refresh).not.toHaveBeenCalled(); // someone else's role: your own session is unchanged
  });

  it("says why the last owner cannot step down, and keeps the role", async () => {
    const why = "A workspace keeps at least one owner: make someone else an owner first.";
    serve({ "PATCH members/1": () => reply(400, { detail: why, code: "last_owner" }) });
    const s = session({ me: me("owner") });
    render(<WithSession value={s}><Settings /></WithSession>);
    fireEvent.change(await screen.findByLabelText("Role of founder@acme.test"), { target: { value: "viewer" } });
    await vi.waitFor(() => expect(s.toast).toHaveBeenCalledWith(why));
    expect(roleOf("founder@acme.test").value).toBe("owner");
  });

  it("removes people after asking", async () => {
    serve({
      "DELETE members/2": () => {
        members = [FOUNDER];
        return reply(204);
      },
    });
    const s = session({ me: me("owner") });
    render(<WithSession value={s}><Settings /></WithSession>);
    fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
    expect(screen.getByText(/Remove mate@acme.test from Acme/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Remove member" }));
    await vi.waitFor(() => expect(screen.queryByText("mate@acme.test")).toBeNull());
    expect(s.toast).toHaveBeenCalledWith("Removed");
  });

  it("shows others the team without the controls, and lets anyone leave", async () => {
    members = [FOUNDER, { ...MATE, role: "editor" }];
    serve({ "DELETE members/2": () => reply(204) });
    chooseWorkspace(5);
    const s = session({ me: me("editor", 11) });
    render(<WithSession value={s}><Settings /></WithSession>);
    expect(await screen.findByText("(you)")).toBeTruthy();
    expect(screen.queryByLabelText(/Role of/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Invite" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    fireEvent.click(screen.getByRole("button", { name: "Leave workspace" }));
    await vi.waitFor(() => expect(s.refresh).toHaveBeenCalled());
    expect(currentWorkspace()).toBeNull(); // back to your own workspace
  });
});
