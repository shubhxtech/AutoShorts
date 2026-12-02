"""Thai language support.

Thai is written without spaces between words, and Whisper hands it back as short pieces rather than words.
Several places in the pipeline quietly assume "words are separated by spaces" and "sentences end with
punctuation". This module is where those assumptions are handled for Thai:

  segment_pieces     rebuild real words (PyThaiNLP) from Whisper's pieces, keeping a time span for each word
  tokenize           split text into words for wrapping and counting (plain spaces for other scripts)
  join_words         put words back together without a space between two Thai words
  needs_space        the same rule for one pair of neighbouring words
  is_question        Thai questions end in particles, not "?"
  normalize_for_tts  prepare narration for the local Thai voice
  lexicons           stop words, hooks, fillers, trigger and emotion words for the clip scoring

Everything here is a no-op for text without Thai letters, so English and Hindi behave exactly as before.
PyThaiNLP is a normal dependency; if it is missing, Thai text is simply not re-segmented.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Iterable
from functools import lru_cache

from . import logs

log = logs.get("thai")

_THAI = re.compile("[฀-๿]")

# A short, punctuated Thai prompt keeps Whisper writing natural Thai (and phrase breaks) on fast speech.
INITIAL_PROMPT = "สวัสดีครับ ยินดีต้อนรับกลับมานะครับ วันนี้เรามาคุยกันเรื่องนี้ ใช่ไหมครับ ไปกันเลย"

# Vowel and tone marks that sit above or below a letter and take no width of their own.
_COMBINING = frozenset(
    "ั" + "".join(chr(c) for c in range(0x0E34, 0x0E3B)) + "".join(chr(c) for c in range(0x0E47, 0x0E4F)))
# Characters a word (or a caption line) can't start with: they belong to what comes before (ฯ ะ า ำ ๆ and the marks).
_NO_START = _COMBINING | frozenset("ฯะาำๆ")


# ---------------------------------------------------------------- recognising Thai

def is_thai_char(ch: str) -> bool:
    return "฀" <= ch <= "๿"


def has_thai(text: str | None) -> bool:
    return bool(_THAI.search(text or ""))


def is_thai_language(lang: str | None) -> bool:
    """True for "th", "tha", "Thai", "th-TH", "ไทย" ... (the UI sends language names, Whisper sends codes)."""
    name = (lang or "").strip().lower()
    return name in {"th", "tha", "thai", "ไทย", "ภาษาไทย"} or name.startswith(("th-", "th_", "thai"))


def looks_thai(texts: Iterable[str], sample: int = 200) -> bool:
    """Most of the first `sample` words contain Thai letters."""
    n = hits = 0
    for t in texts:
        n += 1
        hits += has_thai(t)
        if n >= sample:
            break
    return n > 0 and hits * 2 > n


def visible_len(text: str) -> int:
    """Characters that take horizontal space (Thai vowel and tone marks don't)."""
    return sum(1 for ch in text if ch not in _COMBINING)


# ---------------------------------------------------------------- joining and splitting words

def needs_space(prev: str, nxt: str) -> bool:
    """A space goes between two neighbouring words unless both sides are written in Thai script."""
    return not (prev and nxt and is_thai_char(prev[-1]) and is_thai_char(nxt[0]))


def join_words(words: Iterable[str]) -> str:
    """Like " ".join(words) for every script except Thai, where Thai words run together."""
    out, prev = "", ""
    for w in words:
        if not w:
            continue
        if out and needs_space(prev, w):
            out += " "
        out += w
        prev = w
    return out


@lru_cache(maxsize=1)
def _tokenizer():
    try:
        from pythainlp.tokenize import word_tokenize
    except Exception as exc:  # ImportError, or a broken optional dependency
        log.warning("PyThaiNLP unavailable (%s): Thai text will not be split into words (pip install pythainlp)", exc)
        return None
    return word_tokenize


def available() -> bool:
    return _tokenizer() is not None


def _attach_non_starters(tokens: list[str]) -> list[str]:
    """Tokens that can't begin a word (ๆ, vowel and tone marks) or are only punctuation join the word before."""
    out: list[str] = []
    for t in tokens:
        if out and (t[0] in _NO_START or not any(ch.isalnum() for ch in t)):
            out[-1] += t
        else:
            out.append(t)
    return out


def _split_thai(run: str) -> list[str]:
    tok = _tokenizer()
    if tok is None:
        return [run]
    try:
        parts = tok(run, engine="newmm", keep_whitespace=False)
    except Exception as exc:
        log.warning("Thai word segmentation failed (%s); keeping the text whole", exc)
        return [run]
    return _attach_non_starters([p for p in parts if p.strip()])


def tokenize(text: str) -> list[str]:
    """Words for wrapping and counting. Spaces separate words in most scripts; Thai runs are segmented."""
    out: list[str] = []
    for piece in (text or "").split():
        out.extend(_split_thai(piece) if has_thai(piece) else [piece])
    return out


def word_count(text: str) -> int:
    return len(tokenize(text)) if has_thai(text) else len((text or "").split())


# ---------------------------------------------------------------- Whisper pieces -> words

Piece = tuple[str, float, float, float]      # raw text (leading space kept), start s, end s, probability


def _word(text: str, s: float, e: float, p: float) -> dict:
    return {"w": text, "s": round(s, 3), "e": round(max(e, s + 0.04), 3), "p": round(p, 3)}


def segment_pieces(pieces: list[Piece], pause_s: float = 0.5, batch: int = 600) -> list[dict]:
    """Turn Whisper's Thai pieces into real words.

    Whisper returns Thai as short pieces (a syllable or two, sometimes half a word). We join them, segment the
    text into dictionary words, and give every word the time span of the characters it covers, interpolated
    inside each piece. Work is done in batches that break at pauses, where a word can never straddle the cut.
    """
    out: list[dict] = []
    start = 0
    for i in range(1, len(pieces) + 1):
        if i == len(pieces) or i - start >= batch or pieces[i][1] - pieces[i - 1][2] > pause_s:
            out.extend(_segment_batch(pieces[start:i]))
            start = i
    return out


def _segment_batch(batch: list[Piece]) -> list[dict]:
    tok = _tokenizer()
    text = "".join(p[0] for p in batch)
    tokens: list[str] | None = None
    if tok is not None and has_thai(text):
        try:
            tokens = tok(text, engine="newmm", keep_whitespace=True)
        except Exception as exc:
            log.warning("Thai word segmentation failed (%s); keeping Whisper's pieces", exc)
        if tokens is not None and "".join(tokens) != text:
            tokens = None            # the tokenizer altered the text: keep Whisper's pieces rather than guess
    if tokens is None:
        return [_word(raw.strip(), s, e, p) for raw, s, e, p in batch if raw.strip()]

    # Character span of each piece's letters (the spaces around them don't carry time).
    spans: list[tuple[int, int, float, float, float]] = []
    pos = 0
    for raw, s, e, p in batch:
        lead, trail = len(raw) - len(raw.lstrip()), len(raw) - len(raw.rstrip())
        spans.append((pos + lead, pos + len(raw) - trail, s, e, p))
        pos += len(raw)
    starts = [sp[0] for sp in spans]

    def locate(c: int, end: bool) -> tuple[float, int]:
        """Time at character offset c; for an end offset, inside the piece that holds the character before it."""
        k = max(0, min(bisect_right(starts, c - 1 if end else c) - 1, len(spans) - 1))
        a, b, s, e, _ = spans[k]
        frac = min(1.0, max(0.0, (c - a) / max(1, b - a)))
        return s + frac * (e - s), k

    words: list[list] = []
    pos = 0
    for t in tokens:
        a, b = pos, pos + len(t)
        pos = b
        if not t.strip():
            continue
        t0, k0 = locate(a, False)
        t1, k1 = locate(b, True)
        prob = sum(spans[k][4] for k in range(k0, k1 + 1)) / (k1 - k0 + 1)
        words.append([t.strip(), t0, t1, prob])

    merged: list[list] = []
    for w in words:
        if merged and (w[0][0] in _NO_START or not any(ch.isalnum() for ch in w[0])):
            merged[-1][0] += w[0]
            merged[-1][2] = max(merged[-1][2], w[2])
        else:
            merged.append(w)
    return [_word(*m) for m in merged]


# ---------------------------------------------------------------- phrase rules for captions and questions

_PUNCT = " ,.;:!?…\"'()[]“”‘’"

# A caption chunk shouldn't end on one of these (they open the next phrase).
WEAK_END = frozenset({"ที่", "ซึ่ง", "และ", "หรือ", "แต่", "ของ", "ใน", "กับ", "เพื่อ", "โดย", "จาก", "ถึง", "เพราะ",
                      "ถ้า", "เมื่อ", "จะ", "ให้"})
# Sentence-final particles: a natural place to end a caption chunk.
PARTICLES = frozenset({"ครับ", "ค่ะ", "คะ", "นะ", "นะครับ", "นะคะ", "จ้ะ", "จ้า", "เนอะ", "ล่ะ"})

_QUESTION_END = ("ไหม", "มั้ย", "หรือเปล่า", "หรือไม่", "รึเปล่า", "ป่าว", "หรือยัง", "เหรอ", "หรอ", "อะไร", "ไหน",
                 "ทำไม", "ยังไง", "อย่างไร", "เท่าไหร่", "เท่าไร", "กี่โมง", "ใคร", "เมื่อไหร่", "เมื่อไร")
_TAILS = ("ครับ", "ค่ะ", "คะ", "นะ", "ล่ะ", "จ๊ะ", "จ้ะ", "เนี่ย")


def is_weak_end(text: str) -> bool:
    return text.strip(_PUNCT) in WEAK_END


def ends_phrase(text: str) -> bool:
    return text.strip(_PUNCT) in PARTICLES


def is_question(text: str) -> bool:
    """Whisper rarely writes "?" in Thai; questions end in a question word, optionally followed by ครับ/ค่ะ."""
    t = (text or "").strip()
    if t.endswith("?"):
        return True
    if not has_thai(t):
        return False
    t = t.strip(_PUNCT)
    trimmed = True
    while trimmed:
        trimmed = False
        for tail in _TAILS:
            if t.endswith(tail) and len(t) > len(tail):
                t, trimmed = t[:-len(tail)], True
    return t.endswith(_QUESTION_END)


def count_terms(text: str, terms: Iterable[str]) -> int:
    """How many of `terms` occur in `text` (substring match: robust to how a sentence was segmented)."""
    return sum(1 for t in terms if t in text)


# ---------------------------------------------------------------- lexicons (clip scoring, editing)

STOPWORDS = frozenset({
    "ที่", "และ", "หรือ", "แต่", "ของ", "ใน", "กับ", "เป็น", "มี", "ไม่", "ได้", "จะ", "ก็", "ว่า", "ให้", "นี้", "นั้น",
    "อัน", "คือ", "แล้ว", "ยัง", "เรา", "คุณ", "ผม", "ฉัน", "เขา", "มัน", "ครับ", "ค่ะ", "คะ", "นะ", "ไป", "มา", "อยู่",
    "ต้อง", "ทำ", "เลย", "จาก", "ถึง", "โดย", "เพื่อ", "ซึ่ง", "อะไร", "ยังไง", "ทำไม", "แบบ", "อย่าง", "มาก", "ก่อน",
    "หลัง", "เมื่อ", "ถ้า", "เพราะ", "ด้วย", "เอง", "เอ่อ", "อืม", "นี่", "นั่น", "ตอน", "ตัว", "คน", "การ", "ความ",
    "ใช่", "ไหม", "แค่", "ทุก", "บาง", "หลาย", "เหมือน", "ตาม", "กัน", "พอ"})

# Words that tend to open or carry high-retention moments (matched as substrings of the sentence).
TRIGGERS = ("ความลับ", "เคล็ดลับ", "ผิดพลาด", "ความผิด", "ไม่เคย", "ไม่มีใคร", "ทุกคน", "ความจริง", "โกหก", "แย่ที่สุด",
            "ดีที่สุด", "ใหญ่ที่สุด", "ล้าน", "เงิน", "รวย", "ไล่ออก", "ลาออก", "เสียชีวิต", "ตาย", "กลัว", "ช็อก",
            "ตกใจ", "เสียใจ", "เตือน", "ห้าม", "กฎ", "ทำไม", "ยังไง", "เหตุผล", "เปลี่ยน", "ล้มเหลว", "สำเร็จ", "นิสัย",
            "สมอง", "อันตราย", "ผิดกฎหมาย", "ฟรี", "เกลียด", "โกง", "หย่า", "เป็นพิษ", "ปัญหา", "สำคัญ")
EMOTION = ("ความรัก", "ที่รัก", "รักมาก", "เกลียด", "โกรธ", "ร้องไห้", "น้ำตา", "มีความสุข", "เศร้า", "ซึมเศร้า",
           "กังวล", "ตื่นเต้น", "ยอดเยี่ยม", "แย่มาก", "สวยงาม", "เจ็บปวด", "ภูมิใจ", "อาย", "อิจฉา", "ขอบคุณ", "ช็อก",
           "อกหัก", "เหงา")
INTENSIFIERS = ("มาก", "สุดๆ", "ที่สุด", "มหาศาล", "โคตร", "อย่างยิ่ง", "จริงๆ", "เหลือเชื่อ")
# First word of a sentence that leans on earlier context: a weak place to start a clip.
WEAK_OPENERS = frozenset({"และ", "แต่", "เพราะ", "เพราะว่า", "ซึ่ง", "แล้ว", "ก็", "เขา", "เธอ", "มัน", "พวกเขา", "นั่น",
                          "นั้น", "เหล่านั้น", "เอ่อ", "อืม", "ครับ", "ค่ะ", "คะ", "ที่", "ส่วน", "หรือ", "ดังนั้น",
                          "เพราะฉะนั้น", "แล้วก็", "งั้น"})
HOOK_OPENERS = ("ทำไม", "ยังไง", "ความลับ", "ไม่มีใคร", "ทุกคน", "คนส่วนใหญ่", "ถ้าคุณ", "ถ้าเรา", "หยุด", "ความจริง",
                "สิ่งที่", "เคยไหม", "รู้ไหม", "ผมเคย", "ฉันเคย", "นี่คือ", "คุณต้อง", "ให้ผมเล่า", "เดี๋ยวผมเล่า",
                "ห้าม", "เรื่องนี้")
# Clip editing: words to drop from the start of a clip, and hesitation sounds to cut anywhere.
LEADING_FILLER = frozenset({"แล้ว", "ก็", "คือ", "แต่", "และ", "ส่วน", "เพราะ", "เพราะว่า", "ดังนั้น", "งั้น", "เอ่อ",
                            "ครับ", "ค่ะ", "คะ", "นะ", "แบบ", "อ่ะ", "โอเค", "ใช่", "แล้วก็", "อ๋อ", "เออ"})
FILLERS = frozenset({"เอ่อ", "เอ้อ", "เออ", "อ่า", "อ้า", "อืม", "อึม", "เอิ่ม"})
LAUGH = re.compile(r"^5{3,}[.!]*$|(?:ฮ่า){2,}|ฮ่าๆ")


# ---------------------------------------------------------------- narration for the Thai voice

_DIGITS = ["ศูนย์", "หนึ่ง", "สอง", "สาม", "สี่", "ห้า", "หก", "เจ็ด", "แปด", "เก้า"]
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _number_words(num: str) -> str:
    """'2.5' -> 'สองจุดห้า', '1,000' -> 'หนึ่งพัน'; long or zero-padded numbers (phone numbers) read digit by digit."""
    whole, _, frac = num.replace(",", "").partition(".")
    if len(whole) > 9 or (len(whole) > 1 and whole.startswith("0")):
        out = "".join(_DIGITS[int(d)] for d in whole)
    else:
        try:
            from pythainlp.util import num_to_thaiword

            out = num_to_thaiword(int(whole))
        except Exception:
            out = "".join(_DIGITS[int(d)] for d in whole)
    if frac:
        out += "จุด" + "".join(_DIGITS[int(d)] for d in frac)
    return out


def normalize_for_tts(text: str) -> str:
    """Spell numbers out and drop what the voice can't read (it only knows Thai letters and basic punctuation)."""
    t = text.replace("%", " เปอร์เซ็นต์ ").replace("&", " และ ")
    t = _NUMBER.sub(lambda m: " " + _number_words(m.group().rstrip(",")) + " ", t)
    t = re.sub(r"[^฀-๿\s.,!?…\-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def tts_chunks(text: str, max_chars: int = 120) -> list[str]:
    """Split narration into pieces a VITS voice reads well: at sentence ends first, then on word boundaries."""
    out: list[str] = []
    for sentence in (s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if s.strip()):
        if len(sentence) <= max_chars:
            out.append(sentence)
            continue
        cur = ""
        for w in tokenize(sentence):
            cand = join_words([cur, w]) if cur else w
            if len(cand) > max_chars and cur:
                out.append(cur)
                cur = w
            else:
                cur = cand
        if cur:
            out.append(cur)
    return out
