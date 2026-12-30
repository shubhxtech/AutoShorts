import { AlertTriangle, CheckCircle2, Copy, XCircle } from "lucide-react";
import type { Check, Health } from "../api";
import { Card, useToast } from "./ui";

const WHY: Record<string, [ready: string, missing: string]> = {
  ffmpeg: ["Video tools (ffmpeg)", "ffmpeg is missing, so no video can be read or made"],
  worker: ["Background worker", "The background worker is off, so nothing gets processed"],
  transcription: ["Speech to text", "Speech to text is missing, so clips can't be found or captioned"],
  "local LLM": ["Language model", "The language model isn't ready, so clips are picked by simple rules"],
  disk: ["Disk space", "Disk space is low"],
};

/** What still needs setting up, with the exact fix for each. Disappears once everything is ready. */
export function SetupChecklist({ health }: { health: Health | null }) {
  const toast = useToast();
  const checks = (health?.checks || []).filter((c) => c.setup);
  const todo = checks.filter((c) => !c.ok);
  if (!todo.length) return null;
  const copy = (c: Check) => navigator.clipboard.writeText(c.command).then(() => toast("ok", "Copied. Paste it into a terminal."), () => {});
  return (
    <Card title={`Finish setting up · ${checks.length - todo.length} of ${checks.length} ready`} className="mb-5" pad={false}>
      <ul className="divide-y divide-line">
        {[...todo, ...checks.filter((c) => c.ok)].map((c) => {
          const [ready, missing] = WHY[c.name] || [c.name, c.name];
          const Icon = c.ok ? CheckCircle2 : c.level === "error" ? XCircle : AlertTriangle;
          return (
            <li key={c.name} className="flex items-start gap-3 px-5 py-2.5 text-sm">
              <Icon size={16} className={`mt-0.5 shrink-0 ${c.ok ? "text-good" : c.level === "error" ? "text-bad" : "text-warn"}`} />
              <div className="min-w-0 flex-1">
                <div className={c.ok ? "text-dim" : "font-medium"}>{c.ok ? ready : missing}{c.ok && <span className="text-mute"> · {c.detail}</span>}</div>
                {!c.ok && <div className="mt-0.5 text-dim">{c.detail}. {c.fix}</div>}
                {c.command && (
                  <button type="button" onClick={() => copy(c)} title="Copy" className="mt-1.5 inline-flex max-w-full items-center gap-2 rounded-lg border border-line bg-raised px-2.5 py-1 font-mono text-xs hover:bg-hover">
                    <span className="truncate">{c.command}</span><Copy size={12} className="shrink-0 text-mute" />
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
