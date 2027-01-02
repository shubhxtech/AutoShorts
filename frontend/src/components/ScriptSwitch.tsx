import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { api, type Clip } from "../api";
import type { OverlayEdits } from "./OverlayPreview";
import { useToast } from "./ui";

const SCRIPTS = [["native", "हिन्दी"], ["latin", "Hinglish"], ["english", "English"]] as const;

/** Captions in Devanagari, Roman letters or English. The first switch takes a few seconds, after that it's instant. */
export function ScriptSwitch({ clip, live, disabled, onSwitched }: {
  clip: Clip; live: { edits: OverlayEdits; replace: (next: OverlayEdits) => void; flush: () => unknown }; disabled?: boolean; onSwitched: (c: Clip) => void;
}) {
  const toast = useToast();
  const [making, setMaking] = useState("");
  const here = useRef(clip.id);
  useEffect(() => { here.current = clip.id; setMaking(""); return () => { here.current = 0; }; }, [clip.id]);
  const current = live.edits.caption_script?.id || clip.script;

  async function pick(to: string) {
    if (to === current || making) return;
    const id = clip.id;
    setMaking(to);
    try {
      await live.flush();                                    // your last keystrokes belong to the script you're leaving
      let r = await api.post<{ ready: boolean; error?: string; clip?: Clip }>(`/clips/${id}/script`, { to });
      while (!r.ready && here.current === id) {
        await new Promise((done) => setTimeout(done, 1000));
        r = await api.get(`/clips/${id}/script`);
      }
      if (here.current !== id) return;
      if (r.error) throw new Error(r.error);
      if (r.clip) { live.replace((r.clip.overlay || {}) as OverlayEdits); onSwitched(r.clip); }
    } catch (e) { toast("err", (e as Error).message); } finally { if (here.current === id) setMaking(""); }
  }

  return (
    <div>
      <span className="label">Captions in</span>
      <div className="grid grid-cols-3 gap-1 rounded-xl border border-line p-1" role="radiogroup" aria-label="Caption language">
        {SCRIPTS.map(([k, l]) => (
          <button key={k} type="button" role="radio" aria-checked={current === k} disabled={disabled || !!making} onClick={() => pick(k)}
            className={`flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-sm ${current === k ? "bg-hover font-medium text-ink" : "text-dim hover:text-ink"}`}>
            {making === k && <Loader2 size={13} className="animate-spin" />}{l}</button>
        ))}
      </div>
      {making && <p className="mt-1 text-[11px] text-mute">Writing them now. After this, switching is instant.</p>}
    </div>
  );
}
