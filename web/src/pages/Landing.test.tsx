import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import App from "../App";
import { reply } from "../test/helpers";
import Landing from "./Landing";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("keeps the home route available to a local owner with a link to films", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => reply(200, { localMode: true, workspace: { id: 1 }, brands: [] })));
  render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
  const [link] = await screen.findAllByRole("link", { name: "Open your films" });
  expect(link.getAttribute("href")).toBe("/films");
});

it("keeps the walkthrough image and feature descriptions in sync with their controls", () => {
  render(<MemoryRouter><Landing /></MemoryRouter>);
  fireEvent.click(screen.getByRole("button", { name: /Review the take/ }));
  expect(screen.getByAltText("Acme Invoices demo, step 3").getAttribute("src")).toBe("/example/steps/3.jpg");
  expect(screen.getByRole("button", { name: /Describe the goal/ }).getAttribute("aria-expanded")).toBe("false");
  fireEvent.click(screen.getByRole("button", { name: "Teach" }));
  expect(screen.getByRole("heading", { name: "Learning paths" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Coding agents" })).toBeNull();
  expect(within(screen.getByRole("main")).getByRole("link", { name: "Make a film" }).getAttribute("href")).toBe("/login?signup=1");
});
