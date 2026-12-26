import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { reply, session, WithSession } from "../test/helpers";
import Films from "./Films";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function library(fetchMock: (url: string) => Promise<unknown>) {
  vi.stubGlobal("fetch", (url: string) => url.includes("record/requests") ? Promise.resolve(reply(200, [])) : fetchMock(url));
  render(<WithSession value={session()}><MemoryRouter><Films /></MemoryRouter></WithSession>);
}

const item = { id: "film_1", title: "Invoices", kind: "web", status: "ready", updated_at: new Date().toISOString(), published: true };
const page = (items: unknown[]) => reply(200, { items, total: items.length, page: 1, limit: 24 });

it("separates the first visit from a fruitless script search", async () => {
  let finish!: (r: unknown) => void;
  const search = new Promise(resolve => { finish = resolve; });
  const fetchMock = vi.fn(async (url: string) => url.includes("search=") ? search : page([]));
  library(fetchMock);
  expect(await screen.findByLabelText("Example product film")).toBeTruthy();
  expect(screen.getByText("Take the tour").getAttribute("href")).toBe("/example/tour.html");
  expect(screen.getByText("Read guide").getAttribute("href")).toBe("/example/index.html");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "unknown" } });
  await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith(expect.stringContaining("search=unknown")));
  expect(screen.queryByText("No matching films")).toBeNull();
  finish(page([]));
  expect(await screen.findByText("No matching films")).toBeTruthy();
  fireEvent.click(screen.getByText("Clear filters"));
  expect(await screen.findByText("Make your first film")).toBeTruthy();
});

it("ignores late results and keeps deleted films out of Studio", async () => {
  let finish!: (r: unknown) => void;
  const slow = new Promise(resolve => { finish = resolve; });
  library(url => url.includes("trash=1") ? Promise.resolve(page([item])) : slow);
  fireEvent.click(screen.getByText("Trash"));
  expect(await screen.findByText("Restore")).toBeTruthy();
  finish(page([]));
  await waitFor(() => expect(screen.getByText("Invoices")).toBeTruthy());
  expect(screen.queryByRole("link")).toBeNull();
});

it("loads example cuts on demand and keeps the same action when switching to vertical", async () => {
  library(async () => page([]));
  const main = await screen.findByLabelText("Example product film") as HTMLVideoElement;
  expect(main.querySelector('track[kind="captions"]')?.getAttribute("src")).toContain("captions");
  expect(main.querySelector('track[kind="chapters"]')?.getAttribute("src")).toContain("chapters");
  main.pause = vi.fn();
  const dialog = document.querySelector("dialog.sample-player") as HTMLDialogElement;
  dialog.showModal = () => { dialog.open = true; };
  expect(dialog.querySelector("video")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Launch film/ }));
  const landscape = dialog.querySelector("video")!;
  expect(main.pause).toHaveBeenCalledOnce();
  landscape.pause = vi.fn();
  landscape.currentTime = 7.4;
  fireEvent.click(within(dialog).getByRole("button", { name: /Social clip/ }));
  const clip = dialog.querySelector("video")!;
  Object.defineProperty(clip, "duration", { value: 12 });
  fireEvent.loadedMetadata(clip);
  expect(clip.currentTime).toBeCloseTo(5);
  expect(clip.querySelector("track")?.src).toContain("acme-vertical");
  fireEvent(dialog, new Event("close"));
  expect(dialog.querySelector("video")).toBeNull();
});

it("switches layouts without losing the current results or sort", async () => {
  const fetchMock = vi.fn(async () => page([item]));
  library(fetchMock);
  await screen.findByText("Invoices");
  fireEvent.change(screen.getByLabelText("Sort films"), { target: { value: "views" } });
  await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith(expect.stringContaining("sort=views")));
  fireEvent.click(screen.getByRole("button", { name: "List view" }));
  expect(screen.getByRole("button", { name: "List view" }).getAttribute("aria-pressed")).toBe("true");
  expect((screen.getByLabelText("Sort films") as HTMLSelectElement).value).toBe("views");
  expect(screen.getByText("Invoices").getAttribute("href")).toBe("/studio/film_1");
  fireEvent.click(screen.getByRole("button", { name: "Grid view" }));
  expect(screen.getByRole("button", { name: "Grid view" }).getAttribute("aria-pressed")).toBe("true");
  expect(fetchMock).toHaveBeenCalledTimes(2);
});
