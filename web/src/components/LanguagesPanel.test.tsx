import "../test/dialog";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Film, Me, Version } from "../api";
import { reply, sentBody, session, WithSession } from "../test/helpers";
import LanguagesPanel from "./LanguagesPanel";

const cut = { id: 6, number: 2, timeline: { segments: [
  { kind: "beat", beat_id: "b1", out_start: 3, out_end: 6.5 },
] } } as Version;
const film = { published_version: cut, share_url: "https://example.org/film" } as Film;
const voice = "say:Mónica";
const track = {
  code: "es", revision: 4, published: false, published_dub: "", changed: true, voices: { [voice]: "Mónica · es-ES" },
  source: { title: "Send", lines: { b1: "Send the invoice." }, chapters: {} },
  draft: { title: "Enviar", lines: { b1: "Envía la factura." }, chapters: {} },
  dub: { id: "preview", status: "ready", voice, done: 1, steps: { b1: { seconds: 1, window: 3.5, speed: 1 } } },
};
const fetchMock = vi.fn();

function show(changes = {}, role = "owner") {
  const item = { ...track, ...changes };
  fetchMock.mockResolvedValueOnce(reply(200, { languages: { es: "Español" }, tracks: [item] }))
    .mockResolvedValueOnce(reply(200, item));
  const switchAudio = vi.fn();
  render(<WithSession value={session({ me: { id: 3, workspace: { id: 2 }, role } as Me })}>
    <LanguagesPanel cut={cut} film={film} switchAudio={switchAudio} preview={null} seek={vi.fn()} />
  </WithSession>);
  return switchAudio;
}

beforeEach(() => {
  document.cookie = "csrftoken=abc";
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

it("binds publication to the exact preview and never sends a voice ID with an ordinary save", async () => {
  show();
  fetchMock.mockResolvedValueOnce(reply(200, { ...track, revision: 5, changed: false, published: true,
    published_dub: "preview", published_lines: track.draft.lines }));
  fireEvent.click(await screen.findByText("Publish with voice"));
  fireEvent.click(screen.getByRole("button", { name: "Publish" }));
  await screen.findByText("Voice published");
  expect(sentBody(fetchMock, 2)).toMatchObject({ revision: 4, action: "publish", dubId: "preview", content: track.draft });
  fireEvent.change(screen.getByLabelText("Translate step 1"), { target: { value: "Otra línea." } });
  expect((screen.getByText("Publish translation") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/reads different lines/)).toBeTruthy();
  fetchMock.mockResolvedValueOnce(reply(409, { detail: "Review another change." }));
  fireEvent.click(screen.getByText("Save translation"));
  expect(await screen.findByText("Review another change.")).toBeTruthy();
  expect(sentBody(fetchMock, 3)).not.toHaveProperty("dubId");
  expect((screen.getByLabelText("Translate step 1") as HTMLTextAreaElement).value).toBe("Otra línea.");
});

it("restores the player when a line no longer matches and renders the new text privately", async () => {
  const switchAudio = show();
  fireEvent.click(await screen.findByText("Play dub"));
  expect(switchAudio).toHaveBeenCalledWith("/api/v1/versions/6/languages/es/preview.mp4", true);
  fireEvent.change(screen.getByLabelText("Translate step 1"), { target: { value: "Hola." } });
  expect(switchAudio).toHaveBeenLastCalledWith(null);
  expect(screen.queryByText("Dubbed MP4")).toBeNull();
  fetchMock.mockResolvedValueOnce(reply(200, { ...track, revision: 5, dub: { ...track.dub, status: "queued" } }));
  fireEvent.click(screen.getByText("Render new dub"));
  await screen.findByText("Cancel dub");
  expect(sentBody(fetchMock, 2)).toMatchObject({ revision: 4, action: "dub", voice, content: { lines: { b1: "Hola." } } });
  expect((screen.getByLabelText("Translate step 1") as HTMLTextAreaElement).matches(":disabled")).toBe(true);
  fetchMock.mockResolvedValueOnce(reply(200, { ...track, revision: 6, dub: null }));
  fireEvent.click(screen.getByText("Cancel dub"));
  await waitFor(() => expect(screen.queryByText("Cancel dub")).toBeNull());
  expect(sentBody(fetchMock, 3)).toMatchObject({ revision: 5, action: "cancelDub" });
});

it("keeps subtitles available without a local voice", async () => {
  show({ dub: null, voices: {} });
  expect(await screen.findByText(/No local voice/)).toBeTruthy();
  expect(screen.queryByText("Render dub")).toBeNull();
  expect((screen.getByText("Publish translation") as HTMLButtonElement).disabled).toBe(false);
});

it("lets a viewer listen but hides generation and publication", async () => {
  show({}, "viewer");
  expect(await screen.findByText("Play dub")).toBeTruthy();
  expect(screen.queryByText("Render new dub")).toBeNull();
  expect(screen.queryByText("Publish with voice")).toBeNull();
});
