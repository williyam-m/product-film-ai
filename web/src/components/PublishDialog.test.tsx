import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { reply, sentBody } from "../test/helpers";
import PublishDialog from "./PublishDialog";

const report = {
  live: { id: 4, number: 3, title: "Today", tour: true, duration: 50, steps: 5 },
  candidate: { id: 2, number: 1, title: "Backup", tour: false, duration: 20, steps: 1 },
  languages: [], lost_languages: ["es"], open_threads: 2, video_available: true, review: "first",
  paths: [{ title: "Training", lesson: 1, id: "path_training" }], path_count: 1,
};
const fetchMock = vi.fn();

function show() {
  const published = vi.fn();
  const inspect = vi.fn();
  render(<MemoryRouter><PublishDialog filmId="f" cut={report.candidate} close={vi.fn()}
    inspect={inspect} published={published} /></MemoryRouter>);
  return { published, inspect };
}

beforeEach(() => {
  document.cookie = "csrftoken=abc";
  vi.stubGlobal("fetch", fetchMock);
  HTMLDialogElement.prototype.showModal ??= function () { this.open = true; };
  HTMLDialogElement.prototype.close ??= function () { this.open = false; };
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

it("requires another review before retrying a rollback when the impact changes", async () => {
  fetchMock.mockResolvedValueOnce(reply(200, report))
    .mockResolvedValueOnce(reply(409, { code: "review_changed", detail: "Review again." }))
    .mockResolvedValueOnce(reply(200, { ...report, review: "updated", paths: [], path_count: 0 }))
    .mockResolvedValueOnce(reply(200, {}));
  const { published } = show();
  expect(await screen.findByText("Restore version 1?")).toBeTruthy();
  expect(screen.getByText("Training").closest("a")?.getAttribute("href")).toBe("/paths/path_training");
  expect(screen.getByText("Spanish")).toBeTruthy();
  expect(screen.getByText(/tour will be unavailable/)).toBeTruthy();
  fireEvent.click(screen.getByText("Confirm publication"));
  expect(await screen.findByText("Review again.")).toBeTruthy();
  expect(sentBody(fetchMock, 1)).toEqual({ review: "first" });
  expect(published).not.toHaveBeenCalled();
  expect(screen.queryByText("Confirm publication")).toBeNull();
  fireEvent.click(screen.getByText("Recheck impact"));
  const confirm = await screen.findByText("Confirm publication");
  expect(screen.queryByText("Training")).toBeNull();
  fireEvent.click(confirm);
  await waitFor(() => expect(published).toHaveBeenCalledOnce());
  expect(sentBody(fetchMock, 3)).toEqual({ review: "updated" });
});

it("offers direct links to fix issues and blocks a missing video", async () => {
  fetchMock.mockResolvedValueOnce(reply(200, { ...report, video_available: false }));
  const { inspect } = show();
  expect(await screen.findByText(/video is missing/)).toBeTruthy();
  expect(screen.queryByText("Confirm publication")).toBeNull();
  fireEvent.click(screen.getByText("Review translations"));
  expect(inspect).toHaveBeenCalledWith("languages");
  fireEvent.click(screen.getByText("Review comments"));
  expect(inspect).toHaveBeenCalledWith("comments");
  expect(fetchMock).toHaveBeenCalledOnce();
});

it("blocks missing dub files and sends the editor to Languages for repair", async () => {
  fetchMock.mockResolvedValueOnce(reply(200, { ...report, video_available: false, missing_dubs: ["fr"], lost_dubs: ["de"] }));
  const { inspect } = show();
  expect(await screen.findByText(/Missing audio for French/)).toBeTruthy();
  expect(screen.queryByText("Confirm publication")).toBeNull();
  fireEvent.click(screen.getByText("Repair audio"));
  expect(inspect).toHaveBeenCalledWith("languages");
});
