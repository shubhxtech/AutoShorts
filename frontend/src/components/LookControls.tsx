import { useState } from "react";
import { Palette } from "lucide-react";
import { api, fmt, type Clip } from "../api";
import { LookPicker, lookName, useLooks, type Look, type LookCatalog } from "./Looks";
import { STYLES, type LookValues, type OverlayEdits } from "./OverlayPreview";
import { Toggle, useToast } from "./ui";

const KEYS: (keyof LookValues)[] = ["caption_style", "brand", "caption_accent2", "caption_color", "caption_font", "caption_scale", "caption_y",
  "hook_style", "hook_font", "progress_bar", "logo", "logo_pos", "logo_scale"];
const POSITIONS = [["top-left", "Top left"], ["top-right", "Top right"], ["bottom-left", "Bottom left"]];

export function FontSelect({ catalog, value, onChange }: { catalog: LookCatalog; value: string; onChange: (v: string) => void }) {
  const known = !value || catalog.fonts.some((f) => f.id === value);
  return (
    <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">The look's own font</option>
      {!known && <option value={value}>{value}</option>}
      {catalog.fonts.map((f) => <option key={f.id} value={f.id}>{f.name}{f.custom ? " (yours)" : f.devanagari ? " · हिन्दी" : ""}</option>)}
    </select>
  );
}

/** A clip's look: pick one from the gallery, adjust it, reuse it. Everything here is instant. */
export function LookControls({ clip, live, onChanged }: {
  clip: Clip; live: { edits: OverlayEdits; update: (p: OverlayEdits) => void }; onChanged: (c: Clip) => void;
}) {
  const toast = useToast();
  const { data: catalog, reload } = useLooks();
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string>(clip.meta?.look || "auto");
  const [name, setName] = useState<string | null>(null);

  const now = { ...clip.overlay_spec, ...Object.fromEntries(Object.entries(live.edits).filter(([, v]) => v !== undefined && v !== null)) } as Partial<LookValues>;
  const values = () => Object.fromEntries(KEYS.map((k) => [k, now[k]]).filter(([, v]) => v !== undefined && v !== null)) as Partial<LookValues>;

  function pick(l: Look | null) {
    if (!l) return;
    // Captions you moved by hand stay where you put them, unless the look has its own place for them.
    const { caption_y, ...rest } = l.values;
    live.update((caption_y ?? -1) > 0 ? l.values : rest);
    setPicked(l.id);
  }

  async function saveLook() {
    if (!name?.trim() || !catalog) return;
    const { logo, ...rest } = values();
    try {
      const l = await api.post<Look>("/looks", { name, preset: clip.edit_preset, values: { ...rest, ...(catalog.brand.logo && !logo ? { logo: "" } : {}) } });
      setPicked(l.id); setName(null); reload();
      toast("ok", `Saved “${l.name}”. You can pick it for any video, or make it your default under Looks.`);
    } catch (e) { toast("err", (e as Error).message); }
  }

  async function applyAll() {
    try {
      const { clips } = await api.post<{ clips: number }>(`/videos/${clip.video_id}/look`, { values: values(), look: picked });
      toast("ok", `${clips} clip${clips === 1 ? "" : "s"} from this video now look like this one`);
      onChanged(await api.get<Clip>(`/clips/${clip.id}`));
    } catch (e) { toast("err", (e as Error).message); }
  }

  if (!catalog) return null;
  const accent = now.brand || "#FFD400";
  const fixedInk = !!STYLES[now.caption_style || "clean"]?.ink;
  return (
    <div className="space-y-3">
      <button type="button" className="btn-outline w-full !justify-between" onClick={() => setOpen(true)}>
        <span className="flex items-center gap-2"><Palette size={15} /> Look: {lookName(catalog, picked)}</span><span className="text-dim">Change</span></button>
      <LookPicker open={open} onClose={() => setOpen(false)} catalog={catalog} value={picked} onPick={pick} auto={false} poster={clip.base_poster || undefined} />
      <div className="grid grid-cols-2 gap-3">
        <label><span className="label">Caption style</span>
          <select className="input" value={now.caption_style || clip.caption_style} onChange={(e) => live.update({ caption_style: e.target.value })}>
            {Object.keys(STYLES).map((c) => <option key={c} value={c}>{fmt.label(c)}</option>)}
          </select></label>
        <label><span className="label">Font</span>
          <FontSelect catalog={catalog} value={now.caption_font || ""} onChange={(v) => live.update({ caption_font: v, hook_font: v })} /></label>
        <label><span className="label">Highlight colour</span>
          <input type="color" className="input !h-9 !p-1" value={accent} onChange={(e) => live.update({ brand: e.target.value, ...(now.caption_accent2 && { caption_accent2: e.target.value }) })} /></label>
        <label className={fixedInk ? "opacity-40" : ""}><span className="label">Text colour</span>
          <input type="color" className="input !h-9 !p-1" disabled={fixedInk} value={now.caption_color || "#ffffff"} onChange={(e) => live.update({ caption_color: e.target.value })} /></label>
      </div>
      <label className="block"><span className="label">Caption size</span>
        <input type="range" min={0.7} max={1.4} step={0.05} className="w-full accent-[var(--brand)]" value={now.caption_scale ?? 1}
          onChange={(e) => live.update({ caption_scale: Number(e.target.value) })} /></label>
      {catalog.brand.logo && (
        <div className="flex flex-wrap items-center gap-3">
          <Toggle checked={!!now.logo} onChange={(v) => live.update({ logo: v ? catalog.brand.logo : "" })} label="Logo" />
          {now.logo && <>
            <select className="input !w-auto !py-1" aria-label="Logo position" value={now.logo_pos || "top-left"} onChange={(e) => live.update({ logo_pos: e.target.value })}>
              {POSITIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <input type="range" aria-label="Logo size" min={0.5} max={1.8} step={0.1} className="min-w-0 flex-1 accent-[var(--brand)]" value={now.logo_scale ?? 1} onChange={(e) => live.update({ logo_scale: Number(e.target.value) })} />
          </>}
        </div>
      )}
      {name === null ? (
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-ghost !px-2.5 !py-1 text-xs" onClick={() => setName("")}>Save as my look</button>
          <button type="button" className="btn-ghost !px-2.5 !py-1 text-xs" onClick={applyAll}>Use on every clip from this video</button>
        </div>
      ) : (
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); saveLook(); }}>
          <input className="input" autoFocus maxLength={60} placeholder="Name this look" value={name} onChange={(e) => setName(e.target.value)} />
          <button className="btn-primary" disabled={!name.trim()}>Save</button>
          <button type="button" className="btn-ghost" onClick={() => setName(null)}>Cancel</button>
        </form>
      )}
    </div>
  );
}
