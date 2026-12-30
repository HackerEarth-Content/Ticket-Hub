import { useEffect, useRef, useState } from "react";
import { todayIstDate } from "../format";
import type { Period } from "../types";

// Dates are IST calendar days as "YYYY-MM-DD" (string order = date order); UTC is only used for arithmetic.
const iso = (y: number, m: number, d: number) => new Date(Date.UTC(y, m, d)).toISOString().slice(0, 10);
const parts = (s: string) => [Number(s.slice(0, 4)), Number(s.slice(5, 7)) - 1, Number(s.slice(8, 10))] as const;
const addDays = (s: string, n: number) => {
  const [y, m, d] = parts(s);
  return iso(y, m, d + n);
};
const monthIndex = (s: string) => parts(s)[0] * 12 + parts(s)[1];
const fmt = (s: string, opts: Intl.DateTimeFormatOptions) =>
  new Date(`${s}T00:00:00Z`).toLocaleDateString("en-GB", { ...opts, timeZone: "UTC" });
const short = (s: string) => fmt(s, { day: "numeric", month: "short", year: "numeric" });

interface Preset {
  label: string;
  period: Period;
  start: string;
  end: string;
}

function presets(today: string, earliest: string): Preset[] {
  const [y, m] = parts(today);
  const clamp = (s: string) => (s < earliest ? earliest : s);
  const custom = (label: string, start: string, end: string): Preset => ({
    label,
    start: clamp(start),
    end,
    period: `custom:${clamp(start)}:${end}`,
  });
  const yesterday = addDays(today, -1);
  const list: Preset[] = [
    { label: "Today", period: "today", start: today, end: today },
    { label: "Yesterday", period: "yesterday", start: yesterday, end: yesterday },
    // "week" / "month" are the backend's rolling 7 and 30 day windows.
    { label: "Last 7 days", period: "week", start: addDays(today, -6), end: today },
    { label: "Last 30 days", period: "month", start: addDays(today, -29), end: today },
    custom("This month", iso(y, m, 1), today),
    custom("Last month", iso(y, m - 1, 1), iso(y, m, 0)),
    custom("This quarter", iso(y, m - (m % 3), 1), today),
    custom("All data", earliest, today),
  ];
  return list.filter((p) => p.end >= earliest);
}

interface Props {
  period: Period;
  onChange: (p: Period) => void;
  earliest: string;
}

export function DateRangePicker({ period, onChange, earliest }: Props) {
  const today = todayIstDate();
  const options = presets(today, earliest);
  const preset = options.find((p) => p.period === period);
  const [, customStart, customEnd] = period.split(":");
  const start = preset?.start ?? customStart;
  const end = preset?.end ?? customEnd;

  const [open, setOpen] = useState(false);
  const [from, setFrom] = useState(start);
  const [to, setTo] = useState<string | null>(end);
  const [view, setView] = useState(monthIndex(end)); // right-hand month
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  const firstView = Math.min(monthIndex(earliest) + 1, monthIndex(today));
  const clampView = (v: number) => Math.min(monthIndex(today), Math.max(firstView, v));

  useEffect(() => {
    if (!open) return;
    const outside = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      trigger.current?.focus();
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  function toggle() {
    if (!open) {
      setFrom(start);
      setTo(end);
      setView(clampView(monthIndex(end)));
    }
    setOpen(!open);
  }

  function apply(p: Period) {
    onChange(p);
    setOpen(false);
    trigger.current?.focus();
  }

  function pickDay(day: string) {
    if (to === null && day >= from) {
      setTo(day);
    } else {
      setFrom(day);
      setTo(null);
    }
  }

  const range = start === end ? short(start) : `${short(start)} – ${short(end)}`;

  return (
    <div className="range-picker" ref={root}>
      <button
        type="button"
        ref={trigger}
        className="range-trigger"
        onClick={toggle}
        aria-expanded={open}
        aria-haspopup="dialog"
        title={range}
      >
        {preset?.label ?? range} <span aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="range-panel" role="dialog" aria-label="Choose date range">
          <div className="range-body">
            <div className="range-presets">
              {options.map((p) => (
                <button
                  type="button"
                  key={p.label}
                  className={p.period === period ? "active" : ""}
                  aria-pressed={p.period === period}
                  onClick={() => apply(p.period)}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <div className="range-months">
              {[view - 1, view].map((index, side) => {
                const y = Math.floor(index / 12);
                const m = index % 12;
                const first = iso(y, m, 1);
                const lead = (new Date(`${first}T00:00:00Z`).getUTCDay() + 6) % 7; // Monday first
                const length = parts(iso(y, m + 1, 0))[2];
                return (
                  <div className="range-month" key={index}>
                    <div className="range-month-head">
                      <button
                        type="button"
                        aria-label="Previous month"
                        onClick={() => setView(view - 1)}
                        disabled={view <= firstView}
                        style={{ visibility: side === 0 ? "visible" : "hidden" }}
                      >
                        ‹
                      </button>
                      <strong>{fmt(first, { month: "long", year: "numeric" })}</strong>
                      <button
                        type="button"
                        aria-label="Next month"
                        onClick={() => setView(view + 1)}
                        disabled={view >= monthIndex(today)}
                        style={{ visibility: side === 1 ? "visible" : "hidden" }}
                      >
                        ›
                      </button>
                    </div>
                    <div className="range-grid">
                      {["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => (
                        <span key={d}>{d}</span>
                      ))}
                      {Array.from({ length: lead }, (_, i) => (
                        <span key={`blank-${i}`} />
                      ))}
                      {Array.from({ length }, (_, i) => {
                        const day = iso(y, m, i + 1);
                        const edge = day === from || day === to;
                        const inside = to !== null && day > from && day < to;
                        return (
                          <button
                            type="button"
                            key={day}
                            className={edge ? "edge" : inside ? "inside" : ""}
                            disabled={day < earliest || day > today}
                            aria-label={short(day)}
                            aria-pressed={edge || inside}
                            onClick={() => pickDay(day)}
                          >
                            {i + 1}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
          <div className="range-foot">
            <span aria-live="polite">
              {to === null ? `${short(from)} – pick an end date` : `${short(from)} – ${short(to)}`}
            </span>
            <button
              type="button"
              className="apply-btn"
              disabled={to === null}
              onClick={() => apply(`custom:${from}:${to}`)}
            >
              Apply
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
