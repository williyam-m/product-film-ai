import "../test/dialog";
import { StrictMode } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Button, Form, Input, Select } from "./controls";
import { ColorPicker, DateTimePicker } from "./Pickers";
import { Video } from "./Media";

afterEach(cleanup);

function choices() {
  const change = vi.fn();
  const view = render(<StrictMode>
    <label>Style<Select defaultValue="a" onChange={event => change(event.target.value)}>
      <option value="a">Amber</option>
      <option disabled value="b">Blue</option>
      <option value="c">Coral</option>
      <option value="d">Dark</option>
    </Select></label>
  </StrictMode>);
  return { change, trigger: screen.getByRole("combobox", { name: "Style" }), ...view };
}

it("opens a labelled menu, skips disabled items and commits one change on Enter", () => {
  const { change, trigger } = choices();
  fireEvent.click(trigger);
  const menu = screen.getByRole("listbox", { name: "Style" });
  const option = (name: string) => within(menu).getByRole("option", { name });
  expect(trigger.getAttribute("aria-controls")).toBe(menu.id);
  expect(option("Amber").getAttribute("aria-selected")).toBe("true");
  fireEvent.click(option("Blue"));
  fireEvent.keyDown(trigger, { key: "ArrowDown" });
  expect(trigger.getAttribute("aria-activedescendant")).toBe(option("Coral").id);
  expect(change).not.toHaveBeenCalled();
  fireEvent.keyDown(trigger, { key: "Enter" });
  expect(change).toHaveBeenCalledExactlyOnceWith("c");
  expect(trigger.getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(trigger);
});

it("supports typing, Escape, outside clicks and unmount without changing the value", () => {
  const { change, trigger, unmount } = choices();
  fireEvent.keyDown(trigger, { key: "d" });
  expect(document.getElementById(trigger.getAttribute("aria-activedescendant")!)?.textContent).toBe("Dark");
  fireEvent.keyDown(trigger, { key: "Escape" });
  expect(screen.queryByRole("listbox")).toBeNull();
  fireEvent.click(trigger);
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("listbox")).toBeNull();
  fireEvent.click(trigger);
  unmount();
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(change).not.toHaveBeenCalled();
});

it("keeps selection and form validity on the underlying controls", () => {
  const submitted = vi.fn();
  render(<Form onSubmit={submitted}>
    <Input type="email" aria-label="Email" required />
    <fieldset disabled><Select aria-label="Team"><option>Hidden</option></Select></fieldset>
    <Button>Send</Button>
  </Form>);
  fireEvent.click(screen.getByRole("combobox"));
  expect(screen.queryByRole("listbox")).toBeNull();
  fireEvent.click(screen.getByText("Send"));
  expect(submitted).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(screen.getByLabelText("Email"));
  expect(screen.getByRole("alert").textContent).toBeTruthy();
  fireEvent.input(screen.getByLabelText("Email"), { target: { value: "test@example.com" } });
  expect(screen.queryByRole("alert")).toBeNull();
});

it("applies colour edits together and rejects incomplete hex values", () => {
  const change = vi.fn();
  render(<ColorPicker value="#ff0000" name="Accent" change={change} />);
  fireEvent.click(screen.getByLabelText("Accent"));
  expect(screen.getAllByRole("slider")).toHaveLength(5);
  fireEvent.change(screen.getByLabelText("Hex colour"), { target: { value: "a270fb" } });
  expect((screen.getByLabelText("Hex colour") as HTMLInputElement).value).toBe("#a270fb");
  expect((screen.getByLabelText("Red") as HTMLInputElement).value).toBe("162");
  fireEvent.change(screen.getByLabelText("Hex colour"), { target: { value: "#abc" } });
  expect((screen.getByText("Apply") as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText("#6757b9"));
  fireEvent.change(screen.getByLabelText("Blue"), { target: { value: 255 } });
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Apply"));
  expect(change).toHaveBeenCalledExactlyOnceWith("#6757ff");
});

it("keeps local time across month boundaries, supports leap days and clears a schedule", () => {
  const change = vi.fn();
  render(<DateTimePicker value={new Date(2028, 0, 31, 15, 10).toISOString()} disabled={false} change={change} />);
  const open = () => fireEvent.click(screen.getByRole("button", { name: /When/ }));
  open();
  fireEvent.click(screen.getByLabelText("Next month"));
  fireEvent.click(screen.getByText("Apply"));
  expect(change).toHaveBeenCalledWith(new Date(2028, 1, 29, 15, 10).toISOString());
  open();
  fireEvent.click(screen.getByText("Clear"));
  expect(change).toHaveBeenLastCalledWith(null);
});

it("binds one transport in Strict Mode and reflects changes from the player", () => {
  render(<StrictMode><Video aria-label="Demo" /></StrictMode>);
  const media = screen.getByLabelText("Demo") as HTMLVideoElement;
  expect(media.controls).toBe(false);
  const tools = within(screen.getByRole("group", { name: "Playback controls" }));
  fireEvent.click(tools.getByRole("button", { name: "Mute" }));
  expect(media.muted).toBe(true);
  Object.defineProperty(media, "duration", { value: 60 });
  media.currentTime = 15;
  fireEvent.timeUpdate(media);
  expect(tools.getByRole("slider", { name: "Seek" }).getAttribute("aria-valuetext")).toBe("0:15 / 1:00");
  fireEvent.click(tools.getByLabelText("Playback settings"));
  fireEvent.click(screen.getByText("1.5×"));
  expect(media.playbackRate).toBe(1.5);
  expect(document.activeElement).toBe(tools.getByLabelText("Playback settings"));
});
