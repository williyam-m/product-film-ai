import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
  const fetchMock = vi.fn(async () => page([]));
  library(fetchMock);
  expect(await screen.findByLabelText("Example product film")).toBeTruthy();
  expect(screen.getByText("Take the tour").getAttribute("href")).toBe("/example/tour.html");
  expect(screen.getByText("Read guide").getAttribute("href")).toBe("/example/index.html");
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "unknown" } });
  expect(await screen.findByText("No matching films")).toBeTruthy();
  expect(fetchMock).toHaveBeenLastCalledWith(expect.stringContaining("search=unknown"));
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
