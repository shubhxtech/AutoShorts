import { useEffect, useState } from "react";
import { ImagePlus, Type, X } from "lucide-react";
import { api } from "../api";
import { FontSelect } from "../components/LookControls";
import { LookCard, LookGallery, lookName, useLooks, type Look } from "../components/Looks";
import { Card, Field, Page, Toggle, useToast } from "../components/ui";
import { useCaptionFonts } from "../captionFonts";

/** Choose how every video looks: a default look, and your logo, colour and font. */
export default function LooksPage() {
  const toast = useToast();
  const { data: c, reload } = useLooks();
  const [color, setColor] = useState("");
  useEffect(() => { if (c) setColor(c.brand.color); }, [c]);
  useCaptionFonts([c?.brand.font]);

  async function run(job: () => Promise<unknown>, done?: string) {
    try { await job(); if (done) toast("ok", done); reload(); } catch (e) { toast("err", (e as Error).message); }
  }
  const set = (values: Record<string, unknown>) => run(() => api.put("/settings", values));

  // A colour picker fires on every small move: save once it settles.
  useEffect(() => {
    if (!c || !color || color.toLowerCase() === c.brand.color.toLowerCase()) return;
    const t = window.setTimeout(() => set({ brand_color: color }), 500);
    return () => window.clearTimeout(t);
  }, [color]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!c) return <Page title="Looks"><div className="text-dim">Loading…</div></Page>;
  const b = c.brand;
  const setDefault = (l: Look | null) => run(() => api.put("/settings", { default_look: l?.id || "auto" }),
    l ? `New videos will use “${l.name}”` : "New videos will try different styles and learn what works");

  return (
    <Page title="Looks" subtitle={`New videos use: ${lookName(c, c.default)}. You can still change any video or clip.`}>
      <div className="grid gap-6 xl:grid-cols-[1fr_360px]">
        <LookGallery catalog={c} value={c.default} onPick={setDefault}
          onRename={(l) => { const name = prompt("New name", l.name); if (name?.trim()) run(() => api.patch(`/looks/${l.id}`, { name })); }}
          onDelete={(l) => { if (confirm(`Delete “${l.name}”? Clips already made with it stay as they are.`)) run(() => api.del(`/looks/${l.id}`)); }} />
        <Card title="Your brand" className="h-fit xl:sticky xl:top-6">
          <div className="space-y-5">
            <div>
              <span className="label">Logo</span>
              {b.logo ? (
                <div className="flex items-center gap-3">
                  <span className="flex h-16 flex-1 items-center justify-center rounded-xl bg-[#3a3f48] p-2"><img src={`/media/brand/${b.logo}`} alt="Your logo" className="max-h-full max-w-full object-contain" /></span>
                  <button className="btn-ghost !p-2" aria-label="Remove logo" onClick={() => run(() => api.del("/brand/logo"))}><X size={16} /></button>
                </div>
              ) : (
                <label className="btn-outline w-full cursor-pointer"><ImagePlus size={15} /> Add your logo
                  <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
                    onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) run(() => api.upload("/brand/logo", f), "Your logo will be on every new clip"); }} /></label>
              )}
              {b.logo ? (
                <div className="mt-3 grid grid-cols-2 gap-3">
                  <select className="input" aria-label="Logo position" value={b.logo_pos} onChange={(e) => set({ brand_logo_pos: e.target.value })}>
                    <option value="top-left">Top left</option><option value="top-right">Top right</option><option value="bottom-left">Bottom left</option></select>
                  <select className="input" aria-label="Logo size" value={String(b.logo_scale)} onChange={(e) => set({ brand_logo_scale: Number(e.target.value) })}>
                    <option value="0.7">Small</option><option value="1">Medium</option><option value="1.4">Large</option></select>
                </div>
              ) : <p className="mt-1.5 text-xs text-mute">A PNG with a transparent background works best.</p>}
            </div>
            <Field label="Colour"><input type="color" className="input !h-10 !p-1" value={color || b.color} onChange={(e) => setColor(e.target.value)} /></Field>
            <div>
              <span className="label">Font</span>
              <FontSelect catalog={c} value={b.font} onChange={(v) => set({ caption_font: v })} />
              <label className="btn-ghost mt-1.5 cursor-pointer !px-2 !py-1 text-xs"><Type size={13} /> Add your own font
                <input type="file" accept=".ttf,.otf" className="hidden" onChange={(e) => {
                  const f = e.target.files?.[0]; e.target.value = "";
                  if (f) run(async () => { const r = await api.upload<{ id: string }>("/fonts", f); await api.put("/settings", { caption_font: r.id }); }, "Font added");
                }} /></label>
            </div>
            <Toggle checked={b.everywhere} onChange={(v) => set({ brand_everywhere: v })} label="Use my colour and font in every look" />
            {b.everywhere && <div className="overflow-hidden rounded-xl border border-line"><LookCard beat={2} width={318} look={c.looks.find((l) => l.id === c.default)?.values || c.auto} /></div>}
            <p className="text-xs text-mute">Changes apply to clips made from now on. For a clip you already have, use the Look button in its editor.</p>
          </div>
        </Card>
      </div>
    </Page>
  );
}
