"""Animated word-by-word captions.

Styles:
  clean    - mixed case, 2-3 words per beat, words appear as they're spoken, only stressed words
             go CAPS + brand colour (what most high-performing podcast clips do; the default)
  bold     - heavy uppercase, 2-3 words, active word in the brand colour (Hormozi-style)
  karaoke  - up to two lines, active word on a coloured box
  pop      - one or two huge words at a time with a springy pop-in
  boxed    - TikTok classic: active word in a white box, black text
  minimal  - sentence case with a soft shadow, for calm or educational pages
  chip     - small words in a soft grey box
  focus    - the whole line is there, dimmed, and fills in as it's spoken
  single   - one huge word at a time
  label    - dark text on a white label, active word on a coloured box
  neon     - white text with a coloured glow

The dashboard preview has the same table (OverlayPreview.tsx); a test keeps the two in step.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

import numpy as np

from . import text as T
from .edl import OutWord

GREEN = (57, 255, 122, 255)
WHITE = (255, 255, 255, 255)
BLACK = (0, 0, 0, 255)


NO_PUNCTUATION = ("bold", "pop", "clean", "single", "neon")


def hex_rgba(h: str, a: int = 255, default: tuple[int, int, int] = (255, 212, 0)) -> tuple[int, int, int, int]:
    h = (h or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return (*default, a)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def ink_on(c: tuple) -> tuple[int, int, int, int]:
    """Black or white, whichever reads better on this colour."""
    return BLACK if 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] > 140 else WHITE


@dataclass
class CaptionStyle:
    name: str
    font: str
    size: float
    upper: bool
    max_words: int
    max_chars: int
    lines: int
    y: float                     # vertical centre as a fraction of frame height
    stroke: float
    shadow: float
    highlight: str               # color | box | box_white | emphasis | fill | none
    pop: float                   # pop-in overshoot (0 = none)
    active_scale: float = 1.0
    reveal: bool = False         # words appear one by one as they're spoken
    caps_emphasis: bool = False  # stressed words in CAPS
    bg: tuple | None = None      # rounded box behind each caption chunk
    ink: tuple = WHITE           # text colour, unless a look sets its own
    glow: bool = False           # the shadow is a glow in the highlight colour


STYLES = {
    # Small word chips in a soft grey box (the "AI tools explainer" look).
    "chip": CaptionStyle("chip", "AvenirNext-DemiBold", 56, False, 2, 16, 1, 0.80, 0, 0, "none", 0.05,
                         bg=(58, 58, 58, 215)),
    "clean": CaptionStyle("clean", "AvenirNext-Heavy", 80, False, 3, 20, 1, 0.68, 8, 6, "emphasis", 0.06,
                          reveal=True, caps_emphasis=True),
    "bold": CaptionStyle("bold", "AvenirNext-Heavy", 88, True, 3, 18, 1, 0.66, 9, 6, "color", 0.18, 1.08),
    "karaoke": CaptionStyle("karaoke", "AvenirNext-Heavy", 72, False, 6, 26, 2, 0.70, 6, 5, "box", 0.08),
    "pop": CaptionStyle("pop", "Futura-CondensedExtraBold", 132, True, 2, 12, 1, 0.62, 11, 7, "color", 0.30, 1.0),
    "boxed": CaptionStyle("boxed", "AvenirNext-Heavy", 76, False, 4, 22, 2, 0.70, 0, 0, "box_white", 0.10),
    "minimal": CaptionStyle("minimal", "AvenirNext-DemiBold", 62, False, 8, 34, 2, 0.75, 0, 9, "none", 0.0),
    "focus": CaptionStyle("focus", "AvenirNext-Heavy", 72, False, 6, 26, 2, 0.70, 6, 5, "fill", 0.0),
    "single": CaptionStyle("single", "AvenirNext-Heavy", 138, True, 1, 14, 1, 0.62, 10, 7, "emphasis", 0.22),
    "label": CaptionStyle("label", "AvenirNext-Heavy", 64, False, 4, 22, 1, 0.72, 0, 0, "box", 0.06,
                          bg=(255, 255, 255, 255), ink=(17, 17, 17, 255)),
    "neon": CaptionStyle("neon", "AvenirNext-Heavy", 80, False, 3, 20, 1, 0.68, 0, 26, "emphasis", 0.08, glow=True),
}


@dataclass
class Chunk:
    words: list[int]            # indices into the OutWord list
    start: float
    end: float


WEAK_END = {"the", "a", "an", "and", "or", "but", "to", "of", "in", "on", "at", "for", "with", "my", "your", "our",
            "his", "her", "their", "is", "was", "so", "if", "as", "by", "from"}


def in_script(words: list[OutWord], script: dict | None) -> list[OutWord]:
    """The words as shown in the chosen script (see captionscript.py). A translation leaves some places empty: those
    are skipped, and the word before stays up for as long as they were spoken."""
    if not script or not script.get("words"):
        return words
    shown = script["words"]
    out = [replace(w, text=shown.get(str(w.index), w.text)) for w in words]
    last = None
    for w in out:
        if w.text.strip():
            last = w
        elif last is not None and w.start - last.end <= 0.35:
            last.end = max(last.end, w.end)
    return out


def chunk_words(words: list[OutWord], style: CaptionStyle) -> list[Chunk]:
    chunks: list[Chunk] = []
    cur: list[int] = []
    chars = 0
    limit = style.max_words * style.lines
    before = None                                    # the last word that is actually shown
    for i, w in enumerate(words):
        if not w.text.strip():
            continue
        gap = w.start - words[before].end if before is not None else 0
        before = i
        n = len(w.text)
        full = len(cur) >= limit or chars + n > style.max_chars * style.lines
        if cur and (full or gap > 0.35 or re.search(r"[.!?…।]$", words[cur[-1]].text)
                    or (len(cur) >= 2 and words[cur[-1]].text.endswith((",", ";", ":")))):
            carry: list[int] = []
            # Don't strand "the"/"and"/"to" at the end of a chunk; move it to the next one.
            if full and len(cur) > 1 and re.sub(r"[^\w']", "", words[cur[-1]].text.lower()) in WEAK_END:
                carry = [cur.pop()]
            chunks.append(Chunk(cur, words[cur[0]].start, words[cur[-1]].end))
            cur = carry
            chars = sum(len(words[j].text) + 1 for j in cur)
        cur.append(i)
        chars += n + 1
    if cur:
        chunks.append(Chunk(cur, words[cur[0]].start, words[cur[-1]].end))
    for a, b in zip(chunks, chunks[1:]):
        a.end = min(max(a.end + 0.25, a.end), b.start)
    if chunks:
        chunks[-1].end += 0.4
    return chunks


class CaptionTrack:
    def __init__(self, words: list[OutWord], style_name: str, brand: str, emphasis: set[int],
                 frame_w: int = 1080, frame_h: int = 1920, font_override: str = "", edits: dict | None = None,
                 y_override: float | None = None, size_scale: float = 1.0, color: str = "", accent2: str = "",
                 script: dict | None = None):
        words = in_script(words, script)
        if script and script.get("stress") is not None:
            emphasis = {i for i, w in enumerate(words) if w.index in set(script["stress"])}
        self.style = STYLES.get(style_name, STYLES["bold"])
        self.words = words
        self.brand = hex_rgba(brand)
        self.accent2 = hex_rgba(accent2) if accent2 else GREEN      # stressed words, in styles that colour the active one
        # A box or label keeps its own readable text colour.
        self.ink = hex_rgba(color, default=self.style.ink[:3]) if color and self.style.ink == WHITE else self.style.ink
        self.emphasis = emphasis
        self.W, self.H = frame_w, frame_h
        font = T.resolve_font(font_override, self.style.font, "AvenirNext-Heavy", "Arial-Black")
        self.tstyle = T.TextStyle(font=font, size=self.style.size * size_scale, stroke=self.style.stroke * size_scale,
                                  stroke_color=BLACK if ink_on(self.ink) == BLACK else WHITE,
                                  shadow=self.style.shadow * (size_scale if self.style.glow else 1),
                                  shadow_color=self.brand if self.style.glow else (0, 0, 0, 170),
                                  shadow_offset=(0, 0) if self.style.glow else (0, -4), box_pad=(12, 4), box_radius=16,
                                  background=self.style.bg, background_pad=(22, 10), background_radius=16)
        self.edits = {int(k): v for k, v in (edits or {}).items()}
        self.y = y_override if y_override is not None else self.style.y
        self.chunks = chunk_words(words, self.style)
        self._cache: dict[tuple, np.ndarray] = {}
        self.safe_w = frame_w - 2 * 90 - 60      # keep clear of side UI (Reels buttons on the right)

    def _word_text(self, i: int) -> str:
        w = self.edits.get(self.words[i].index, self.words[i].text)
        w = w.strip()
        if self.style.upper or (self.style.caps_emphasis and i in self.emphasis):
            w = w.upper()
        if self.style.name in NO_PUNCTUATION:
            w = w.rstrip(",.;:")
        return w

    def _sprite(self, ci: int, active: int | None) -> np.ndarray:
        key = (ci, active)
        if key in self._cache:
            return self._cache[key]
        ch = self.chunks[ci]
        texts = [self._word_text(i) for i in ch.words]
        style = self.tstyle
        # Wrap into at most `lines` lines; shrink the font if it still doesn't fit.
        scale = 1.0
        for _ in range(6):
            st = T.TextStyle(**{**style.__dict__, "size": style.size * scale})
            lines = T.wrap(texts, st, self.safe_w)
            if len(lines) <= self.style.lines and all(
                    T.measure(" ".join(texts[j] for j in ln), st) <= self.safe_w for ln in lines):
                break
            scale *= 0.88
        spans: list[list[T.Span]] = []
        for ln in lines:
            row: list[T.Span] = []
            for k, j in enumerate(ln):
                i = ch.words[j]
                is_active = i == active
                is_emph = i in self.emphasis
                color, box, sc = self.ink, None, 1.0
                hl = self.style.highlight
                if is_emph and self.style.ink == WHITE:
                    color = self.accent2 if hl == "color" else self.brand
                    sc = 1.12 if hl == "emphasis" else 1.1
                if is_active:
                    if hl == "color":
                        color = self.brand if not is_emph else self.accent2
                        sc = max(sc, self.style.active_scale)
                    elif hl == "box":
                        box = self.brand
                        color = ink_on(self.brand)
                    elif hl == "box_white":
                        box, color = WHITE, BLACK
                if hl == "fill" and (active is None or i > active):
                    color = tuple(int(c * 0.45 + 60) for c in self.ink[:3]) + (255,)      # still to come
                if self.style.reveal and active is not None and i > active:
                    color = (color[0], color[1], color[2], 0)   # not spoken yet: keep the layout, hide the word
                row.append(T.Span(texts[j], color, sc, box))
                if k < len(ln) - 1:
                    row.append(T.Span(" ", self.ink))        # on its own, so a highlight box hugs the word
            spans.append(row)
        sprite = T.render(spans, st)
        self._cache[key] = sprite
        if len(self._cache) > 400:
            self._cache.pop(next(iter(self._cache)))
        return sprite

    def chunk_at(self, t: float) -> int | None:
        for i, ch in enumerate(self.chunks):
            if ch.start - 0.05 <= t < ch.end:
                return i
        return None

    def draw(self, frame: np.ndarray, t: float, y_center: float | None = None) -> None:
        ci = self.chunk_at(t)
        if ci is None:
            return
        ch = self.chunks[ci]
        active = None
        for i in ch.words:
            if self.words[i].start - 0.04 <= t:
                active = i
        needs_active = self.style.highlight != "none" or self.style.reveal
        sprite = self._sprite(ci, active if needs_active else None)
        age = t - ch.start
        if self.style.pop and age < 0.16:
            k = max(0.0, age / 0.16)
            s = 0.78 + (1 + self.style.pop - 0.78) * k if k < 0.6 else 1 + self.style.pop * (1 - (k - 0.6) / 0.4)
            sprite = T.scale_sprite(sprite, max(0.6, s))
        h, w = sprite.shape[:2]
        yc = (y_center if y_center is not None else self.y) * self.H
        x = (self.W - w) // 2 - 20         # nudge left of the Reels action buttons
        T.blend(frame, sprite, int(x), int(yc - h / 2))
