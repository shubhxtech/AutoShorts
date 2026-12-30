// The arithmetic behind the virtual cut (hooksVirtual.ts), kept free of React.

/** A stretch of the draft video (draft seconds), placed at `v0` on the virtual timeline. */
export type Piece = { b0: number; b1: number; v0: number; kind: string };
export type Stretch = Omit<Piece, "v0">;
export type Word = [index: number, text: string, start: number, end: number, prob: number];

const TINY = 0.04;            // shorter leftovers are dropped, as the renderer does
const KEEP = 0.06;            // breathing room left next to a word that stays

export function layout(pieces: Stretch[]): Piece[] {
  let v = 0;
  return pieces.filter((p) => p.b1 - p.b0 > TINY).map((p) => { const q = { ...p, v0: v }; v += p.b1 - p.b0; return q; });
}

/** Remove a stretch of the draft from everywhere it plays. */
export function subtract(pieces: Piece[], a: number, b: number): Piece[] {
  return layout(pieces.flatMap((p) => (b <= p.b0 || a >= p.b1 ? [p] : [{ ...p, b1: Math.max(p.b0, a) }, { ...p, b0: Math.min(p.b1, b) }])));
}

/** Bring a stretch of the draft back where it was. A teaser copied to the start stays at the start. */
export function restore(pieces: Piece[], identity: Piece[], a: number, b: number): Piece[] {
  const segment = (p: Stretch) => identity.findIndex((s) => p.b0 >= s.b0 - 0.01 && p.b0 < s.b1 - 0.01);
  const back = identity.filter((s) => s.b1 > a && s.b0 < b).map((s) => ({ ...s, b0: Math.max(s.b0, a), b1: Math.min(s.b1, b) }));
  const merge = (list: Stretch[]) => {
    const out: Stretch[] = [];
    for (const p of [...list].sort((x, y) => x.b0 - y.b0)) {
      const last = out[out.length - 1];
      if (last && p.b0 <= last.b1 + 0.01 && segment(p) === segment(last)) last.b1 = Math.max(last.b1, p.b1);
      else out.push({ ...p });
    }
    return out;
  };
  const lead = (p: Stretch) => p.kind === "cold_open";
  const add = (first: boolean) => back.filter((p) => lead(p) === first);
  return layout([
    ...(add(true).length ? merge([...pieces.filter(lead), ...add(true)]) : pieces.filter(lead)),
    ...merge([...pieces.filter((p) => !lead(p)), ...add(false)]),
  ]);
}

/** The stretch of draft to cut so words i..j disappear and their neighbours stay whole. */
export function wordRange(words: Word[], i: number, j: number, duration: number): [number, number] {
  const before = words[i - 1], after = words[j + 1];
  const a = before ? before[3] + Math.min(KEEP, Math.max(0, (words[i][2] - before[3]) / 2)) : 0;
  const b = after ? after[2] - Math.min(KEEP, Math.max(0, (after[2] - words[j][3]) / 2)) : duration;
  return [a, Math.max(a, b)];
}

export const isPlaying = (w: Word, pieces: Piece[]) => { const m = (w[2] + w[3]) / 2; return pieces.some((p) => m >= p.b0 && m < p.b1); };

/** Every virtual time at which draft time `b` plays (a teaser can show the same footage twice). */
export function toVirtual(b: number, pieces: Piece[]): number[] {
  return pieces.filter((p) => b >= p.b0 - 0.005 && b < p.b1).map((p) => p.v0 + (b - p.b0));
}

/** The words that play, in the order and at the times they play. `at` is each one's position in `words`. */
export function virtualWords(words: Word[], pieces: Piece[]): { words: Word[]; at: number[] } {
  const out: { w: Word; i: number }[] = [];
  words.forEach((w, i) => {
    for (const p of pieces) {
      if (w[2] >= p.b0 - 0.01 && w[3] <= p.b1 + 0.01) out.push({ i, w: [w[0], w[1], p.v0 + w[2] - p.b0, p.v0 + w[3] - p.b0, w[4]] });
    }
  });
  out.sort((x, y) => x.w[2] - y.w[2]);
  return { words: out.map((x) => x.w), at: out.map((x) => x.i) };
}
