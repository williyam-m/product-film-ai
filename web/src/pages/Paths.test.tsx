import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { Me } from "../api";
import { reply, session, WithSession } from "../test/helpers";
import Paths from "./Paths";

const films = ["Find customers", "Send invoice"].map((title, index) => ({
  id: "film_" + index, title, duration: 12, visibility: "unlisted", stale: false, poster_url: null,
}));
const path = { title: "Get started", id: "path_1", revision: 1, description: "", films, brand: 3, updated_at: new Date().toISOString(), changed: true };

function show(location: string, role = "editor", write = vi.fn((_body: object) => reply(201, path))) {
  document.cookie = "csrftoken=test";
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    if (init.body) return write(JSON.parse(String(init.body)));
    if (url.includes("/check?")) return reply(200, { ready: true, revision: 1, languages: {}, lessons: [] });
    if (url.includes("/films?")) return reply(200, { items: films, page: 1, limit: 8, total: 2 });
    return reply(200, path);
  });
  vi.stubGlobal("fetch", fetch);
  const sess = session({ me: { role, id: 1 } as Me });
  const view = render(<WithSession value={sess}><MemoryRouter initialEntries={[location]}>
    <Routes><Route path="/paths/:pathId" element={<Paths />} /></Routes>
  </MemoryRouter></WithSession>);
  return { fetch, write, view };
}

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

it("recovers the ordered draft in this tab and saves IDs only", async () => {
  const { view } = show("/paths/new");
  fireEvent.change(screen.getByLabelText("Path title"), { target: { value: "Get started" } });
  fireEvent.click(await screen.findByLabelText("Add Send invoice"));
  fireEvent.click(screen.getByLabelText("Add Find customers"));
  fireEvent.click(screen.getByLabelText("Move Find customers up"));
  expect((screen.getByLabelText("Added Find customers") as HTMLButtonElement).disabled).toBe(true);
  view.unmount();
  const { fetch, write } = show("/paths/new");
  expect((screen.getByLabelText("Path title") as HTMLInputElement).value).toBe("Get started");
  expect(screen.getAllByRole("link").slice(-2).map(el => el.textContent)).toEqual(films.map(f => f.title));
  expect(fetch.mock.calls[0][0]).toContain("shareable=1");
  fireEvent.click(screen.getByText("Save draft"));
  await waitFor(() => expect(write).toHaveBeenCalledWith({
    title: "Get started", description: "", brand: 3, films: ["film_0", "film_1"], action: "save",
  }));
  expect(await screen.findByText("Publish path")).toBeTruthy();
  expect(sessionStorage.length).toBe(0);
});

it("requires confirmation and keeps local edits after a concurrent write", async () => {
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
  vi.stubGlobal("confirm", confirm);
  const { write } = show("/paths/path_1", "owner", vi.fn(() => reply(409, { detail: "Another edit", code: "path_changed" })));
  const title = await screen.findByLabelText("Path title") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "New wording" } });
  fireEvent.click(screen.getByText("Publish path"));
  expect(write).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Publish path"));
  expect(await screen.findByText("Reload saved path")).toBeTruthy();
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ action: "publish", revision: 1 }));
  expect(title.value).toBe("New wording");
});

it("hides the editor, picker and publishing controls for viewers", async () => {
  const { fetch } = show("/paths/path_1", "viewer");
  expect(await screen.findByText("Lesson order")).toBeTruthy();
  expect(screen.queryByText("Publish path")).toBeNull();
  expect(screen.queryByText("Add films")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
});
