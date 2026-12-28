import "../test/dialog";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { Me } from "../api";
import { reply, session, WithSession } from "../test/helpers";
import Paths from "./Paths";

const films = ["Find customers", "Send invoice"].map((title, index) => ({
  id: "film_" + index, cut: index + 7, title, duration: 12, visibility: "unlisted", stale: false, poster_url: null,
}));
const path = { title: "Get started", id: "path_1", revision: 1, description: "", films, brand: 3, updated_at: new Date().toISOString(), changed: true };

function show(location: string, role = "editor", write = vi.fn((_body: object) => reply(201, path)), live = false) {
  document.cookie = "csrftoken=test";
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    if (init.body) return write(JSON.parse(String(init.body)));
    if (url.includes("/check?")) return reply(200, { ready: true, revision: 1, languages: { es: "Spanish" }, lessons: [],
      release: url.includes("lang=es") ? "translated" : "original", video_bytes: 100, export_limit: 200 });
    if (url.includes("/films?")) return reply(200, { items: films, page: 1, limit: 8, total: 2 });
    if (live) return reply(200, { ...path, url: "/learn/path_1", embed_html: "<iframe>", hidden: 0, published: path, stats: { play: 9 },
      activity: [{ ...films[0], stats: { play: 4, complete: 3, tour: 5, tour_end: 1 } }] });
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
  vi.restoreAllMocks();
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
  const { write } = show("/paths/path_1", "owner", vi.fn(() => reply(409, { detail: "Another edit", code: "path_changed" })));
  const title = await screen.findByLabelText("Path title") as HTMLInputElement;
  fireEvent.change(title, { target: { value: "New wording" } });
  fireEvent.click(screen.getByText("Publish path"));
  fireEvent.click(screen.getByText("Cancel"));
  expect(write).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Publish path"));
  fireEvent.click(screen.getByRole("button", { name: "Publish" }));
  expect(await screen.findByText("Reload saved path")).toBeTruthy();
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ action: "publish", revision: 1 }));
  expect(title.value).toBe("New wording");
});

it("hides the editor, picker and publishing controls for viewers", async () => {
  const { fetch } = show("/paths/path_1", "viewer", undefined, true);
  expect(await screen.findByText("Lesson order")).toBeTruthy();
  expect(screen.queryByText("Publish path")).toBeNull();
  expect(screen.queryByText("Add films")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(await screen.findByText("All lessons are ready.")).toBeTruthy();
  expect(screen.queryByText("Download course ZIP")).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("switches between live video and tour stats and pins the selected language in the export", async () => {
  const copy = vi.fn(async () => {});
  vi.stubGlobal("navigator", { clipboard: { writeText: copy } });
  show("/paths/path_1", "editor", undefined, true);
  expect(await screen.findByText("75%")).toBeTruthy();
  fireEvent.click(screen.getByText("Tour"));
  expect(screen.getByText("20%")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Required language"), { target: { value: "es" } });
  await screen.findByText("Copy language link");
  fireEvent.click(screen.getByText("Copy CLI command"));
  expect(copy).toHaveBeenCalledWith("pfa paths export path_1 --lang es --release translated");
  fireEvent.change(screen.getByLabelText("Check version"), { target: { value: "draft" } });
  await screen.findByText("All lessons are ready.");
  expect(screen.queryByText("Download course ZIP")).toBeNull();
});

it("warns about unsaved work when tab storage is blocked", async () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("Blocked"); });
  show("/paths/new");
  fireEvent.change(screen.getByLabelText("Path title"), { target: { value: "Start here" } });
  expect((await screen.findByRole("alert")).textContent).toContain("Save your draft");
  fireEvent.click(screen.getByText("Discard edits"));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("ties task notes to the cuts in reviewed order and keeps draft guides private", async () => {
  const { write } = show("/paths/path_1");
  fireEvent.click(await screen.findByText("Task notes for AI"));
  expect(screen.queryByText("Copy for AI")).toBeNull();
  fireEvent.change(screen.getByLabelText("Required inputs"), { target: { value: "Invoice amount" } });
  fireEvent.click(screen.getByLabelText("Move Send invoice up"));
  fireEvent.click(screen.getByText("Publish path"));
  expect(screen.getByText(/Confirm that the task notes/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Publish" }));
  await waitFor(() => expect(write).toHaveBeenCalledWith(expect.objectContaining({
    action: "publish", task: { inputs: "Invoice amount" }, reviewed_cuts: [8, 7],
  })));
});

it("copies the published guide or a language link and clears the preview on failure", async () => {
  const copy = vi.fn(async () => {});
  vi.stubGlobal("navigator", { clipboard: { writeText: copy } });
  show("/paths/path_1", "viewer", undefined, true);
  const open = await screen.findByText("Copy for AI");
  await screen.findByText("All lessons are ready.");
  const outline = { languages: { es: "Español" }, lessons: [{ slug: "a", number: 1, title: "Live" }], url: "https://guide.test/learn/path_1" };
  const read = vi.fn(async (url: string | URL) => String(url).includes("guide.json") ? Response.json(outline) :
    new Response(String(url).includes("lang=es") ? "Publicado" : "Published", { headers: { "Content-Type": "text/markdown" } }));
  vi.stubGlobal("fetch", read);
  fireEvent.click(open);
  const preview = screen.getByLabelText("Markdown preview") as HTMLTextAreaElement;
  await waitFor(() => expect(preview.value).toBe("Published"));
  fireEvent.click(screen.getByText("Copy guide"));
  expect(copy).toHaveBeenCalledWith("Published");
  fireEvent.change(screen.getByLabelText("Guide language"), { target: { value: "es" } });
  await waitFor(() => expect(preview.value).toBe("Publicado"));
  fireEvent.click(screen.getByText("Copy JSON link"));
  expect(copy).toHaveBeenLastCalledWith("https://guide.test/learn/path_1/guide.json?lang=es");
  read.mockResolvedValueOnce(new Response("", { status: 404 }));
  fireEvent.change(screen.getByLabelText("Include lessons"), { target: { value: "a" } });
  await screen.findByText(/Couldn’t load this guide/);
  expect(preview.value).toBe("");
  expect((screen.getByText("Copy guide") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByText("Retry"));
  await waitFor(() => expect(preview.value).toBe("Publicado"));
  fireEvent.click(screen.getByText("Copy Markdown link"));
  expect(copy).toHaveBeenLastCalledWith("https://guide.test/learn/path_1/guide.md?lang=es&film=a");
  fireEvent(screen.getByRole("dialog"), new Event("close"));
});
