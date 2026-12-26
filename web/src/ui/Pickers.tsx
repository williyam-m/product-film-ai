import { HexColorPicker } from "react-colorful";
import { useRef, useState, type ReactNode } from "react";
import { CalendarDays, ChevronLeft, ChevronRight, Pipette, X } from "lucide-react";
import { useModal } from "./dialog";
import { Button, Input, Select, Slider } from "./controls";
import "./pickers.css";

type PickerProps = {
  title: string;
  children: ReactNode;
  close: () => void;
  apply: () => void;
  clear?: () => void;
  invalid?: boolean;
};

function Picker({ title, children, close, apply, clear, invalid }: PickerProps) {
  const dialog = useModal();
  return <dialog className="picker" aria-label={title} onCancel={close} ref={dialog}>
    <div className="row between">
      <h2>{title}</h2>
      <Button variant="ghost" size="small" aria-label="Close picker" onClick={close}><X size={18} /></Button>
    </div>
    {children}
    <div className="picker-actions">
      {clear && <Button variant="ghost" onClick={clear}>Clear</Button>}
      <Button onClick={close}>Cancel</Button>
      <Button variant="primary" onClick={apply} disabled={invalid}>Apply</Button>
    </div>
  </dialog>;
}

type EyeDropper = new () => { open: () => Promise<{ sRGBHex: string }> };

const swatches = ["#29292c", "#ffffff", "#ff6235", "#ffbfc4", "#ffe0ae", "#f5be4c",
  "#1e8662", "#85dace", "#1a539d", "#758bfe", "#6757b9", "#b85999"];
const validHex = (value: string) => /^#[\da-f]{6}$/i.test(value);

export function ColorPicker({ value, name, change }: { value: string; name: string; change: (v: string) => void }) {
  const [draft, setDraft] = useState<string>();
  const [hex, setHex] = useState("");
  const [message, setMessage] = useState("");
  const close = () => setDraft(undefined);
  const EyeDropper = (window as Window & { EyeDropper?: EyeDropper }).EyeDropper;
  const valid = validHex(value);
  const color = draft ?? "#000000";
  const update = (next: string) => {
    setHex(next);
    if (validHex(next)) setDraft(next);
    setMessage("");
  };
  async function sample() {
    if (!EyeDropper) return;
    try {
      const picked = await new EyeDropper().open();
      update(picked.sRGBHex);
    } catch (e) {
      if (!(e instanceof DOMException && e.name === "AbortError")) {
        setMessage("Screen sampling is unavailable. Use the colour spectrum above.");
      }
    }
  }
  return <>
    <Button variant="plain" className="color-chip" aria-label={name} aria-haspopup="dialog"
      style={{ backgroundColor: valid ? value : undefined }} onClick={() => update(valid ? value : "#000000")} />
    {draft !== undefined && <Picker title="Choose a colour" close={close} invalid={!validHex(hex)}
      apply={() => { change(color); close(); }}>
      <HexColorPicker color={color} onChange={update} />
      <div className="row colour-value">
        <span className="color-chip" style={{ backgroundColor: color }} />
        <Input aria-label="Hex colour" className="mono" value={hex} maxLength={7} spellCheck={false}
          aria-invalid={!validHex(hex)} onChange={e => {
            const raw = e.target.value;
            update(raw && !raw.startsWith("#") ? "#" + raw : raw);
          }} />
        {EyeDropper && <Button aria-label="Pick a colour from the screen" title="Pick a colour from the screen" onClick={sample}><Pipette size={18} /></Button>}
      </div>
      {!validHex(hex) && <p className="muted" role="status">Enter six hex digits, for example #FF6235.</p>}
      {message && <p className="muted" role="status">{message}</p>}
      <div className="swatches">
        {swatches.map(hex => <Button key={hex} variant="plain" aria-label={hex} aria-pressed={hex === color.toLowerCase()}
          style={{ backgroundColor: hex }} onClick={() => update(hex)} />)}
      </div>
      {["Red", "Green", "Blue"].map((name, index) => {
        const start = index * 2 + 1;
        const channel = parseInt(color.slice(start, start + 2), 16);
        return <label key={name} className="channel">{name}
          <Slider min={0} max={255} value={channel} aria-label={name} onChange={event => {
            const hex = Number(event.target.value).toString(16).padStart(2, "0");
            update(color.slice(0, start) + hex + color.slice(start + 2));
          }} />
          <span>{channel}</span>
        </label>;
      })}
    </Picker>}
  </>;
}

const dayName = (date: Date) => date.toLocaleDateString(undefined, { dateStyle: "long" });
const digits = (n: number) => String(n).padStart(2, "0");

function ClockSelect({ label, value, max, change }: {
  label: string; value: number; max: number; change: (n: number) => void;
}) {
  return <Select aria-label={label} value={value} onChange={e => change(Number(e.target.value))}>
    {Array.from({ length: max }, (_, n) => <option key={n} value={n}>{digits(n)}</option>)}
  </Select>;
}

function Calendar({ start, set, close }: { start: Date; set: (v: string | null) => void; close: () => void }) {
  const [date, setDate] = useState(start);
  const [hour, setHour] = useState(start.getHours());
  const [minute, setMinute] = useState(start.getMinutes());
  const days = useRef<HTMLDivElement>(null);
  const year = date.getFullYear(), month = date.getMonth();
  const first = (new Date(year, month, 1).getDay() + 6) % 7;
  const count = new Date(year, month + 1, 0).getDate();
  const result = new Date(year, month, date.getDate(), hour, minute);
  const skipped = result.getHours() !== hour || result.getMinutes() !== minute;
  const moveMonth = (delta: number) => {
    const last = new Date(year, month + delta + 1, 0).getDate();
    setDate(new Date(year, month + delta, Math.min(date.getDate(), last)));
  };
  return <Picker title="Choose a date and time" close={close} apply={() => set(result.toISOString())}
    clear={() => set(null)} invalid={skipped}>
    <div className="row between">
      <Button size="small" aria-label="Previous month" onClick={() => moveMonth(-1)}><ChevronLeft size={16} /></Button>
      <strong aria-live="polite">{date.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</strong>
      <Button size="small" aria-label="Next month" onClick={() => moveMonth(1)}><ChevronRight size={16} /></Button>
    </div>
    <div className="calendar" ref={days} onKeyDown={event => {
      const shift: Record<string, number> = { ArrowUp: -7, ArrowDown: 7, ArrowLeft: -1, ArrowRight: 1 };
      if (!shift[event.key]) return;
      event.preventDefault();
      setDate(new Date(year, month, date.getDate() + shift[event.key]));
      requestAnimationFrame(() => days.current?.querySelector<HTMLButtonElement>("[aria-pressed=true]")?.focus());
    }}>
      {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map(d => <span key={d}>{d}</span>)}
      {Array.from({ length: count }, (_, i) => {
        const day = new Date(year, month, i + 1);
        const selected = date.getDate() === i + 1;
        return <Button key={i} variant="plain" aria-label={dayName(day)} aria-pressed={selected}
          tabIndex={selected ? 0 : -1} style={i === 0 ? { gridColumnStart: first + 1 } : undefined}
          onClick={() => setDate(day)}>{i + 1}</Button>;
      })}
    </div>
    <div className="clock">
      <span>Local time</span>
      <ClockSelect label="Hour" value={hour} max={24} change={setHour} />
      <span>:</span>
      <ClockSelect label="Minute" value={minute} max={60} change={setMinute} />
    </div>
    {skipped && <p role="alert">Choose a time outside the daylight saving change.</p>}
  </Picker>;
}

export function DateTimePicker({ value, disabled, change }: {
  value: string | null; disabled: boolean; change: (v: string | null) => void;
}) {
  const [start, setStart] = useState<Date>();
  const selected = value ? new Date(value) : undefined;
  const label = selected?.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) ?? "Set date and time";
  return <>
    <Button aria-label={`When · ${label}`} disabled={disabled} aria-haspopup="dialog"
      onClick={() => setStart(selected || new Date())}><CalendarDays size={16} />{label}</Button>
    {start && <Calendar start={start} close={() => setStart(undefined)}
      set={next => { change(next); setStart(undefined); }} />}
  </>;
}
