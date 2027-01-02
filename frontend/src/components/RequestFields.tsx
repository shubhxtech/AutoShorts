// What you want from a video: a topic, a length, how many clips, and which part to search. All optional.
// Mirrors ClipRequest in backend/autoshorts/mining/request.py.
import { fmt } from "../api";

export type ClipRequest = { topic?: string; min_s?: number; max_s?: number; count?: number; start_s?: number; end_s?: number };
export type RequestForm = { topic: string; length: string; count: string; from: string; to: string };
export const EMPTY_REQUEST: RequestForm = { topic: "", length: "", count: "", from: "", to: "" };

const LENGTHS = [["", "Any length"], ["15-30", "15–30 seconds"], ["30-60", "30–60 seconds"], ["60-90", "60–90 seconds"]];
const COUNTS = ["1", "2", "3", "5", "8", "12", "20"];

/** "12:30", "1:02:30" or "90" -> seconds. null when it isn't a time. */
function seconds(text: string): number | null {
  const t = text.trim();
  if (!/^\d+(:[0-5]?\d){0,2}$/.test(t)) return null;
  return t.split(":").reduce((n, x) => n * 60 + Number(x), 0);
}
const clock = (s?: number) => {
  if (s === undefined) return "";
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, r = String(Math.floor(s % 60)).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
};
const badTime = (t: string) => !!t.trim() && seconds(t) === null;

export const validRequest = (f: RequestForm) => !badTime(f.from) && !badTime(f.to);

export function toRequest(f: RequestForm): ClipRequest {
  const [min_s, max_s] = f.length ? f.length.split("-").map(Number) : [];
  const start = seconds(f.from), end = seconds(f.to);
  return {
    ...(f.topic.trim() && { topic: f.topic.trim() }), ...(f.length && { min_s, max_s }), ...(f.count && { count: Number(f.count) }),
    ...(start !== null && { start_s: start }), ...(end !== null && { end_s: end }),
  };
}

export function fromRequest(r?: ClipRequest): RequestForm {
  return { topic: r?.topic || "", length: r?.min_s && r?.max_s ? `${r.min_s}-${r.max_s}` : "", count: r?.count ? String(r.count) : "", from: clock(r?.start_s), to: clock(r?.end_s) };
}

export function RequestFields({ value, onChange, duration, autoFocus, usual }: {
  value: RequestForm; onChange: (f: RequestForm) => void; duration?: number; autoFocus?: boolean;
  /** The chosen show: what applies when a field is left empty. */
  usual?: { want?: string; min_s?: number | null; max_s?: number | null; count?: number | null };
}) {
  const usualLength = usual?.min_s && usual?.max_s ? `Usual (${usual.min_s}–${usual.max_s} s)` : "Any length";
  const set = (k: keyof RequestForm) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => onChange({ ...value, [k]: e.target.value });
  const lengths = value.length && !LENGTHS.some(([v]) => v === value.length) ? [...LENGTHS, [value.length, `${value.length.replace("-", "–")} seconds`]] : LENGTHS;
  const counts = value.count && !COUNTS.includes(value.count) ? [...COUNTS, value.count] : COUNTS;
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-[minmax(0,1fr)_150px_120px_190px]">
      <label className="col-span-2 md:col-span-1"><span className="label">What should the clips be about?</span>
        <input className="input" maxLength={300} value={value.topic} onChange={set("topic")} autoFocus={autoFocus} placeholder={usual?.want ? `As in the brief: ${usual.want}` : "Anything good, or e.g. “the story about his first job”"} /></label>
      <label><span className="label">Clip length</span>
        <select className="input" value={value.length} onChange={set("length")}>{lengths.map(([v, l]) => <option key={v} value={v}>{v ? l : usualLength}</option>)}</select></label>
      <label><span className="label">How many</span>
        <select className="input" value={value.count} onChange={set("count")}><option value="">{usual?.count ? `Usual (${usual.count})` : "Auto"}</option>{counts.map((c) => <option key={c} value={c}>Up to {c}</option>)}</select></label>
      <div className="col-span-2 md:col-span-1"><span className="label">Only this part</span>
        <div className="flex items-center gap-1.5">
          <input className={`input ${badTime(value.from) ? "!border-bad" : ""}`} value={value.from} onChange={set("from")} placeholder="0:00" aria-label="From (minutes:seconds)" />
          <span className="text-mute">–</span>
          <input className={`input ${badTime(value.to) ? "!border-bad" : ""}`} value={value.to} onChange={set("to")} placeholder={duration ? fmt.dur(duration) : "end"} aria-label="To (minutes:seconds)" />
        </div></div>
    </div>
  );
}
