import { useState } from "react";
import { Pencil } from "lucide-react";
import { api } from "../api";
import { useApi } from "../hooks";
import { LookPicker, lookName, type LookCatalog } from "./Looks";
import { Field, Modal, useToast } from "./ui";

export type Show = {
  id: number; name: string; about: string; want: string; avoid: string; niche: string; look: string; credit_text: string; language: string;
  caption_script: "native" | "latin" | "english"; cta_keyword: string; min_s: number | null; max_s: number | null; count: number | null;
};
const BLANK: Omit<Show, "id"> = { name: "", about: "", want: "", avoid: "", niche: "", look: "", credit_text: "", language: "auto", caption_script: "native", cta_keyword: "", min_s: null, max_s: null, count: null };
const LENGTHS = [["", "Any length"], ["15-30", "15–30 seconds"], ["30-60", "30–60 seconds"], ["60-90", "60–90 seconds"]];

export const useShows = () => useApi<Show[]>("/shows");

/** Which show this video belongs to. Choosing one applies its brief, look and usual settings. */
export function ShowSelect({ shows, looks, value, onChange }: { shows: Show[]; looks: LookCatalog | null; value: Show | null; onChange: (s: Show | null) => void }) {
  const [form, setForm] = useState<Partial<Show> | null>(null);
  return (
    <span className="flex items-center gap-1">
      <select className="input !w-auto max-w-[200px] !py-1.5" aria-label="Show" value={value?.id ?? ""} onChange={(e) => {
        if (e.target.value === "new") setForm({ ...BLANK });
        else onChange(shows.find((x) => x.id === Number(e.target.value)) || null);
      }}>
        <option value="">No show</option>
        {shows.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        <option value="new">+ New show…</option>
      </select>
      {value && <button type="button" className="btn-ghost !p-1.5" aria-label={`Edit ${value.name}`} title="Edit the brief" onClick={() => setForm({ ...value })}><Pencil size={14} /></button>}
      {form && <ShowForm form={form} setForm={setForm} looks={looks} onSaved={onChange} />}
    </span>
  );
}

function ShowForm({ form, setForm, looks, onSaved }: { form: Partial<Show>; setForm: (f: Partial<Show> | null) => void; looks: LookCatalog | null; onSaved: (s: Show | null) => void }) {
  const toast = useToast();
  const [picking, setPicking] = useState(false);
  const [busy, setBusy] = useState(false);
  const text = (k: keyof Show) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });
  const length = form.min_s && form.max_s ? `${form.min_s}-${form.max_s}` : "";

  async function save() {
    if (!form.name?.trim() || busy) return;
    setBusy(true);
    try {
      const { id, ...rest } = form;
      const body = { ...BLANK, ...rest };
      onSaved(id ? await api.put<Show>(`/shows/${id}`, body) : await api.post<Show>("/shows", body));
      setForm(null);
    } catch (e) { toast("err", (e as Error).message); } finally { setBusy(false); }
  }
  async function remove() {
    if (!confirm(`Delete “${form.name}”? Its videos and clips stay.`)) return;
    try { await api.del(`/shows/${form.id}`); onSaved(null); setForm(null); } catch (e) { toast("err", (e as Error).message); }
  }

  // Not a <form>: this opens from inside the add-video form.
  return (
    <Modal open onClose={() => !picking && setForm(null)} title={form.id ? `Edit ${form.name}` : "New show"} wide>
      <div className="grid gap-4 md:grid-cols-2">
        <p className="text-sm text-dim md:col-span-2">Describe the show once. Every video you add to it is clipped with this in mind.</p>
        <Field label="Name"><input className="input" autoFocus maxLength={80} value={form.name || ""} onChange={text("name")} placeholder="The Founder Hour" /></Field>
        <Field label="Niche"><input className="input" maxLength={80} value={form.niche || ""} onChange={text("niche")} placeholder="business, fitness…" /></Field>
        <div className="md:col-span-2"><Field label="What is it, and who watches?">
          <textarea className="input min-h-[60px]" maxLength={600} value={form.about || ""} onChange={text("about")} placeholder="Interviews with Indian founders. Viewers are students and first-time founders." /></Field></div>
        <Field label="Look for">
          <textarea className="input min-h-[84px]" maxLength={600} value={form.want || ""} onChange={text("want")} placeholder="Real numbers, mistakes they regret, advice you can use today" /></Field>
        <Field label="Never pick">
          <textarea className="input min-h-[84px]" maxLength={600} value={form.avoid || ""} onChange={text("avoid")} placeholder="Sponsor reads, politics, small talk" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Usual length"><select className="input" value={length} onChange={(e) => { const [a, b] = e.target.value.split("-").map(Number); setForm({ ...form, min_s: a || null, max_s: b || null }); }}>
            {LENGTHS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
          <Field label="Clips per video"><select className="input" value={form.count ?? ""} onChange={(e) => setForm({ ...form, count: Number(e.target.value) || null })}>
            <option value="">Auto</option>{[1, 2, 3, 5, 8, 12, 20].map((n) => <option key={n} value={n}>Up to {n}</option>)}</select></Field>
        </div>
        <Field label="Look"><button type="button" className="btn-outline w-full !justify-between" disabled={!looks} onClick={() => setPicking(true)}>
          <span>{form.look ? lookName(looks, form.look) : "Your default"}</span><span className="text-dim">Change</span></button></Field>
        <Field label="Hindi captions"><select className="input" value={form.caption_script} onChange={text("caption_script")}>
          <option value="native">हिन्दी (Devanagari)</option><option value="latin">Hinglish (Roman letters)</option><option value="english">English (translated)</option></select></Field>
        <Field label="Credit shown on clips"><input className="input" maxLength={120} value={form.credit_text || ""} onChange={text("credit_text")} /></Field>
        <div className="flex items-center justify-between gap-2 md:col-span-2">
          {form.id ? <button type="button" className="btn-danger" onClick={remove}>Delete</button> : <span />}
          <span className="flex gap-2"><button type="button" className="btn-ghost" onClick={() => setForm(null)}>Cancel</button>
            <button type="button" className="btn-primary" disabled={busy || !form.name?.trim()} onClick={save}>Save</button></span>
        </div>
      </div>
      {looks && <LookPicker open={picking} onClose={() => setPicking(false)} catalog={looks} value={form.look || looks.default} onPick={(l) => setForm({ ...form, look: l?.id || "auto" })} />}
    </Modal>
  );
}
