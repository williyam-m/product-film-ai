import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reply, sentBody, session, WithSession } from "../test/helpers";
import Login from "./Login";

function renderAt(url: string, s = session()) {
  render(
    <WithSession value={s}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route path="/films" element={<p>Films page</p>} />
          <Route path="/studio/:id" element={<p>Studio page</p>} />
        </Routes>
      </MemoryRouter>
    </WithSession>,
  );
  return s;
}

async function signIn(fetchMock: ReturnType<typeof vi.fn>, devCode?: string) {
  fetchMock.mockResolvedValueOnce(reply(200, { status: "code_sent", ...(devCode ? { devCode } : {}) }));
  fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "pat@acme.test" } });
  fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
  await screen.findByText(/Check pat@acme.test/);
  fetchMock.mockResolvedValueOnce(reply(200, { email: "pat@acme.test" }));
  fireEvent.change(screen.getByLabelText("Code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
}

describe("Login", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = "csrftoken=tok123";
  });
  afterEach(() => {
    cleanup();
    fetchMock.mockReset();
    vi.unstubAllGlobals();
  });

  it("signs in with an emailed code and goes where it was headed", async () => {
    const s = renderAt("/login?next=/studio/film_1");
    await signIn(fetchMock, "123456");
    expect(await screen.findByText("Studio page")).toBeTruthy();
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(["/api/v1/auth/login", "/api/v1/auth/verify"]);
    expect(sentBody(fetchMock, 1)).toEqual({ email: "pat@acme.test", code: "123456", name: "" });
    expect(s.refresh).toHaveBeenCalled();
  });

  it("shows the code on a development server", async () => {
    renderAt("/login");
    fetchMock.mockResolvedValueOnce(reply(200, { status: "code_sent", devCode: "654321" }));
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "pat@acme.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    expect((await screen.findByText(/Development server: your code is/)).textContent).toContain("654321");
  });

  it("never follows a next= that leaves the site", async () => {
    renderAt("/login?next=//evil.test/phish");
    await signIn(fetchMock);
    expect(await screen.findByText("Films page")).toBeTruthy();
  });

  it("asks for a name when signing up, and shows a wrong code's error", async () => {
    renderAt("/login?signup=1");
    expect(screen.getByRole("heading", { name: "Start free" })).toBeTruthy();
    expect(screen.getByLabelText("Your name")).toBeTruthy();
    fetchMock.mockResolvedValueOnce(reply(200, { status: "code_sent" }));
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "pat@acme.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Email me a code" }));
    await screen.findByLabelText("Code");
    fetchMock.mockResolvedValueOnce(reply(400, { detail: "Invalid or expired code.", code: "invalid_code" }));
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "000000" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Invalid or expired code.")).toBeTruthy();
  });

  it("accepts a setup code without requesting a new one", async () => {
    renderAt("/login");
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "local@localhost" } });
    fireEvent.click(screen.getByText("I already have a code"));
    expect(fetchMock).not.toHaveBeenCalled();
    fetchMock.mockResolvedValueOnce(reply(200, { email: "local@localhost" }));
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "012345" } });
    fireEvent.click(screen.getByText("Continue"));
    expect(await screen.findByText("Films page")).toBeTruthy();
    expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(["/api/v1/auth/verify"]);
    expect(sentBody(fetchMock)).toEqual({ email: "local@localhost", code: "012345", name: "" });
  });

  it("clears entered and development codes when going back", async () => {
    renderAt("/login");
    fetchMock.mockResolvedValueOnce(reply(200, { status: "code_sent", devCode: "654321" }));
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "pat@acme.test" } });
    fireEvent.click(screen.getByText("Email me a code"));
    fireEvent.change(await screen.findByLabelText("Code"), { target: { value: "654321" } });
    fireEvent.click(screen.getByText("Back to email"));
    fireEvent.click(screen.getByText("I already have a code"));
    expect((screen.getByLabelText("Code") as HTMLInputElement).value).toBe("");
    expect(screen.queryByText(/Development server/)).toBeNull();
  });
});
