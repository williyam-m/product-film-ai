import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ago, api, ApiError, chooseWorkspace, currentWorkspace, downloadCourse, fmtTime } from "./api";
import { reply, sentBody } from "./test/helpers";

describe("api()", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = "csrftoken=tok123";
  });
  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllGlobals();
  });

  it("GETs JSON with the session cookie and no CSRF header", async () => {
    fetchMock.mockResolvedValueOnce(reply(200, { ok: true }));
    expect(await api("films")).toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/films");
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("same-origin");
    expect(init.headers["X-CSRFToken"]).toBeUndefined();
  });

  it("reports a proxy error without displaying the server's HTML", async () => {
    fetchMock.mockResolvedValueOnce({ status: 502, ok: false, text: async () => "<html>Gateway error</html>" });
    await expect(api("films")).rejects.toMatchObject({ status: 502, message: "Unexpected server response (502). Please try again." });
  });

  it("POSTs JSON with the CSRF token", async () => {
    fetchMock.mockResolvedValueOnce(reply(201, { id: "film_1" }));
    await api("record/prompt", { body: { mode: "film" } });
    const init = fetchMock.mock.calls[0][1];
    expect(init.method).toBe("POST");
    expect(init.headers["X-CSRFToken"]).toBe("tok123");
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(sentBody(fetchMock)).toEqual({ mode: "film" });
  });

  it("sends forms as they are, without a JSON content type", async () => {
    fetchMock.mockResolvedValueOnce(reply(201, { id: 1 }));
    const form = new FormData();
    form.append("beat_id", "b1");
    await api("films/film_1/booth", { form });
    const init = fetchMock.mock.calls[0][1];
    expect(init.body).toBe(form);
    expect(init.headers["Content-Type"]).toBeUndefined();
  });

  it("sends the workspace picked in this browser", async () => {
    chooseWorkspace(7);
    fetchMock.mockResolvedValueOnce(reply(200, {}));
    await api("films");
    expect(fetchMock.mock.calls[0][1].headers["X-Workspace"]).toBe("7");
    chooseWorkspace(null);
    fetchMock.mockResolvedValueOnce(reply(200, {}));
    await api("films");
    expect(fetchMock.mock.calls[1][1].headers["X-Workspace"]).toBeUndefined();
  });

  it("returns nothing for 204", async () => {
    fetchMock.mockResolvedValueOnce(reply(204));
    expect(await api("films/film_1", { method: "DELETE" })).toBeUndefined();
  });

  it("turns error bodies into sentences and keeps the code", async () => {
    fetchMock.mockResolvedValueOnce(reply(403, { detail: "Use your own login.", code: "permission_denied" }));
    await expect(api("tokens")).rejects.toMatchObject({ status: 403, message: "Use your own login.", code: "permission_denied" });

    fetchMock.mockResolvedValueOnce(reply(400, { manifest: "Not a valid take manifest.", code: "bad_confirmation" }));
    await expect(api("takes", { body: {} })).rejects.toMatchObject({ message: "manifest: Not a valid take manifest.", code: "bad_confirmation" });

    fetchMock.mockResolvedValueOnce(reply(400, { title: ["1-120 characters"], visibility: ["private, unlisted or public"] }));
    await expect(api("films/film_1", { method: "PATCH", body: {} })).rejects.toMatchObject({
      message: "title: 1-120 characters; visibility: private, unlisted or public",
    });

    fetchMock.mockResolvedValueOnce(reply(404));
    const err: unknown = await api("films/nope").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toBe("Not Found");
  });
});

describe("course downloads", () => {
  const url = "/api/v1/paths/path_1/course.zip?release=123";
  const fetchMock = vi.fn();
  const signal = new AbortController().signal;
  const file = (size = 2) => new Response(new Uint8Array([80, 75]), {
    headers: { "Content-Type": "application/zip", "Content-Length": String(size) },
  });
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    chooseWorkspace(7);
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    chooseWorkspace(null);
    fetchMock.mockReset();
  });

  it("keeps the selected workspace in memory when browser storage is blocked", async () => {
    vi.stubGlobal("localStorage", undefined);
    chooseWorkspace(42);
    fetchMock.mockResolvedValueOnce(reply(200, {}));
    await api("films");
    expect(fetchMock.mock.calls[0][1].headers["X-Workspace"]).toBe("42");
    chooseWorkspace(null);
    expect(currentWorkspace()).toBeNull();
  });

  it("streams large courses to the selected file in the right workspace", async () => {
    const write = vi.fn();
    const close = vi.fn();
    const picker = vi.fn(async () => ({ createWritable: () => new WritableStream({ write, close }) }));
    vi.stubGlobal("showSaveFilePicker", picker);
    fetchMock.mockResolvedValueOnce(file());
    const progress = vi.fn();
    await downloadCourse(url, "release.zip", 42e6, signal, progress);
    expect(fetchMock).toHaveBeenCalledWith(url, { credentials: "same-origin", signal, headers: { "X-Workspace": "7" } });
    expect(picker).toHaveBeenCalledWith({ suggestedName: "release.zip" });
    expect(Array.from(write.mock.calls[0][0])).toEqual([80, 75]);
    expect(close).toHaveBeenCalledOnce();
    expect(progress).toHaveBeenCalledWith(99);
  });

  it("aborts the target file when the stream is truncated", async () => {
    const abort = vi.fn();
    vi.stubGlobal("showSaveFilePicker", async () => ({ createWritable: () => new WritableStream({ abort }) }));
    fetchMock.mockResolvedValueOnce(file(3));
    await expect(downloadCourse(url, "release.zip", 42e6, signal, vi.fn())).rejects.toThrow("ended early");
    expect(abort).toHaveBeenCalledOnce();
  });

  it("preserves release errors and rejects login redirects", async () => {
    fetchMock.mockResolvedValueOnce(Response.json({ code: "release_changed", detail: "Recheck." }, { status: 409 }));
    await expect(downloadCourse(url, "file.zip", 10, signal, vi.fn())).rejects.toMatchObject({
      status: 409, code: "release_changed", message: "Recheck.",
    });
    fetchMock.mockResolvedValueOnce(new Response("<html>Login</html>"));
    await expect(downloadCourse(url, "file.zip", 10, signal, vi.fn())).rejects.toThrow("course ZIP");
  });
});

describe("formatting", () => {
  afterEach(() => vi.useRealTimers());

  it("fmtTime shows minutes and seconds", () => {
    expect(fmtTime(0)).toBe("0:00");
    expect(fmtTime(5.9)).toBe("0:05");
    expect(fmtTime(75)).toBe("1:15");
    expect(fmtTime(600)).toBe("10:00");
  });

  it("ago reads like a person would say it", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-12T12:00:00Z"));
    expect(ago(null)).toBe("never");
    expect(ago("2026-12-12T11:59:30Z")).toBe("just now");
    expect(ago("2026-12-12T11:55:00Z")).toBe("5m ago");
    expect(ago("2026-12-12T09:00:00Z")).toBe("3h ago");
    expect(ago("2026-12-10T12:00:00Z")).toBe("2d ago");
  });
});
