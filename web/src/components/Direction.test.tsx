import "../test/dialog";
import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Edits } from "../api";
import { reply, sentBody, session, WithSession } from "../test/helpers";
import { DirectionControls, DirectionPanel } from "./Direction";
import RecordDialog from "./RecordDialog";

const options = {
  profiles: { launch: { label: "Launch", story: "Win a first look.", style: { opening: "result", pace: "brisk" } } },
  hooks: { question: "Ask a specific question." }, targets: [30], formats: { "9:16": "Shorts" },
};
const fetchMock = vi.fn();

beforeEach(() => {
  document.cookie = "csrftoken=test";
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValueOnce(reply(200, options));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); fetchMock.mockReset(); });

it("keeps the brief when collapsed and sends it to the recording request", async () => {
  fetchMock.mockResolvedValueOnce(reply(201, { prompt: "Record now", requestId: "req_1" }));
  render(<WithSession value={session()}><RecordDialog onClose={() => {}} brandId={12} /></WithSession>);
  fireEvent.click(screen.getByText("Creative brief"));
  fireEvent.change(await screen.findByLabelText("Objective"), { target: { value: "launch" } });
  fireEvent.change(screen.getByLabelText("Target length"), { target: { value: "30" } });
  fireEvent.change(screen.getByLabelText("Audience"), { target: { value: "accountants" } });
  fireEvent.change(screen.getByLabelText("Opening hook"), { target: { value: "question" } });
  expect(screen.getByText("Ask a specific question.")).toBeTruthy();
  fireEvent.click(screen.getByText("Creative brief"));
  fireEvent.click(screen.getByRole("button", { name: "Make the prompt" }));
  await screen.findByTestId("prompt");
  expect(sentBody(fetchMock, 1)).toMatchObject({
    brand: 12, brief: { profile: "launch", hook: "question", seconds: 30, audience: "accountants" },
  });
});

it("checks the debounced draft against its own version and links notes to visible lines", async () => {
  const onEdit = vi.fn();
  const film = {
    id: "film_x", latest_version: { id: 4, edits: { beats: { b1: { hidden: true } } } },
    latest_take: { beats: [{ id: "b1", say: "Hidden" }, { id: "b2", say: "Visible" }] },
  };
  fetchMock.mockResolvedValue(reply(200, {
    identity: { name: "Slate", primary: "#000000", monochrome: true },
    duration: 14, social: { seconds: 9.96, beats: ["b2"] }, payoff: "b2",
    beats: [{ id: "b2", seconds: 10, say: "Visible", notes: ["Shorten this line."] }], notes: [],
  }));
  function Harness() {
    const [edits, setEdits] = useState<Edits>({});
    return <DirectionPanel film={film} edits={edits} setEdits={setEdits} style={edits.style ?? {}} title="Example"
      onChange={patch => setEdits({ ...edits, style: { ...edits.style, ...patch } })} onEdit={onEdit} locked={false} />;
  }
  render(<Harness />);
  fireEvent.click(await screen.findByRole("button", { name: "Launch" }));
  fireEvent.click(screen.getByRole("button", { name: /Shorts/ }));
  expect(screen.queryByRole("option", { name: /Hidden/ })).toBeNull();
  fireEvent.change(screen.getByLabelText("Product name"), { target: { value: "Slate" } });
  fireEvent.change(screen.getByLabelText("Film palette"), { target: { value: "monochrome" } });
  fireEvent.change(screen.getByLabelText("Payoff shot"), { target: { value: "b2" } });
  expect(await screen.findByText("Shorten this line.")).toBeTruthy();
  expect(screen.getByText("Monochrome")).toBeTruthy();
  expect(fetchMock.mock.calls.at(-1)?.[0]).toBe("/api/v1/films/film_x/plan");
  expect(sentBody(fetchMock, fetchMock.mock.calls.length - 1)).toEqual({
    baseVersion: 4, edits: { product_name: "Slate", palette: "monochrome", payoff: "b2", style: { opening: "result", pace: "brisk", social_format: "9:16" } },
  });
  fireEvent.click(screen.getByRole("button", { name: "Edit line b2" }));
  expect(onEdit).toHaveBeenCalledWith("b2");
});

it("lets editors opt into labels and permanent captions independently", () => {
  const update = vi.fn();
  render(<DirectionControls style={{}} onChange={update} />);
  const caption = screen.getByLabelText("Caption style") as HTMLSelectElement;
  const labels = screen.getByLabelText(/Show callouts/) as HTMLInputElement;
  expect(caption.value).toBe("off");
  expect(labels.checked).toBe(false);
  fireEvent.click(labels);
  expect(update).toHaveBeenLastCalledWith({ show_labels: true });
  fireEvent.change(caption, { target: { value: "phrase" } });
  expect(update).toHaveBeenLastCalledWith({ burn_captions: true, caption_mode: "phrase" });
});
