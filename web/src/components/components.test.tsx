import "../test/dialog";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { chooseWorkspace, currentWorkspace, type Me } from "../api";
import { reply, sentBody, session, WithSession } from "../test/helpers";
import FrameSelect from "./FrameSelect";
import RecordDialog from "./RecordDialog";
import Shell from "./Shell";
import StatusPill from "./StatusPill";

afterEach(cleanup);

describe("StatusPill", () => {
  it.each([
    ["awaiting_publish", "Waiting to publish", "pill awaiting_publish"],
    ["running", "Recording", "pill rendering"],
    ["blocked", "Stuck", "pill failed"],
    ["skipped", "Skipped", "pill draft"],
    ["something_new", "something_new", "pill something_new"],
  ])("%s reads %s", (status, label, cls) => {
    const { container } = render(<StatusPill status={status} />);
    expect(container.textContent).toBe(label);
    expect(container.firstElementChild?.className).toBe(cls);
  });
});

describe("FrameSelect", () => {
  const options = () => screen.getAllByRole("option").map((o) => (o as HTMLOptionElement).value);

  it("offers a browser frame only where it fits", () => {
    render(<FrameSelect value="auto" kind="terminal" onChange={() => {}} />);
    expect(options()).toEqual(["auto", "window", "none"]);
    expect(screen.getByRole("option", { name: "As recorded (terminal)" })).toBeTruthy();
    cleanup();
    render(<FrameSelect value={undefined} onChange={() => {}} />);
    expect(options()).toEqual(["auto", "browser", "window", "none"]);
    expect(screen.getByRole("option", { name: "Browser with address bar (web films)" })).toBeTruthy();
  });

  it("reports the choice", () => {
    const onChange = vi.fn();
    render(<FrameSelect value="auto" kind="web" onChange={onChange} />);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "none" } });
    expect(onChange).toHaveBeenCalledWith("none");
  });
});

describe("RecordDialog", () => {
  const fetchMock = vi.fn();
  const writeText = vi.fn(async () => {});
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    document.cookie = "csrftoken=tok123";
  });
  afterEach(() => {
    fetchMock.mockReset();
    writeText.mockClear();
    vi.unstubAllGlobals();
  });

  it("makes a prompt for the coding agent and copies it as a command", async () => {
    const s = session();
    const prompt = "Use product-film-ai to record a narrated product film of it's invoices.";
    fetchMock.mockResolvedValueOnce(reply(201, { prompt, requestId: "req_abc", token: "pfa_x", install: "curl" }));
    render(<WithSession value={s}><RecordDialog onClose={() => {}} featureIds={["feat_1"]} title="Send an invoice" /></WithSession>);
    expect(screen.getByRole("heading", { name: "Film “Send an invoice”" })).toBeTruthy();

    fireEvent.change(screen.getByPlaceholderText(/Sign in as/), { target: { value: "Keep it short." } });
    fireEvent.click(screen.getByRole("button", { name: "Make the prompt" }));
    expect((await screen.findByTestId("prompt")).textContent).toBe(prompt);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/record/prompt");
    expect(sentBody(fetchMock)).toEqual({
      brand: 3, featureIds: ["feat_1"], docsSectionIds: [], instructions: "Keep it short.", ownLogin: false, mode: "film",
    });
    expect(screen.getByText(/includes a 14-day token scoped to this brand/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Claude Code" }));
    expect(await screen.findByText("Copied for Claude Code")).toBeTruthy();
    // Shell-quoted so the prompt survives as one argument, apostrophes and all.
    expect(writeText).toHaveBeenCalledWith(`claude 'Use product-film-ai to record a narrated product film of it'\\''s invoices.'`);
    fireEvent.click(screen.getByRole("button", { name: "GitHub Copilot (VS Code)" }));
    await vi.waitFor(() => expect(writeText).toHaveBeenLastCalledWith(prompt));
  });

  it("shows why a prompt could not be made", async () => {
    fetchMock.mockResolvedValueOnce(reply(403, { detail: "Your role cannot publish films (owner or editor needed).", code: "permission_denied" }));
    render(<WithSession value={session()}><RecordDialog onClose={() => {}} mode="docs" /></WithSession>);
    expect(screen.getByRole("heading", { name: "The films your docs need" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Make the prompt" }));
    expect((await screen.findByText(/owner or editor needed/)).className).toBe("notice err");
  });

  it("closes on Escape and on the backdrop, not on the dialog", () => {
    const onClose = vi.fn();
    render(<WithSession value={session()}><RecordDialog onClose={onClose} /></WithSession>);
    fireEvent.click(screen.getByRole("heading"));
    expect(onClose).not.toHaveBeenCalled();
    fireEvent(screen.getByRole("dialog"), new Event("cancel"));
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("dialog"));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});

describe("Shell", () => {
  const me = (workspaces: Me["workspaces"]): Me => ({
    id: 1, email: "pat@acme.test", name: "Pat", role: workspaces[0].role, workspace: { id: workspaces[0].id, name: workspaces[0].name },
    workspaces, brands: [], publicUrl: "",
  });
  const shell = (s: ReturnType<typeof session>) =>
    render(<WithSession value={s}><MemoryRouter><Shell><p>page</p></Shell></MemoryRouter></WithSession>);
  afterEach(() => chooseWorkspace(null));

  it("switches workspaces when you are in more than one", async () => {
    const s = session({ me: me([{ id: 5, name: "Acme", role: "owner" }, { id: 9, name: "Globex", role: "viewer" }]) });
    shell(s);
    fireEvent.change(screen.getByLabelText("Workspace"), { target: { value: "9" } });
    await vi.waitFor(() => expect(s.refresh).toHaveBeenCalled());
    expect(currentWorkspace()).toBe("9");
  });

  it("exposes the workspace tools and returns focus on Escape", () => {
    shell(session({ me: me([{ id: 5, name: "Acme", role: "owner" }]) }));
    const toggle = screen.getByRole("button", { name: "Toggle navigation" });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    expect(screen.getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/settings");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(document.activeElement).toBe(toggle);
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(toggle);
    fireEvent.pointerDown(screen.getByRole("main"));
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
  });

  it("has no switcher with one workspace", () => {
    shell(session({ me: me([{ id: 5, name: "Acme", role: "owner" }]) }));
    expect(screen.queryByLabelText("Workspace")).toBeNull();
  });
});
