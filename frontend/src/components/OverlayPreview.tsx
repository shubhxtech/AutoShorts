// Live text layer drawn over the clean base video, so text edits are instant.
// Mirrors backend/autoshorts/render/captions.py + overlays.py (same canvas size, fonts and timings);
// the final MP4 is burned by the backend with the same settings on approval.
import { Fragment, RefObject, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { fontStack, useCaptionFonts } from "../captionFonts";
import { inScript, virtualWords, type CaptionScript, type Piece } from "../virtualCut";

export type OverlaySpec = {
  duration: number; fps: number; brand: string; caption_style: string; caption_font: string; emphasis: number[];
  caption_y_track: [number, number, string][]; hook: string; hook_seconds: number; hook_style?: string; headline: string; credit: string;
  credit_link: string; cta: string; cta_keyword: string; progress_bar: boolean; end_card: boolean;
  emoji: [number, string][]; panels: [number, number][]; key_words: string[];
} & Partial<LookValues>;
/** Everything a look controls. Mirrors KEYS in backend/autoshorts/looks.py. */
export type LookValues = {
  caption_style: string; brand: string; caption_accent2: string; caption_color: string; caption_font: string; caption_scale: number;
  caption_y: number | null; hook_style: string; hook_font: string; progress_bar: boolean; logo: string; logo_pos: string; logo_scale: number;
};
export type OverlayEdits = Partial<{
  hook: string; headline: string; cta: string; emoji: boolean; end_card: boolean; caption_edits: Record<string, string>; hide_captions: boolean; caption_script: CaptionScript | null;
} & LookValues>;
export type Word = [number, string, number, number, number];

export const STYLES: Record<string, { font: string; size: number; upper: boolean; maxWords: number; maxChars: number; lines: number; stroke: number; shadow: number; hl: string; pop: number; reveal?: boolean; capsEmph?: boolean; bg?: string; ink?: string; glow?: boolean; weight: number; stretch?: string }> = {
  clean: { font: "Avenir Next", size: 80, upper: false, maxWords: 3, maxChars: 20, lines: 1, stroke: 8, shadow: 6, hl: "emphasis", pop: 0.06, reveal: true, capsEmph: true, weight: 800 },
  chip: { font: "Avenir Next", size: 56, upper: false, maxWords: 2, maxChars: 16, lines: 1, stroke: 0, shadow: 0, hl: "none", pop: 0.05, bg: "rgba(58,58,58,.85)", weight: 600 },
  bold: { font: "Avenir Next", size: 88, upper: true, maxWords: 3, maxChars: 18, lines: 1, stroke: 9, shadow: 6, hl: "color", pop: 0.18, weight: 800 },
  karaoke: { font: "Avenir Next", size: 72, upper: false, maxWords: 6, maxChars: 26, lines: 2, stroke: 6, shadow: 5, hl: "box", pop: 0.08, weight: 800 },
  pop: { font: "Futura", size: 132, upper: true, maxWords: 2, maxChars: 12, lines: 1, stroke: 11, shadow: 7, hl: "color", pop: 0.3, weight: 800, stretch: "condensed" },
  boxed: { font: "Avenir Next", size: 76, upper: false, maxWords: 4, maxChars: 22, lines: 2, stroke: 0, shadow: 0, hl: "box_white", pop: 0.1, weight: 800 },
  minimal: { font: "Avenir Next", size: 62, upper: false, maxWords: 8, maxChars: 34, lines: 2, stroke: 0, shadow: 9, hl: "none", pop: 0, weight: 600 },
  focus: { font: "Avenir Next", size: 72, upper: false, maxWords: 6, maxChars: 26, lines: 2, stroke: 6, shadow: 5, hl: "fill", pop: 0, weight: 800 },
  single: { font: "Avenir Next", size: 138, upper: true, maxWords: 1, maxChars: 14, lines: 1, stroke: 10, shadow: 7, hl: "emphasis", pop: 0.22, weight: 800 },
  label: { font: "Avenir Next", size: 64, upper: false, maxWords: 4, maxChars: 22, lines: 1, stroke: 0, shadow: 0, hl: "box", pop: 0.06, bg: "#fff", ink: "#111111", weight: 800 },
  neon: { font: "Avenir Next", size: 80, upper: false, maxWords: 3, maxChars: 20, lines: 1, stroke: 0, shadow: 26, hl: "emphasis", pop: 0.08, glow: true, weight: 800 },
};
const NO_PUNCTUATION = ["bold", "pop", "clean", "single", "neon"];
/** Tall, thin fonts need a bigger hook. Mirrors NARROW in overlays.py. */
const NARROW: Record<string, number> = { "Anton-Regular": 1.25, "BebasNeue-Regular": 1.4, "Bangers-Regular": 1.2 };
const WEAK_END = new Set(["the", "a", "an", "and", "or", "but", "to", "of", "in", "on", "at", "for", "with", "my", "your", "our", "his", "her", "their", "is", "was", "so", "if", "as", "by", "from"]);
const GREEN = "#39FF7A";

const rgb = (hex: string, fallback = [255, 255, 255]) => /^#[0-9a-f]{6}$/i.test(hex || "") ? [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) : fallback;
/** Black or white, whichever reads better on this colour. */
export const inkOn = (hex: string) => { const [r, g, b] = rgb(hex, [255, 212, 0]); return 0.299 * r + 0.587 * g + 0.114 * b > 140 ? "#000" : "#fff"; };

/** One group of caption words, exactly as captions.py draws it. Used by the live preview and by the look gallery. */
export function CaptionWords({ texts, emph, active, look, pop = 1, onPointerDown }: {
  texts: string[]; emph: boolean[]; active: number; look: Partial<LookValues>; pop?: number; onPointerDown?: (e: React.PointerEvent) => void;
}) {
  const name = look.caption_style && STYLES[look.caption_style] ? look.caption_style : "clean";
  const st = STYLES[name];
  const k = look.caption_scale || 1;
  const brand = look.brand || "#FFD400";
  const ink = st.ink || look.caption_color || "#ffffff";
  const accent2 = look.caption_accent2 || GREEN;
  const stroke = st.stroke ? { WebkitTextStroke: `${st.stroke * 2 * k}px ${inkOn(ink)}`, paintOrder: "stroke fill" as const } : {};
  const shadow = st.glow ? { textShadow: `0 0 ${st.shadow * k}px ${brand}, 0 0 ${st.shadow * k}px ${brand}` } : st.shadow ? { textShadow: `0 4px ${st.shadow * 2}px rgba(0,0,0,0.7)` } : {};
  const shown = texts.map((t, i) => {
    const u = st.upper || (st.capsEmph && emph[i]) ? t.toUpperCase() : t;
    return NO_PUNCTUATION.includes(name) ? u.replace(/[,.;:]+$/, "") : u;
  });
  const stack = fontStack(look.caption_font, st.font);
  const { size: px, lines } = fitCaption(shown, st.weight, st.size * k, stack, st.lines);
  return (
    <div className={`whitespace-nowrap text-center ${onPointerDown ? "pointer-events-auto cursor-ns-resize" : ""}`}
      onPointerDown={onPointerDown}
      style={{ transform: `translateX(-20px) scale(${pop})`, font: `${st.weight} ${px}px ${stack}`, fontStretch: st.stretch, lineHeight: st.bg ? 1.3 : 1.15,
        ...(st.bg ? { background: st.bg, borderRadius: 16, padding: "10px 22px" } : {}) }}>
      {lines.map((line) => <div key={line[0]}>{line.map((i, at) => {
        const isEmph = emph[i], isActive = i === active;
        let color = ink, bg: string | undefined, size = 1;
        if (isEmph) { size = st.hl === "emphasis" ? 1.12 : 1.1; if (!st.ink) color = st.hl === "color" ? accent2 : brand; }
        if (isActive) {
          if (st.hl === "color") color = isEmph ? accent2 : brand;
          else if (st.hl === "box") { bg = brand; color = inkOn(brand); }
          else if (st.hl === "box_white") { bg = "#fff"; color = "#000"; }
        }
        if (st.hl === "fill" && i > active) color = `rgb(${rgb(ink).map((c) => Math.round(c * 0.45 + 60)).join(",")})`;
        return (
          <Fragment key={i}>{at > 0 && " "}<span style={{ color, fontSize: `${size}em`, opacity: st.reveal && active >= 0 && i > active ? 0 : 1,
            ...(bg ? { background: bg, borderRadius: 16, padding: "0 12px", margin: "0 -12px", position: "relative" as const } : { ...stroke, ...shadow }) }}>{shown[i]}</span></Fragment>
        );
      })}</div>)}
    </div>
  );
}

const SAFE_W = 840;      // keep clear of the buttons on the right; same as CaptionTrack.safe_w

/** Mirrors CaptionTrack._sprite: greedy lines, and a smaller size until they fit in as many as the style allows. */
function fitCaption(texts: string[], weight: number, size: number, stack: string, maxLines: number) {
  let lines: number[][] = [];
  for (let k = 0; k < 6; k++) {
    const font = `${weight} ${size}px ${stack}`, space = textWidth(" ", font);
    lines = [[]];
    let w = 0;
    texts.forEach((t, i) => {
      const tw = textWidth(t, font), cur = lines[lines.length - 1];
      if (cur.length && w + space + tw > SAFE_W) { lines.push([i]); w = tw; } else { w += (cur.length ? space : 0) + tw; cur.push(i); }
    });
    if (lines.length <= maxLines && lines.every((l) => textWidth(l.map((i) => texts[i]).join(" "), font) <= SAFE_W)) break;
    if (k < 5) size *= 0.88;
  }
  return { size, lines: lines.filter((l) => l.length) };
}

export function captionChunks(words: Word[], st: (typeof STYLES)[string]) {
  const out: { idx: number[]; start: number; end: number }[] = [];
  let cur: number[] = [];
  let chars = 0, before = -1;                      // the last word that is actually shown
  const limit = st.maxWords * st.lines;
  words.forEach((w, i) => {
    if (!w[1].trim()) return;
    const gap = before >= 0 ? w[2] - words[before][3] : 0;
    before = i;
    const full = cur.length >= limit || chars + w[1].length > st.maxChars * st.lines;
    const last = cur.length ? words[cur[cur.length - 1]][1] : "";
    if (cur.length && (full || gap > 0.35 || /[.!?…।]$/.test(last) || (cur.length >= 2 && /[,;:]$/.test(last)))) {
      let carry: number[] = [];
      if (full && cur.length > 1 && WEAK_END.has(words[cur[cur.length - 1]][1].toLowerCase().replace(/[^\w']/g, ""))) carry = [cur.pop()!];
      out.push({ idx: cur, start: words[cur[0]][2], end: words[cur[cur.length - 1]][3] });
      cur = carry;
      chars = cur.reduce((n, j) => n + words[j][1].length + 1, 0);
    }
    cur.push(i);
    chars += w[1].length + 1;
  });
  if (cur.length) out.push({ idx: cur, start: words[cur[0]][2], end: words[cur[cur.length - 1]][3] });
  for (let k = 0; k < out.length - 1; k++) out[k].end = Math.min(out[k].end + 0.25, out[k + 1].start);
  if (out.length) out[out.length - 1].end += 0.4;
  return out;
}

function keyWord(text: string, prefer: Set<string>) {
  const stop = new Set(["the", "a", "an", "and", "or", "but", "to", "of", "in", "on", "at", "for", "with", "is", "are", "was", "you", "your", "this", "that", "it", "i", "my", "we", "they", "why", "how", "what", "never", "just", "most", "people"]);
  const ws = text.split(/\s+/).map((w) => w.replace(/[,.!?:;"']/g, "").toLowerCase());
  const num = ws.find((w) => /\d/.test(w));
  if (num) return num;
  const p = ws.find((w) => prefer.has(w) && !stop.has(w));
  if (p) return p;
  return ws.filter((w) => w && !stop.has(w)).sort((a, b) => b.length - a.length)[0] || "";
}

const backOut = (x: number, s = 1.6) => { x = Math.max(0, Math.min(1, x)) - 1; return x * x * ((s + 1) * x + s) + 1; };
const easeOut = (x: number) => 1 - Math.pow(1 - Math.max(0, Math.min(1, x)), 3);

export function useVideoTime(video: RefObject<HTMLVideoElement>) {
  const [t, setT] = useState(0);
  useEffect(() => {
    let raf = 0;
    const loop = () => { setT(video.current?.currentTime || 0); raf = requestAnimationFrame(loop); };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [video]);
  return t;
}

export function OverlayPreview({ spec, words: allWords, edits, video, onDragCaption, clock, pieces }: {
  spec: OverlaySpec; words: Word[]; edits: OverlayEdits; video: RefObject<HTMLVideoElement>;
  onDragCaption?: (y: number) => void;
  /** Virtual-cut clock: the hook, progress bar and end card follow the edited timeline, captions follow the footage. */
  clock?: RefObject<{ v: number; dur: number }>;
  /** The virtual cut. Captions are regrouped around it, exactly as the final render does. */
  pieces?: Piece[];
}) {
  const t = useVideoTime(video);
  const tv = clock?.current ? clock.current.v : t;
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0.3);
  // Measure before the first paint (the observer alone fires a frame late, and the player now resizes itself).
  useLayoutEffect(() => {
    const el = box.current?.parentElement;
    if (!el) return;
    setScale(el.clientWidth / 1080);
    const ro = new ResizeObserver(() => setScale(el.clientWidth / 1080));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const s = { ...spec, ...Object.fromEntries(Object.entries(edits).filter(([, v]) => v !== undefined && v !== null)) } as OverlaySpec & OverlayEdits;
  const st = STYLES[s.caption_style || "clean"] || STYLES.clean;
  useCaptionFonts([s.caption_font, s.hook_font]);
  const brand = s.brand || "#FFD400";
  const ew = edits.caption_edits || {};
  const textOf = (w: Word) => ew[String(w[0])] ?? w[1];
  const script = edits.caption_script;
  const { words, at } = useMemo(() => {
    const cut = pieces ? virtualWords(allWords, pieces) : { words: allWords, at: allWords.map((_, i) => i) };
    return { words: inScript(cut.words, script), at: cut.at };
  }, [allWords, pieces, script]);
  const tc = pieces ? tv : t;                  // the clock the caption times are on
  const chunks = useMemo(() => captionChunks(words, st), [words, st]);
  const emph = useMemo(() => new Set(spec.emphasis || []), [spec.emphasis]);
  const stress = useMemo(() => (script?.stress ? new Set(script.stress) : null), [script]);
  const d = clock?.current?.dur || spec.duration;

  // caption vertical position
  let capY = 0.68;
  if ((s.caption_y ?? -1) > 0) capY = s.caption_y!;            // negative = follow the speaker's face
  else if (spec.caption_y_track?.length) {
    let lo = 0;
    for (let k = 0; k < spec.caption_y_track.length; k++) { if (spec.caption_y_track[k][0] <= t) lo = k; else break; }
    capY = spec.caption_y_track[lo][1];
  }
  const split = Math.abs(capY - 0.5) < 0.05;
  const inPanel = (spec.panels || []).some(([a, b]) => a <= t && t <= b);

  const ci = chunks.findIndex((c) => c.start - 0.05 <= tc && tc < c.end);
  const ch = ci >= 0 ? chunks[ci] : null;
  let active = -1;
  if (ch) ch.idx.forEach((i) => { if (words[i][2] - 0.04 <= tc) active = i; });
  const age = ch ? tc - ch.start : 1;
  let pop = 1;
  if (st.pop && age < 0.16) { const k = age / 0.16; pop = k < 0.6 ? 0.78 + (1 + st.pop - 0.78) * (k / 0.6) : 1 + st.pop * (1 - (k - 0.6) / 0.4); }

  const strokeCss = (w: number) => ({ WebkitTextStroke: `${w * 2}px #000`, paintOrder: "stroke fill" as const });
  const shadowCss = (sh: number) => sh ? { textShadow: `0 4px ${sh * 2}px rgba(0,0,0,0.7)` } : {};

  // drag to move captions
  function startDrag(e: React.PointerEvent) {
    if (!onDragCaption) return;
    const host = box.current!.parentElement!.getBoundingClientRect();
    const move = (ev: PointerEvent) => onDragCaption(Math.max(0.12, Math.min(0.86, (ev.clientY - host.top) / host.height)));
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    e.preventDefault();
  }

  const hookStyle = s.hook_style || spec.hook_style || "native";
  const hookOn = !!s.hook && tv < (spec.hook_seconds || 0);
  const hookOut = 1 - easeOut((tv - ((spec.hook_seconds || 0) - 0.2)) / 0.2);
  const title = fontStack(s.hook_font, "Avenir Next");
  const bigHook = Math.round(hookSize(s.hook || "") * (NARROW[s.hook_font || ""] || 1));
  const headLines = s.headline ? balancedLines(s.headline, `700 40px ${title}`, 820, 2) : [];
  const kw = keyWord(s.hook || "", new Set((spec.key_words || []).map((x) => x.toLowerCase())));

  return (
    <div ref={box} className="pointer-events-none absolute left-0 top-0 origin-top-left select-none" style={{ width: 1080, height: 1920, transform: `scale(${scale})` }}>
      {s.progress_bar && d > 0 && (
        <div className="absolute left-0 top-0 h-[10px] w-full bg-black/50"><div className="h-full" style={{ width: `${Math.min(100, (tv / d) * 100)}%`, background: brand }} /></div>
      )}

      {hookOn && hookStyle !== "none" && (
        // Mirrors overlays.py _make_hook: top-anchored at HOOK_TOP, readable on frame 0, balanced lines.
        <div className="absolute inset-x-0 flex flex-col items-center" style={{ top: split ? 178 : 204, opacity: Math.max(0, hookOut) }}>
          {hookStyle === "bold" ? (
            <div className="text-center text-white" style={{ font: `800 ${bigHook}px ${title}`, lineHeight: 1.02, ...strokeCss(8), ...shadowCss(12) }}>
              {balancedLines(s.hook || "", `800 ${bigHook}px ${title}`, 920, 2).map((line, li) => (
                <div key={li}>{line.split(" ").map((w, i) => (
                  <span key={i} style={w.replace(/[,.!?:;"']/g, "").toLowerCase() === kw ? { color: brand } : undefined}>{w}{" "}</span>
                ))}</div>
              ))}
            </div>
          ) : (
            balancedLines(s.hook || "", `700 ${nativeHookSize(s.hook || "")}px ${title}`, 880, 3).map((line, li) => (
              <div key={li} className="rounded-[18px] text-center" style={{
                font: `700 ${nativeHookSize(s.hook || "")}px ${title}`, lineHeight: 1.18, padding: "11px 26px",
                background: hookStyle === "dark" ? "rgba(0,0,0,0.7)" : "#fff", color: hookStyle === "dark" ? "#fff" : "#0e0e0e" }}>{line}</div>
            ))
          )}
          {s.credit && <div className="mt-3 text-white" style={{ font: `600 34px "Avenir Next", system-ui`, textShadow: "0 2px 8px rgba(0,0,0,.8)" }}>🎙 {s.credit}</div>}
        </div>
      )}
      {(!hookOn || hookStyle === "none") && s.headline && !inPanel && tv < d - (s.end_card ? 1.9 : 0) && (
        <div className="absolute inset-x-0 top-[174px] flex flex-col items-center" style={{ opacity: hookOn || hookStyle === "none" ? 1 : easeOut((tv - (spec.hook_seconds || 0)) / 0.3) }}>
          {headLines.map((line, li) => (
            <div key={li} className="rounded-[13px] text-center" style={{ font: `700 40px ${title}`, lineHeight: 1.18, padding: "7px 18px",
              background: hookStyle === "native" ? "rgba(255,255,255,0.94)" : "rgba(0,0,0,0.67)", color: hookStyle === "native" ? "#0e0e0e" : "#fff" }}>{line}</div>
          ))}
        </div>
      )}

      {s.logo && !inPanel && (s.logo_pos === "bottom-left" || !hookOn || hookStyle === "none") && (
        // Mirrors overlays.py _draw_logo: fits 260 x 110, waits for the hook, sits below the headline.
        <img src={`/media/brand/${s.logo}`} alt="" className="absolute" style={{
          maxWidth: 260 * (s.logo_scale || 1), maxHeight: 110 * (s.logo_scale || 1), width: 260 * (s.logo_scale || 1), height: 110 * (s.logo_scale || 1), objectFit: "contain",
          objectPosition: s.logo_pos === "bottom-left" ? "left bottom" : s.logo_pos === "top-right" ? "right top" : "left top",
          ...(s.logo_pos === "top-right" ? { right: 48 } : { left: 48 }),
          ...(s.logo_pos === "bottom-left" ? { bottom: 360 } : { top: 170 + (headLines.length ? headLines.length * 61 + 8 : 0) }) }} />
      )}

      {ch && !s.hide_captions && (
        // Full-width row so the text wraps at the same width as the final render (an absolutely
        // positioned box at left:50% would shrink to half the frame).
        <div className="absolute inset-x-0 flex justify-center" style={{ top: 1920 * capY, transform: "translateY(-50%)" }}>
        <CaptionWords texts={ch.idx.map((i) => textOf(words[i]))} emph={ch.idx.map((i) => (stress ? stress.has(words[i][0]) : emph.has(at[i])))} active={ch.idx.indexOf(active)}
          look={s} pop={pop} onPointerDown={onDragCaption ? startDrag : undefined} />
        </div>
      )}

      {edits.emoji !== false && (spec.emoji || []).map(([et, e]) => {
        const a = t - et;
        if (a < 0 || a > 0.9) return null;
        return <div key={et} className="absolute left-1/2" style={{ top: 1920 * capY - 280 - 20 * a, fontSize: 150, transform: `translateX(-50%) scale(${0.4 + 0.75 * backOut(a / 0.25)})`, opacity: 1 - easeOut((a - 0.7) / 0.2) }}>{e}</div>;
      })}

      {s.cta_keyword && tv >= d - 2.4 ? (
        <div className="absolute inset-x-0 flex justify-center" style={{ top: 1920 * 0.62, transform: "translateY(-50%)" }}>
          <div className="rounded-[10px] bg-[#121212]/95 px-10 py-7 text-center text-white shadow-2xl" style={{ transform: `scale(${tv - (d - 2.4) > 0.35 ? 1 + 0.025 * Math.sin(tv * 9) : 0.5 + 0.5 * backOut((tv - (d - 2.4)) / 0.35)})`, font: `800 78px "Avenir Next", system-ui` }}>
            💬 COMMENT<div className="mt-3 rounded-[18px] px-8 py-2" style={{ background: "#e8342b", fontSize: 84 }}>{s.cta_keyword.toUpperCase()}</div>
          </div>
        </div>
      ) : s.end_card && tv >= d - 1.9 ? (
        <div className="absolute inset-x-0 top-[576px] flex flex-col items-center gap-[18px]" style={{ opacity: Math.min(1, backOut((tv - (d - 1.9)) / 0.3)) }}>
          {s.cta && <div className="rounded-[24px] px-9 py-4" style={{ background: brand, color: inkOn(brand), font: `800 58px "Avenir Next", system-ui` }}>{s.cta}</div>}
          {s.credit && <div className="rounded-[18px] bg-black/75 px-7 py-3 text-center text-white" style={{ font: `600 38px "Avenir Next", system-ui` }}>🎙 Full episode: {s.credit}{s.credit_link && <div className="text-[30px] text-[#c8c8c8]">{s.credit_link}</div>}</div>}
        </div>
      ) : null}
    </div>
  );
}

function hookSize(text: string) {
  const n = text.trim().replace(/\.$/, "").length;
  return n <= 26 ? 84 : n <= 40 ? 76 : n <= 56 ? 66 : 58;
}

function nativeHookSize(text: string) {
  const n = text.trim().replace(/\.$/, "").length;
  return n <= 30 ? 72 : n <= 48 ? 64 : 56;
}

let measureCtx: CanvasRenderingContext2D | null = null;
function textWidth(text: string, font: string) {
  measureCtx ||= document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 30;
  measureCtx.font = font;
  return measureCtx.measureText(text).width;
}

/** Mirrors overlays.py balanced_lines: fewest lines that fit, widths as even as possible. */
export function balancedLines(text: string, font: string, maxW: number, maxLines = 3): string[] {
  const words = text.trim().replace(/\.$/, "").split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const wOf = (a: number, b: number) => textWidth(words.slice(a, b).join(" "), font);
  const n = words.length;
  if (n === 1 || wOf(0, n) <= maxW) return [words.join(" ")];
  let best: { score: number; lines: string[] } | null = null;
  if (maxLines >= 2) for (let k = 1; k < n; k++) {
    const a = wOf(0, k), b = wOf(k, n);
    if (a <= maxW && b <= maxW && (!best || Math.max(a, b) < best.score)) best = { score: Math.max(a, b), lines: [words.slice(0, k).join(" "), words.slice(k).join(" ")] };
  }
  if (!best && maxLines >= 3) for (let a = 1; a < n - 1; a++) for (let b = a + 1; b < n; b++) {
    const ws = [wOf(0, a), wOf(a, b), wOf(b, n)];
    if (ws.every((x) => x <= maxW) && (!best || Math.max(...ws) < best.score))
      best = { score: Math.max(...ws), lines: [words.slice(0, a).join(" "), words.slice(a, b).join(" "), words.slice(b).join(" ")] };
  }
  if (best) return best.lines;
  const out: string[] = [];                      // still too long: greedy
  let cur = "";
  for (const w of words) { const nx = cur ? `${cur} ${w}` : w; if (cur && textWidth(nx, font) > maxW) { out.push(cur); cur = w; } else cur = nx; }
  if (cur) out.push(cur);
  return out.slice(0, maxLines);
}
