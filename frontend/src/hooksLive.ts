import { useEffect, useRef, useState } from "react";
import { api, type Clip } from "./api";
import { useDelayedSave } from "./hooksSave";
import type { OverlayEdits } from "./components/OverlayPreview";

/** Live text edits for a clip: applied instantly in the preview, saved quietly in the background. */
export function useLiveEdits(clip: Clip | undefined) {
  const [edits, setEdits] = useState<OverlayEdits>({});
  const id = clip?.id;
  const { schedule, flush, saving } = useDelayedSave(600, id);
  const latest = useRef<OverlayEdits>({});

  useEffect(() => { latest.current = clip?.overlay || {}; setEdits(latest.current); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  function update(patch: OverlayEdits) {
    const next = { ...latest.current, ...patch };
    latest.current = next;
    setEdits(next);
    if (id) schedule(() => api.patch(`/clips/${id}`, { overlay: next, rerender: false }));
  }
  /** Take over what the server just changed (after a caption switch), instead of saving over it. */
  function replace(next: OverlayEdits) { latest.current = next; setEdits(next); }
  return { edits, update, replace, saving, flush, live: !!clip?.base_url && !!clip?.overlay_spec };
}
