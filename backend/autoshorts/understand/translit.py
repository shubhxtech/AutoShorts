"""Devanagari to casual Roman spelling ("मैंने सोचा" -> "maine socha") by rule: instant, no model.

Used to search a Hindi transcript by typing in Roman letters, and for Hinglish captions when the language model
isn't running (it does better on English words written in Devanagari, like बिज़नेस)."""

from __future__ import annotations

import re
import unicodedata

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_WORD = re.compile(r"[\u0900-\u0963\u0970-\u097F]+")

CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
        "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
        "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
        "श": "sh", "ष": "sh", "स": "s", "ह": "h"}
NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "फ": "f", "ड": "d", "ढ": "dh", "य": "y"}
VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
          "ऑ": "o", "ऍ": "e"}
SIGNS = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e"}
DIGITS = {ord("०") + i: str(i) for i in range(10)}
# How people actually type the commonest words.
COMMON = {"में": "mein", "मैं": "main", "मैंने": "maine", "नहीं": "nahi", "यह": "yeh", "वह": "woh", "ये": "ye", "वो": "wo", "हाँ": "haan",
          "हां": "haan", "हूँ": "hoon", "हूं": "hoon", "हैं": "hain", "क्यों": "kyun", "क्योंकि": "kyunki", "और": "aur", "बहुत": "bahut", "अच्छा": "accha",
          "अच्छी": "acchi", "अच्छे": "acche", "मुझे": "mujhe", "आप": "aap", "आपको": "aapko", "आपके": "aapke", "आपका": "aapka", "आपकी": "aapki",
          "आज": "aaj", "काम": "kaam", "बात": "baat", "साल": "saal", "बाद": "baad", "साथ": "saath", "पास": "paas", "लोग": "log", "चाहिए": "chahiye",
          "रुपये": "rupaye", "ज़्यादा": "zyada", "ज्यादा": "zyada", "ज़िंदगी": "zindagi", "जिंदगी": "zindagi", "दोस्त": "dost", "यहाँ": "yahan", "यहां": "yahan",
          "वहाँ": "wahan", "वहां": "wahan", "कहाँ": "kahan", "कहां": "kahan"}
COMMON = {unicodedata.normalize("NFD", k): v for k, v in COMMON.items()}


def _word(w: str) -> str:
    w = unicodedata.normalize("NFD", w)
    if w in COMMON:
        return COMMON[w]
    # Units of [consonants, vowel]; vowel None is the unwritten "a", "" means the consonant is joined to the next.
    units: list[list] = []
    for ch in w:
        if ch in CONS:
            units.append([CONS[ch], None, "", ch])
        elif ch == "\u093c" and units:                                   # nukta: ज + ़ = z
            units[-1][0] = NUKTA.get(units[-1][3], units[-1][0])
        elif ch in SIGNS and units:
            units[-1][1] = SIGNS[ch]
        elif ch == "\u094d" and units:                                   # virama: no vowel
            units[-1][1] = ""
        elif ch in VOWELS:
            units.append(["", VOWELS[ch], "", ch])
        elif ch in "\u0902\u0901" and units:                             # anusvara / chandrabindu
            units[-1][2] = "n"
        elif ch == "\u0903" and units:
            units[-1][2] = "h"
    n = len(units)
    if n > 1 and units[-1][1] is None and not units[-1][2]:
        units[-1][1] = ""                                                # राम -> ram, not rama
    for i in range(n - 2, 0, -1):                                        # करना -> karna: the "a" between two full vowels goes
        if units[i][1] is None and not units[i][2] and units[i - 1][1] != "" and units[i + 1][1] and units[i][0]:
            units[i][1] = ""
    for a, b in zip(units, units[1:]):                                   # ज्ञान -> gyan, the way it's said in Hindi
        if a[3] == "ज" and a[1] == "" and b[3] == "ञ":
            a[0], b[0] = "g", "y"
    out = ""
    for i, (c, v, nasal, _raw) in enumerate(units):
        if nasal == "n" and i + 1 < n and units[i + 1][0][:1] in ("p", "b", "m"):
            nasal = "m"
        out += c + ("a" if v is None else v) + nasal
    return out


def romanise(text: str) -> str:
    """Any text: only the Devanagari words change. Punctuation, English and digits stay."""
    if not DEVANAGARI.search(text):
        return text
    return _WORD.sub(lambda m: _word(m.group()), text.replace("।", ".").translate(DIGITS))
