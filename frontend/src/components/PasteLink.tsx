import { useEffect, useRef, useState } from "react";
import { FileVideo, FolderOpen, Link2, Loader2, Palette, Sparkles, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api, fmt, uploadVideo, type Account, type Video } from "../api";
import { useApi } from "../hooks";
import { LookPicker, lookName, useLooks } from "./Looks";
import { ShowSelect, useShows } from "./Shows";
import { EMPTY_REQUEST, RequestFields, toRequest, validRequest, type RequestForm } from "./RequestFields";
import { Platform, Toggle, useToast } from "./ui";

const RIGHTS = [
  { id: "own", label: "My own content" },
  { id: "licensed", label: "Licensed / Creative Commons" },
  { id: "creator_permission", label: "Creator gave permission" },
  { id: "clipping_campaign", label: "Clipping campaign" },
];

const ACCEPT = "video/*,audio/*,.mkv,.flac,.opus";
const hasFiles = (e: DragEvent | React.DragEvent) => !!e.dataTransfer?.types.includes("Files");

/** The main entry point: paste a video link or drop a file, confirm rights, get clips. */
export function PasteLink({ onQueued }: { onQueued?: () => void }) {
  const toast = useToast();
  const nav = useNavigate();
  const [ask, setAsk] = useState<RequestForm>(EMPTY_REQUEST);
  const { data: accounts } = useApi<Account[]>("/accounts");
  const [url, setUrl] = useState("");
  const [rights, setRights] = useState("own");
  const [attest, setAttest] = useState(false);
  const [proof, setProof] = useState("");
  const [credit, setCredit] = useState("");
  const [niche, setNiche] = useState("");
  const [hinglish, setHinglish] = useState(false);
  const [auto, setAuto] = useState(false);
  const [top, setTop] = useState(3);
  const [pages, setPages] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [more, setMore] = useState(false);
  const [nudge, setNudge] = useState(false);
  const { data: looks } = useLooks();
  const { data: shows, reload: reloadShows } = useShows();
  const [showId, setShowId] = useState<number | null>(() => Number(localStorage.getItem("as-show")) || null);
  const show = shows?.find((x) => x.id === showId) || null;      // a deleted show simply stops applying
  const [look, setLook] = useState("");                         // "" = your default
  const [picking, setPicking] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [sent, setSent] = useState<number | null>(null);        // upload progress, 0-1
  const [dragging, setDragging] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const upload = useRef<AbortController | null>(null);

  function choose(files: FileList | null | undefined) {
    if (busy || !files?.length) return;
    if (files.length > 1) toast("info", "One video at a time: using the first file.");
    setFile(files[0]);
    setUrl("");
  }

  // Accept a drop anywhere on the page; without this the browser would leave AutoShorts to open the file.
  const drop = useRef(choose);
  drop.current = choose;
  useEffect(() => {
    const over = (e: DragEvent) => { if (hasFiles(e)) { e.preventDefault(); setDragging(true); } };
    const leave = (e: DragEvent) => { if (!e.relatedTarget) setDragging(false); };
    const done = (e: DragEvent) => { if (hasFiles(e)) { e.preventDefault(); setDragging(false); drop.current(e.dataTransfer?.files); } };
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", done);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", done);
      upload.current?.abort();
    };
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || (!url.trim() && !file)) return;
    if (!validRequest(ask)) { toast("err", "Write times as minutes:seconds, like 12:30"); return; }
    if (!attest) { setNudge(true); return; }   // ask, rather than a mysteriously disabled button
    setBusy(true);
    try {
      let upload_id = "";
      if (file) {
        upload.current = new AbortController();
        setSent(0);
        upload_id = (await uploadVideo(file, setSent, upload.current.signal)).id;
      }
      const res = await api.post<{ video: Video; duplicate: boolean; started: boolean }>("/quick", {
        url, upload_id, look, show_id: show?.id ?? null, request: toRequest(ask), rights_type: rights, attest, proof_url: proof, credit_text: credit, niche,
        caption_script: hinglish ? "latin" : "native", accounts: pages, auto_publish: auto, auto_publish_top: top,
      });
      if (res.duplicate && !res.started) {
        toast("info", "You've already added this video. Use “Find more clips” to look for something specific.");
        nav(`/videos/${res.video.id}`);
      } else toast("ok", res.duplicate ? "You already had this video, so its transcript is reused. New clips will appear in Review."
        : "Queued. Clips will appear in Review as they're ready.");
      setAsk(EMPTY_REQUEST);
      setUrl("");
      setFile(null);
      setAttest(false);
      onQueued?.();
    } catch (err) {
      if ((err as Error).name !== "AbortError") toast("err", (err as Error).message);
    } finally {
      setBusy(false);
      setSent(null);
    }
  }

  const needsProof = rights !== "own";
  return (
    <form onSubmit={submit} className={`card overflow-hidden transition-shadow ${dragging ? "ring-2 ring-brand" : ""}`}>
      <div className="flex flex-col gap-3 p-5 md:flex-row md:items-center">
        <div className="relative flex-1">
          {file ? (
            <div className="input relative flex items-center gap-3 overflow-hidden !rounded-2xl !py-3.5 text-base">
              {sent !== null && <span className="absolute inset-y-0 left-0 bg-brand/15 transition-[width]" style={{ width: `${sent * 100}%` }} />}
              <FileVideo size={18} className="relative shrink-0 text-brand" />
              <span className="relative min-w-0 flex-1 truncate">{file.name}</span>
              <span className="relative shrink-0 text-sm tabular-nums text-dim">
                {sent === null ? fmt.size(file.size) : sent < 1 ? `Uploading ${Math.round(sent * 100)}%` : "Checking the file…"}</span>
              <button type="button" className="relative shrink-0 text-mute hover:text-ink" title={busy ? "Cancel upload" : "Remove"} aria-label={busy ? "Cancel upload" : "Remove file"}
                onClick={() => { if (busy) upload.current?.abort(); else setFile(null); }}><X size={16} /></button>
            </div>
          ) : (
            <>
              <Link2 size={18} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-mute" />
              <input className="input !rounded-2xl !py-3.5 !pl-11 !pr-36 text-base" placeholder={dragging ? "Drop the video here" : "Paste a video link, or drop a file here"}
                value={url} onChange={(e) => setUrl(e.target.value)} autoFocus />
              <button type="button" className="btn-ghost absolute right-2 top-1/2 !-translate-y-1/2 !px-2.5 !py-1.5 text-sm" onClick={() => picker.current?.click()}>
                <FolderOpen size={15} /> Choose file</button>
            </>
          )}
          <input ref={picker} type="file" accept={ACCEPT} className="hidden" aria-label="Video file"
            onChange={(e) => { choose(e.target.files); e.target.value = ""; }} />
        </div>
        <button className="btn-primary !rounded-2xl !px-6 !py-3.5 text-base" disabled={busy || (!url.trim() && !file)}>
          {busy ? <Loader2 size={18} className="animate-spin" /> : <Sparkles size={18} />} Make clips
        </button>
      </div>
      <div className="px-5 pb-5"><RequestFields value={ask} onChange={setAsk} usual={show || undefined} /></div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-line bg-raised/50 px-5 py-3 text-sm">
        <ShowSelect shows={shows || []} looks={looks} value={show} onChange={(x) => {
          setShowId(x?.id ?? null);
          try { x ? localStorage.setItem("as-show", String(x.id)) : localStorage.removeItem("as-show"); } catch { /* private window */ }
          reloadShows();
        }} />
        <select className="input !w-auto !py-1.5" value={rights} onChange={(e) => setRights(e.target.value)} aria-label="Rights">
          {RIGHTS.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
        </select>
        <label className="flex cursor-pointer items-center gap-2">
          <input type="checkbox" checked={attest} onChange={(e) => { setAttest(e.target.checked); setNudge(false); }} className="h-4 w-4 accent-[var(--brand)]" />
          <span className={nudge ? "font-medium text-brand" : ""}>I own this video or have permission to clip it</span>
        </label>
        {nudge && <span className="text-xs text-brand">Confirm this to start.</span>}
        <button type="button" className="btn-ghost ml-auto !px-2 !py-1 text-xs" onClick={() => setPicking(true)} disabled={!looks}>
          <Palette size={14} /> Look: {lookName(looks, look || show?.look || looks?.default)}</button>
        <button type="button" className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setMore(!more)}>{more ? "Fewer options" : "More options"}</button>
      </div>
      {looks && <LookPicker open={picking} onClose={() => setPicking(false)} catalog={looks} value={look || show?.look || looks.default} onPick={(l) => setLook(l?.id || "auto")} />}
      {(more || needsProof) && (
        <div className="grid gap-3 border-t border-line px-5 py-4 md:grid-cols-4">
          {needsProof && (
            <label className="md:col-span-2"><span className="label">Proof link (licence, permission email, campaign)</span>
              <input className="input" value={proof} onChange={(e) => setProof(e.target.value)} placeholder="https://…" /></label>
          )}
          <label><span className="label">Credit shown on clips</span>
            <input className="input" value={credit} onChange={(e) => setCredit(e.target.value)} placeholder="e.g. The Diary Of A CEO" /></label>
          <label><span className="label">Niche</span>
            <input className="input" value={niche} onChange={(e) => setNiche(e.target.value)} placeholder="business, fitness…" /></label>
          {more && (
            <>
              <div className="flex items-end md:col-span-2"><Toggle checked={auto} onChange={setAuto} label={<span>Hands-off: post the best {top} clips automatically</span>} /></div>
              <label><span className="label">Clips to auto-post</span>
                <input type="number" min={1} max={10} className="input" value={top} onChange={(e) => setTop(Number(e.target.value))} /></label>
              <div className="md:col-span-2">
                <span className="label">Post to pages (default: all matching)</span>
                <div className="flex flex-wrap gap-2">
                  {(accounts || []).filter((a) => a.active).map((a) => (
                    <button type="button" key={a.id} onClick={() => setPages((p) => p.includes(a.id) ? p.filter((x) => x !== a.id) : [...p, a.id])}
                      className={`chip !py-1 ${pages.includes(a.id) ? "!border-brand text-ink" : ""}`}><Platform p={a.platform} size={12} />{a.name}</button>
                  ))}
                  {!accounts?.length && <span className="text-xs text-mute">Connect pages under Pages first.</span>}
                </div>
              </div>
              <div className="flex items-end"><Toggle checked={hinglish} onChange={setHinglish} label="Hindi → Hinglish captions" /></div>
            </>
          )}
        </div>
      )}
    </form>
  );
}
