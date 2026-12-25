import { Select } from "../ui/controls";
import type { FilmStyle } from "../api";

type Frame = FilmStyle["frame"];

/** The window a film is cut in. `kind` (web | electron | terminal) hides choices that do not fit. */
export default function FrameSelect({ value, kind, onChange }: { value: Frame | undefined; kind?: string; onChange: (v: Frame) => void }) {
  const recorded = kind === "electron" ? " (app window)" : kind === "terminal" ? " (terminal)" : kind === "web" ? " (browser)" : "";
  return (
    <label className="field">Window frame
      <Select value={value ?? "auto"} onChange={(e) => onChange(e.target.value as Frame)}>
        <option value="auto">As recorded{recorded}</option>
        {kind !== "electron" && kind !== "terminal" && <option value="browser">Browser with address bar{kind ? "" : " (web films)"}</option>}
        <option value="window">Plain window with a title</option>
        <option value="none">No frame</option>
      </Select>
    </label>
  );
}
