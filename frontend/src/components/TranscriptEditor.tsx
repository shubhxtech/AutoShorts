import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pencil, RotateCcw, Scissors, Undo2 } from "lucide-react";
import type { Clip } from "../api";
import type { VirtualPlayer } from "../hooksVirtual";
import { inScript, isPlaying, toVirtual, type CaptionScript } from "../virtualCut";
import { useToast } from "./ui";

/** Edit the video by editing its words: select some and delete them, and that footage is gone from the clip. */
export function TranscriptEditor({ clip, vp, edits, onEdit, disabled, script }: {
  clip: Clip; vp: VirtualPlayer; edits: Record<string, string>; onEdit: (next: Record<string, string>) => void; disabled?: boolean; script?: CaptionScript | null;
}) {
  const toast = useToast();
  const words = useMemo(() => inScript(clip.words || [], script), [clip.words, script]);
  const [sel, setSel] = useState<[number, number] | null>(null);        // anchor, focus (positions in `words`)
  const [typing, setTyping] = useState<number | null>(null);
  const [now, setNow] = useState(-1);
  const dragging = useRef(false);
  const box = useRef<HTMLDivElement>(null);
  const [from, to] = sel ? [Math.min(...sel), Math.max(...sel)] : [-1, -1];
  const kept = words.map((w) => isPlaying(w, vp.pieces));
  const allCut = sel !== null && kept.slice(from, to + 1).every((k) => !k);

  useEffect(() => { setSel(null); setTyping(null); }, [clip.id]);

  // Follow the playback.
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const t = vp.clock.current.base;
      setNow(words.findIndex((w) => t >= w[2] - 0.04 && t < w[3] + 0.04));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [words, vp.clock]);

  const cut = useCallback(() => {
    if (!sel || disabled) return;
    if (!vp.cutWords(from, to)) toast("info", "That would leave almost nothing of the clip.");
    setSel(null);
  }, [sel, from, to, vp, disabled, toast]);

  // Delete removes the selected words. Captured first, so the timeline doesn't also act on its own selection.
  useEffect(() => {
    if (!sel) return;
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest?.("input, textarea, select")) return;
      if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopImmediatePropagation(); if (!allCut) cut(); }
      else if (e.key === "Escape") setSel(null);
    };
    const away = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setSel(null); };
    window.addEventListener("keydown", key, true);
    window.addEventListener("pointerdown", away);
    return () => { window.removeEventListener("keydown", key, true); window.removeEventListener("pointerdown", away); };
  }, [sel, allCut, cut]);

  useEffect(() => {
    const up = () => { dragging.current = false; };
    window.addEventListener("pointerup", up);
    return () => window.removeEventListener("pointerup", up);
  }, []);

  function pick(i: number, extend: boolean) {
    setSel((s) => (extend && s ? [s[0], i] : [i, i]));
    if (!extend) { const v = toVirtual(words[i][2] + 0.01, vp.pieces)[0]; if (v !== undefined) vp.seek(v); }
  }

  if (!words.length) return <p className="text-sm text-dim">No speech in this clip.</p>;
  return (
    <div ref={box}>
      <div className="mb-2 flex min-h-[30px] flex-wrap items-center gap-1.5 text-xs">
        {sel ? (
          <>
            {allCut
              ? <button type="button" className="btn-outline !px-2.5 !py-1 text-xs" disabled={disabled} onClick={() => { vp.restoreWords(from, to); setSel(null); }}><RotateCcw size={12} /> Put back</button>
              : <button type="button" className="btn-danger !px-2.5 !py-1 text-xs" disabled={disabled} onClick={cut}><Scissors size={12} /> Cut {to > from ? `${to - from + 1} words` : "word"} <kbd>⌫</kbd></button>}
            {from === to && !allCut && <button type="button" className="btn-outline !px-2.5 !py-1 text-xs" onClick={() => { setTyping(from); setSel(null); }}><Pencil size={12} /> Fix spelling</button>}
          </>
        ) : <span className="text-mute">Drag over words and press Delete to cut them from the video. Double-click a word to fix its spelling.</span>}
        {vp.canUndo && <button type="button" className="btn-ghost ml-auto !px-2 !py-1 text-xs" onClick={vp.undo}><Undo2 size={12} /> Undo cut</button>}
      </div>
      <p className="select-none rounded-xl border border-line p-3 text-[15px] leading-8" data-transcript>
        {words.map((w, i) => {
          const key = String(w[0]);
          const text = edits[key] ?? w[1];
          if (typing === i) return (
            <input key={i} autoFocus className="input !inline-block !w-32 !px-1.5 !py-0.5" defaultValue={text}
              onFocus={(e) => e.target.select()}
              onBlur={(e) => { setTyping(null); if (e.target.value !== text) onEdit({ ...edits, [key]: e.target.value }); }}
              onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} />
          );
          const on = i >= from && i <= to;
          return (
            <button key={i} type="button" aria-pressed={on} title={kept[i] ? undefined : "Cut from the video"}
              onPointerDown={(e) => { dragging.current = true; pick(i, e.shiftKey); }}
              onPointerEnter={() => { if (dragging.current) setSel((s) => (s ? [s[0], i] : [i, i])); }}
              onClick={(e) => { if (e.detail === 0) pick(i, e.shiftKey); }}        /* keyboard */
              onDoubleClick={() => { if (kept[i]) { setTyping(i); setSel(null); } }}
              className={`rounded px-[3px] ${on ? "bg-brand text-brand-ink" : i === now ? "bg-hover" : "hover:bg-hover"} ${
                kept[i] ? (edits[key] !== undefined ? `underline ${on ? "" : "text-brand"}` : "") : `line-through opacity-60 ${on ? "" : "text-mute"}`}`}>{text || "·"}</button>
          );
        })}
      </p>
    </div>
  );
}
