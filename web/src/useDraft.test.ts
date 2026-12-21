import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useDraft } from "./useDraft";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

it("keeps local changes specific to the editor and cut, and clears them on discard", () => {
  const key = "pfa.draft.1.3.film_1.7";
  const draft = renderHook(() => useDraft(key));
  act(() => draft.result.current.setEdits({ title: "New title" }));
  draft.unmount();
  expect(renderHook(() => useDraft(key + "8")).result.current.dirty).toBe(false);
  const reopened = renderHook(() => useDraft(key));
  expect(reopened.result.current.edits.title).toBe("New title");
  act(() => reopened.result.current.clear());
  expect(sessionStorage.getItem(key)).toBeNull();
  expect(reopened.result.current.canUndo).toBe(false);
});

it("supports branching undo history including an explicit action removal", () => {
  const { result } = renderHook(() => useDraft("edit"));
  act(() => result.current.setEdits({ cta: null }));
  act(() => result.current.undo());
  expect(result.current.dirty).toBe(false);
  act(() => result.current.redo());
  expect(result.current.edits.cta).toBeNull();
  act(() => result.current.undo());
  act(() => result.current.setEdits({ title: "Updated" }));
  expect(result.current.canRedo).toBe(false);
});

it("keeps editing available if browser storage is unavailable or damaged", () => {
  sessionStorage.setItem("edit", "null");
  const { result } = renderHook(() => useDraft("edit"));
  expect(result.current.dirty).toBe(false);
  vi.stubGlobal("sessionStorage", undefined);
  act(() => result.current.setEdits({ title: "Updated" }));
  expect(result.current.saved).toBe(false);
  expect(result.current.edits.title).toBe("Updated");
});
