import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Laugh, Pause, Play, Scissors, Search, Sparkles, X } from "lucide-react";
import { api, fmt } from "../api";
import { Card, useToast } from "./ui";

type Sentence = { i: number; s: number; e: number; text: string; latin?: string; energy: number; laughs: number; speaker?: string };
export type Transcript = { duration: number; sentences: Sentence[]; energy: number[]; hop: number; laughs: number[]; min_s: number; media_url: string };

const MAX = 180;
/** Loose spelling, so "paisa", "paisaa" and "PAISA," all match, and so do Hinglish spellings of a Hindi word. */
const fold = (t: string) => t.toLowerCase().normalize("NFKC").replace(/[^\p{L}\p{M}\p{N}\s]/gu, "").replace(/w/g, "v").replace(/z/g, "j").replace(/ph/g, "f").replace(/ee/g, "i").replace(/oo/g, "u")
  .replace(/([a-z])\1+/g, "$1").replace(/\s+/g, " ").trim();

const Line = memo(function Line({ x, on, hit, current, clipped, playing, onDown, onOver, onPlay }: {
  x: Sentence; on: boolean; hit: boolean; current: boolean; clipped: boolean; playing: boolean;
  onDown: (i: number, extend: boolean) => void; onOver: (i: number) => void; onPlay: (t: number) => void;
}) {
  return (
    <div data-i={x.i} className={`flex gap-3 border-l-2 py-1 pl-2 pr-2 text-sm ${clipped ? "border-good" : "border-transparent"} ${on ? "bg-brand/20" : hit ? "bg-warn/15" : "hover:bg-hover"} ${current ? "ring-1 ring-inset ring-warn" : ""}`}>
      <button type="button" className={`tabular w-14 shrink-0 text-left text-xs ${playing ? "text-brand" : "text-mute hover:text-ink"}`} title="Play from here" onClick={() => onPlay(x.s)}>{fmt.dur(x.s)}</button>
      <button type="button" aria-pressed={on} className="flex-1 cursor-pointer select-none text-left" onPointerDown={(e) => { if (e.button === 0 && e.pointerType !== "touch") onDown(x.i, e.shiftKey); }}
        onClick={(e) => { if ((e.nativeEvent as PointerEvent).pointerType === "touch") onDown(x.i, true); }} onPointerEnter={(e) => { if (e.buttons === 1) onOver(x.i); }}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onDown(x.i, e.shiftKey); } }}>{x.text}</button>
      {x.laughs > 0 && <Laugh size={14} className="mt-0.5 shrink-0 text-warn" aria-label="laughter" />}
    </div>
  );
});

/** The whole transcript: search it, listen to it, drag across a passage and make it a clip. */
export function TranscriptPicker({ videoId, transcript, moments, onMade, onAsk }: {
  videoId: number; transcript: Transcript | null; moments: { start_s: number; end_s: number }[]; onMade: () => void; onAsk?: (topic: string) => void;
}) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);                                        // which match we're on
  const [sel, setSel] = useState<[number, number] | null>(null);          // first and last sentence picked
  const [hook, setHook] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const anchor = useRef(0);
  const stopAt = useRef<number | null>(null);

  const lines = transcript?.sentences || [];
  const index = useMemo(() => lines.map((x) => fold(x.text) + "\n" + (x.latin ? fold(x.latin) : "")), [lines]);
  const hits = useMemo(() => {
    const f = fold(q);
    return f.length < 2 ? [] : lines.filter((_, k) => index[k].includes(f)).map((x) => x.i);
  }, [q, index, lines]);
  const hitSet = useMemo(() => new Set(hits), [hits]);
  const clipped = useMemo(() => new Set(lines.filter((x) => moments.some((m) => x.s < m.end_s - 0.1 && x.e > m.start_s + 0.1)).map((x) => x.i)), [lines, moments]);

  const show = useCallback((i: number) => list.current?.querySelector(`[data-i="${i}"]`)?.scrollIntoView({ block: "center" }), []);
  useEffect(() => { setAt(0); if (hits.length) show(hits[0]); }, [hits, show]);
  const step = (d: number) => { if (!hits.length) return; const n = (at + d + hits.length) % hits.length; setAt(n); show(hits[n]); };

  // Click picks a line, dragging or shift-click extends it, clicking the only picked line lets go.
  const down = useCallback((i: number, extend: boolean) => setSel((cur) => {
    if (extend && cur) return [Math.min(anchor.current, i), Math.max(anchor.current, i)];
    anchor.current = i;
    return cur && cur[0] === i && cur[1] === i ? null : [i, i];
  }), []);
  const over = useCallback((i: number) => setSel([Math.min(anchor.current, i), Math.max(anchor.current, i)]), []);
  const play = useCallback((t: number, until: number | null = null) => {
    const v = video.current;
    if (!v) return;
    stopAt.current = until;
    v.currentTime = t;
    v.play().catch(() => {});
  }, []);
  const playFrom = useCallback((t: number) => play(t), [play]);

  const picked = sel ? lines.filter((x) => x.i >= sel[0] && x.i <= sel[1]) : [];
  const range = picked.length ? { start: picked[0].s, end: picked[picked.length - 1].e } : null;
  const secs = range ? range.end - range.start : 0;
  const problem = !range ? "" : secs < (transcript?.min_s ?? 12) ? `Pick at least ${transcript?.min_s ?? 12} seconds: drag further or shift-click a later line` : secs > MAX ? "Pick 3 minutes at most" : "";

  async function make() {
    if (!range || problem || busy) return;
    setBusy(true);
    try {
      await api.post("/moments/custom", { video_id: videoId, start: range.start, end: range.end, hook });
      toast("ok", hook.trim() ? "Making your clip. It will appear under Clips." : "Making your clip and writing a hook for it. It will appear under Clips.");
      setSel(null); setHook(""); onMade();
    } catch (e) { toast("err", (e as Error).message); } finally { setBusy(false); }
  }

  return (
    <Card title="Transcript" actions={transcript && (
      <form className="flex items-center gap-1" onSubmit={(e) => { e.preventDefault(); step(1); }}>
        <span className="relative"><Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-mute" />
          <input className="input !w-56 !py-1.5 !pl-8" placeholder="Search what was said…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") setQ(""); if (e.key === "Enter" && e.shiftKey) { e.preventDefault(); step(-1); } }} /></span>
        {hits.length > 0 && <>
          <span className="tabular px-1 text-xs text-dim">{at + 1} of {hits.length}</span>
          <button type="button" className="btn-ghost !p-1" aria-label="Previous match" onClick={() => step(-1)}><ChevronUp size={15} /></button>
          <button className="btn-ghost !p-1" aria-label="Next match"><ChevronDown size={15} /></button>
        </>}
      </form>)}>
      {!transcript ? <div className="text-sm text-dim">Available after transcription.</div> : (
        <>
          <p className="mb-3 text-xs text-mute">Drag across the lines you want (on a phone, tap the first and the last), then make them a clip. Click a time to listen. A green edge marks parts that already have a clip.</p>
          {fold(q).length >= 2 && !hits.length && (
            <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-line px-3 py-2 text-sm">
              <span className="text-dim">Nobody says exactly that.</span>
              {onAsk && <button type="button" className="btn-outline !py-1 text-xs" onClick={() => onAsk(q.trim())}><Sparkles size={13} /> Look for clips about “{q.trim()}”</button>}
            </div>
          )}
          <div className={transcript.media_url ? "grid gap-4 lg:grid-cols-[minmax(0,1fr)_240px]" : ""}>
            <div ref={list} className="max-h-[560px] overflow-y-auto">
              {lines.map((x) => <Line key={x.i} x={x} on={!!sel && x.i >= sel[0] && x.i <= sel[1]} hit={hitSet.has(x.i)} current={hits[at] === x.i} clipped={clipped.has(x.i)}
                playing={now === x.i} onDown={down} onOver={over} onPlay={playFrom} />)}
            </div>
            {transcript.media_url && (
              <video ref={video} src={transcript.media_url} controls preload="metadata" playsInline className="w-full self-start rounded-xl bg-black"
                onPlay={() => setPlaying(true)} onPause={() => { setPlaying(false); stopAt.current = null; }}
                onTimeUpdate={(e) => {
                  const t = e.currentTarget.currentTime;
                  setNow(lines.find((x) => x.s <= t && t < x.e)?.i ?? -1);
                  if (stopAt.current !== null && t >= stopAt.current) e.currentTarget.pause();
                }} />
            )}
          </div>
          {range && (
            <div className="sticky bottom-3 z-10 mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-raised px-3 py-2 text-sm shadow-xl">
              <span className="tabular">{fmt.dur(range.start)} – {fmt.dur(range.end)} <b>{Math.round(secs)}s</b></span>
              {transcript.media_url && <button type="button" className="btn-ghost !px-2 !py-1 text-xs" onClick={() => (playing ? video.current?.pause() : play(range.start, range.end))}>
                {playing ? <Pause size={13} /> : <Play size={13} />} {playing ? "Pause" : "Listen"}</button>}
              {problem ? <span className="flex-1 text-xs text-warn">{problem}</span> : (
                <input className="input min-w-[160px] flex-1 !py-1.5" maxLength={70} placeholder="Hook (leave empty to have one written)" value={hook} onChange={(e) => setHook(e.target.value)} onKeyDown={(e) => e.key === "Enter" && make()} />)}
              <button type="button" className="btn-primary !py-1.5" onClick={make} disabled={!!problem || busy}><Scissors size={14} /> Make clip</button>
              <button type="button" className="btn-ghost !p-1.5" aria-label="Clear the selection" onClick={() => setSel(null)}><X size={15} /></button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
