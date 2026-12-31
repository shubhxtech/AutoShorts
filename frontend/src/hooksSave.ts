import { useCallback, useEffect, useRef, useState } from "react";

/** Save a moment after the last change. `flush` saves right now, for anything about to use the result. */
export function useDelayedSave(ms: number, key: unknown) {
  const [saving, setSaving] = useState(false);
  const waiting = useRef<(() => Promise<unknown>) | null>(null);
  const running = useRef<Promise<unknown>>(Promise.resolve());
  const timer = useRef<number>();

  const flush = useCallback(async () => {
    window.clearTimeout(timer.current);
    const job = waiting.current;
    waiting.current = null;
    if (job) {
      setSaving(true);
      running.current = running.current.catch(() => {}).then(job).finally(() => setSaving(false));
    }
    await running.current;
  }, []);

  const schedule = useCallback((job: () => Promise<unknown>) => {
    waiting.current = job;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { flush().catch(() => {}); }, ms);
  }, [flush, ms]);

  // Moving to another clip (or leaving the page) saves what the last one still had pending.
  useEffect(() => () => { flush().catch(() => {}); }, [key, flush]);

  return { schedule, flush, saving };
}
