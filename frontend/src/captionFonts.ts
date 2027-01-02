// Caption fonts, loaded from the engine: the same files the final render uses, so widths and wrapping match.
import { useEffect, useState } from "react";

const loaded = new Map<string, Promise<unknown>>();
const family = (name: string) => `AS ${name}`;
const isMac = /mac/i.test(navigator.platform);
const STAND_IN = "Montserrat-ExtraBold";        // what the renderer uses for Avenir Next when it isn't a Mac

/** CSS font list for a chosen font (its PostScript name), falling back to the style's own font. */
export const fontStack = (name: string | undefined, own: string) =>
  `${name ? `"${family(name)}", ` : ""}"${own}", ${isMac ? "" : `"${family(own === "Futura" ? "Anton-Regular" : STAND_IN)}", `}system-ui`;

function load(name: string) {
  if (!loaded.has(name)) {
    // `local` covers a font installed on this computer and typed in by name. The weight range stops the browser
    // thickening a font that is already bold.
    const face = new FontFace(family(name), `url("/media/fonts/${encodeURIComponent(name)}"), local("${name.replace(/["\\]/g, "")}")`, { weight: "100 900" });
    loaded.set(name, face.load().then((f) => document.fonts.add(f)).catch(() => { loaded.delete(name); }));
  }
  return loaded.get(name)!;
}

/** Load these fonts, and draw again once they're here (text is measured to break lines). */
export function useCaptionFonts(names: (string | undefined)[]) {
  const [, redraw] = useState(0);
  const key = [...new Set([...names.filter(Boolean), ...(isMac ? [] : [STAND_IN, "Anton-Regular"])])].join("|");
  useEffect(() => {
    if (!key) return;
    let on = true;
    Promise.all(key.split("|").map(load)).then(() => on && redraw((n) => n + 1));
    return () => { on = false; };
  }, [key]);
}
