import { useEffect, useRef, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { api, type Clip } from "../api";
import { useToast } from "./ui";

type Export = { ready: boolean; url?: string; active?: boolean; progress?: number; error?: string };

/** Same page, so it carries the dashboard's login: a new window would open the browser from the Mac app, without it. */
function save(url: string, name: string) {
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
}

/** Download the finished clip: waits for your text and cuts to be rendered in, then saves the file. */
export function DownloadClip({ clip, flush }: { clip: Clip; flush: () => Promise<unknown> }) {
  const toast = useToast();
  const [state, setState] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const name = (clip.meta?.youtube_title || clip.moment?.title || clip.hook_text || `clip ${clip.id}`)
    .replace(/[\\/:*?"<>|#\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 80) || `clip ${clip.id}`;

  async function mp4() {
    setState("Preparing…");
    const path = `/clips/${clip.id}/export`;
    try {
      await flush();
      let r = await api.post<Export>(path);
      while (!r.ready) {
        await new Promise((done) => setTimeout(done, 1000));
        if (!alive.current) return;
        r = await api.get<Export>(path);
        if (r.error) throw new Error(`The clip couldn't be rendered: ${r.error}`);
        if (!r.ready && !r.active) r = await api.post<Export>(path);       // edited meanwhile: render the newer version
        setState(r.progress ? `Rendering ${Math.round(r.progress * 100)}%` : "Preparing…");
      }
      save(r.url!, `${name}.mp4`);
      toast("ok", "Saved to your downloads");
    } catch (e) { toast("err", (e as Error).message); } finally { if (alive.current) setState(null); }
  }

  async function subtitles(kind: "srt" | "vtt") {
    try { await flush(); save(`/api/clips/${clip.id}/subtitles.${kind}`, `${name}.${kind}`); }
    catch (e) { toast("err", (e as Error).message); }
  }

  const off = !!state || clip.status === "rendering";
  return (
    <>
      <button type="button" className="btn-ghost !px-2 !py-1 text-xs" disabled={off} onClick={mp4} title="Download the finished video">
        {state ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />} {state || "MP4"}</button>
      {(["srt", "vtt"] as const).map((k) => (
        <button key={k} type="button" className="btn-ghost !px-2 !py-1 text-xs" disabled={off} onClick={() => subtitles(k)} title={`Download subtitles (.${k})`}>{k.toUpperCase()}</button>
      ))}
    </>
  );
}
