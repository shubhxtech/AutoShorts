import { useEffect, useMemo, useState } from "react";
import { Check, Pencil, Sparkles, Trash2 } from "lucide-react";
import { useCaptionFonts } from "../captionFonts";
import { useApi } from "../hooks";
import { captionChunks, CaptionWords, STYLES, type LookValues, type Word } from "./OverlayPreview";
import { Modal } from "./ui";

export type Look = { id: string; name: string; note: string; values: LookValues; preset: string; mine?: boolean };
export type FontChoice = { id: string; name: string; devanagari: boolean; custom: boolean };
export type Brand = { logo: string; logo_pos: string; logo_scale: number; color: string; font: string; everywhere: boolean };
export type LookCatalog = { looks: Look[]; auto: LookValues; default: string; brand: Brand; fonts: FontChoice[] };

export const useLooks = () => useApi<LookCatalog>("/looks");
export const lookName = (c: LookCatalog | null, id?: string) => (!id || id === "auto" ? "Auto" : c?.looks.find((l) => l.id === id)?.name || "Auto");

const STEP = 0.42;
const sample = (text: string): Word[] => text.split(" ").map((w, i) => [i, w, i * STEP, i * STEP + STEP - 0.02, 1]);
const LATIN = sample("This one habit changed everything");
const HINDI = sample("इस एक आदत ने सब बदल दिया");

/** Time that moves in steps, shared by all the cards of a gallery. Still when you've asked for less motion. */
function useBeat() {
  const [n, setN] = useState(2);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = window.setInterval(() => setN((x) => x + 1), STEP * 1000);
    return () => window.clearInterval(t);
  }, []);
  return n;
}

const VIEW = 900;        // the part of the 1080-wide frame a card shows

export function LookCard({ look, beat, poster, width = 176 }: { look: Partial<LookValues>; beat: number; poster?: string; width?: number }) {
  const words = look.caption_font === "Mukta-ExtraBold" ? HINDI : LATIN;
  const st = STYLES[look.caption_style || "clean"] || STYLES.clean;
  const chunks = useMemo(() => captionChunks(words, st), [words, st]);
  const now = beat % words.length;
  const ch = chunks.find((c) => c.idx.includes(now)) || chunks[0];
  return (
    <div className="relative overflow-hidden bg-[#22252b]" style={{ height: width * 0.62 }}>
      {poster ? <img src={poster} alt="" className="absolute inset-0 h-full w-full object-cover opacity-80" style={{ objectPosition: "50% 66%" }} />
        : <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_50%_0%,#59616e,#1c1e23)]" />}
      <div className="absolute left-1/2 top-1/2 flex items-center justify-center" style={{ width: 1080, transform: `translate(-50%, -50%) scale(${width / VIEW}) translateX(20px)` }}>
        <CaptionWords texts={ch.idx.map((i) => words[i][1])} emph={ch.idx.map((i) => i === 2)} active={ch.idx.indexOf(now)} look={look} />
      </div>
    </div>
  );
}

/** All the looks as moving samples. Pick one. */
export function LookGallery({ catalog, value, onPick, poster, auto = true, onRename, onDelete }: {
  catalog: LookCatalog; value: string; onPick: (look: Look | null) => void; poster?: string; auto?: boolean;
  onRename?: (l: Look) => void; onDelete?: (l: Look) => void;
}) {
  const beat = useBeat();
  useCaptionFonts(catalog.looks.map((l) => l.values.caption_font));
  const mine = catalog.looks.filter((l) => l.mine);
  const card = (l: Look) => (
    <div key={l.id} className="group relative">
      <button type="button" onClick={() => onPick(l)} aria-pressed={value === l.id} title={l.note}
        className={`w-full overflow-hidden rounded-xl border text-left transition-colors ${value === l.id ? "border-brand ring-1 ring-brand" : "border-line hover:border-mute"}`}>
        <LookCard look={l.values} beat={beat} poster={poster} />
        <span className="flex items-center gap-1.5 px-3 pt-2 text-sm font-medium">{l.name}{value === l.id && <Check size={14} className="text-brand" />}</span>
        <span className="block truncate px-3 pb-2.5 text-xs text-mute">{l.note}</span>
      </button>
      {l.mine && (onRename || onDelete) && (
        <span className="absolute right-1.5 top-1.5 flex gap-1 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100">
          {onRename && <button type="button" className="rounded-lg bg-black/70 p-1.5 text-white" aria-label={`Rename ${l.name}`} onClick={() => onRename(l)}><Pencil size={13} /></button>}
          {onDelete && <button type="button" className="rounded-lg bg-black/70 p-1.5 text-white" aria-label={`Delete ${l.name}`} onClick={() => onDelete(l)}><Trash2 size={13} /></button>}
        </span>
      )}
    </div>
  );
  const grid = "grid grid-cols-[repeat(auto-fill,minmax(170px,1fr))] gap-3";
  return (
    <div className="space-y-5">
      {mine.length > 0 && <div><div className="label">Yours</div><div className={grid}>{mine.map(card)}</div></div>}
      <div>
        {mine.length > 0 && <div className="label">Built in</div>}
        <div className={grid}>
          {auto && (
            <button type="button" onClick={() => onPick(null)} aria-pressed={value === "auto"}
              className={`overflow-hidden rounded-xl border text-left ${value === "auto" ? "border-brand ring-1 ring-brand" : "border-line hover:border-mute"}`}>
              <span className="flex items-center justify-center bg-raised text-mute" style={{ height: 109 }}><Sparkles size={26} /></span>
              <span className="flex items-center gap-1.5 px-3 pt-2 text-sm font-medium">Auto{value === "auto" && <Check size={14} className="text-brand" />}</span>
              <span className="block truncate px-3 pb-2.5 text-xs text-mute">Tries styles, learns what works</span>
            </button>
          )}
          {catalog.looks.filter((l) => !l.mine).map(card)}
        </div>
      </div>
    </div>
  );
}

export function LookPicker({ open, onClose, ...rest }: { open: boolean; onClose: () => void } & Parameters<typeof LookGallery>[0]) {
  return <Modal open={open} onClose={onClose} title="Choose a look" wide><LookGallery {...rest} onPick={(l) => { rest.onPick(l); onClose(); }} /></Modal>;
}
