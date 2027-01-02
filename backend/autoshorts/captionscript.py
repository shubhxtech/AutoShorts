"""Switch a clip's captions between Devanagari, Hinglish (Roman letters) and English.

A script is a map from word index to the text shown in that word's place, so cuts, timing, the highlighted word,
subtitles, the live preview and the final render all keep working. Each one is made once and kept, together with
the hook and any corrections you made while using it, so switching back is instant.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from . import llm, logs
from .db import session
from .jobs.queue import JobContext, task
from .models import Clip, Video
from .render.captions import WEAK_END
from .understand.script import DEVANAGARI, romanise_words

log = logs.get("captions")
SCRIPTS = ("native", "latin", "english")
TEXT_KEYS = ("hook", "headline", "caption_edits")       # what belongs to one script and is put away with it


class Translated(BaseModel):
    lines: list[str] = Field(description="one English line for each numbered line, in the same order")


TRANSLATE = """You write English subtitles for short videos of Indian creators speaking Hindi or Hinglish.
Translate what they mean into short, natural spoken English, one line for each numbered line, in the same order.
The lines follow each other in one speech, so read them all first. Each line must say only what that line says: never move words to another line.
Short lines are best: these are captions.
Keep names, numbers and brand names. Don't explain, don't add anything, don't leave a line out."""


def _source(clip: Clip) -> dict[int, dict]:
    """The transcript's own words by index. `wn` is the Hindi original of a word that was romanised on arrival."""
    with session() as s:
        v = s.get(Video, clip.video_id)
    if not v or not v.transcript_path or not Path(v.transcript_path).exists():
        return {}
    words = json.loads(Path(v.transcript_path).read_text())["words"]
    return {int(w[0]): words[int(w[0])] for w in (clip.render_stats or {}).get("words") or [] if 0 <= int(w[0]) < len(words)}


def own_script(clip: Clip, language: str = "hi") -> str:
    """The script the clip was made in. Empty if it isn't a Hindi clip, so there is nothing to switch."""
    words = [str(w[1]) for w in (clip.render_stats or {}).get("words") or []]
    if any(DEVANAGARI.search(w) for w in words):
        return "native"
    if not language.startswith("hi"):
        return ""                                    # known not to be Hindi: no need to open its transcript
    return "latin" if any(w.get("wn") for w in _source(clip).values()) else ""


def current(clip: Clip, language: str = "hi") -> str:
    chosen = ((clip.meta or {}).get("overlay") or {}).get("caption_script") or {}
    return chosen.get("id") or own_script(clip, language)


def corrections(clip: Clip) -> dict[str, str]:
    """Words you fixed in the captions as they were spoken. The other scripts are made from these, not from the mistakes."""
    meta = clip.meta or {}
    own = own_script(clip)
    kept = meta.get("overlay") if current(clip) == own else ((meta.get("scripts") or {}).get(own) or {}).get("kept")
    return {str(k): str(v) for k, v in ((kept or {}).get("caption_edits") or {}).items()}


def spread(slots: list[int], text: str) -> dict[str, str]:
    """Lay a translated line over the words it was spoken in: evenly, in order, every slot either filled or empty."""
    words, n = text.split(), len(slots)
    out = {str(i): "" for i in slots}
    for k, w in enumerate(words):
        i = str(slots[min(n - 1, k * n // max(1, len(words)))])
        out[i] = f"{out[i]} {w}".strip()
    return out


def sentences(words: list[list], ends: set[int] = frozenset()) -> list[list[int]]:
    """Positions of the words of each thing said, split where the speaker does: at the end of a sentence (`ends` are the
    ones found by the language model), a pause, or a comma once there's enough to translate."""
    out: list[list[int]] = [[]]
    for i, w in enumerate(words):
        if out[-1]:
            before = str(words[i - 1][1])
            if (float(w[2]) - float(words[i - 1][3]) > 0.7 or int(w[0]) != int(words[i - 1][0]) + 1 or re.search(r"[.!?…।]$", before)
                    or int(words[i - 1][0]) in ends or (before.endswith(",") and len(out[-1]) >= 5) or len(out[-1]) >= 24):
                out.append([])
        out[-1].append(i)
    return [x for x in out if x]


def make(clip: Clip, to: str) -> dict:
    """{"words": {index: text}, "stress": [index] | None, "hook": ...} for one script."""
    fixed = corrections(clip)
    words = [[w[0], fixed.get(str(int(w[0])), w[1]), *w[2:]] for w in (clip.render_stats or {}).get("words") or []]
    source, spec = _source(clip), (clip.render_stats or {}).get("overlay") or {}
    overlay = (clip.meta or {}).get("overlay") or {}
    texts = {k: overlay.get(k) if overlay.get(k) is not None else spec.get(k) or "" for k in ("hook", "headline")}
    if to == "native":
        return {"words": {str(i): w["wn"] for i, w in source.items() if w.get("wn")}, "stress": None, "from": fixed}
    if to == "latin":
        hooks = [{"w": w, "k": k} for k, t in texts.items() for w in t.split()]
        done = romanise_words([{"w": str(w[1] if str(int(w[0])) in fixed else source.get(int(w[0]), {}).get("w") or w[1])} for w in words] + hooks)
        said, shown = done[:len(words)], done[len(words):]
        return {"words": {str(int(w[0])): d["w"] for w, d in zip(words, said)}, "stress": None, "from": fixed,
                **{k: " ".join(d["w"] for d in shown if d["k"] == k) for k in texts}}
    was = {int(words[i][0]) for i in spec.get("emphasis") or [] if i < len(words)}
    # Each word once and in the order it was spoken: a teaser at the start repeats words from later on.
    words = sorted({int(w[0]): w for w in words}.values(), key=lambda w: int(w[0]))
    out: dict[str, str] = {str(int(w[0])): "" for w in words if not str(w[1]).strip()}      # words you hid stay hidden
    words = [w for w in words if str(w[1]).strip()]
    ends = {i for i, w in source.items() if w.get("eos")}
    groups = sentences(words, ends)
    lines = [" ".join(str(words[i][1]) for i in g) for g in groups]
    extra = [k for k, t in texts.items() if t]
    lines += [texts[k] for k in extra]
    done = _translate(lines)
    stress: list[int] = []
    for g, text in zip(groups, done):
        last = words[g[-1]]
        if not (re.search(r"[.!?…।]$", str(last[1])) or int(last[0]) in ends):
            text = re.sub(r"\.$", "," if str(last[1]).endswith(",") else "", text)      # the sentence goes on in the next line
        laid = spread([int(words[i][0]) for i in g], text)
        out.update(laid)
        # As many stressed words as the Hindi line had: numbers first, then the longest.
        good = [k for k, t in laid.items() if t and not all(re.sub(r"\W", "", x).lower() in WEAK_END for x in t.split())]
        good.sort(key=lambda k: (not re.search(r"\d", laid[k]), -len(laid[k])))
        stress += [int(k) for k in good[:sum(int(words[i][0]) in was for i in g)]]
    return {"words": out, "stress": sorted(stress), "from": fixed, **dict.fromkeys(texts, ""), **dict(zip(extra, done[len(groups):]))}


def _translate(lines: list[str]) -> list[str]:
    if not llm.available():
        raise ValueError("English captions need the language model. Check it under Settings.")
    out: list[str] = []
    for i in range(0, len(lines), 12):
        part = lines[i:i + 12]
        prompt = "Translate each line.\n" + "\n".join(f"{k}. {x}" for k, x in enumerate(part, 1))
        for attempt in range(2):
            got = [re.sub(r"^\d+[.)]\s*", "", x.strip()) for x in llm.structured(Translated, TRANSLATE, prompt, max_tokens=1200, temperature=0.1 + 0.3 * attempt).lines]
            if len(got) == len(part) and all(x and not DEVANAGARI.search(x) for x in got):
                break
        else:                                    # it merged or skipped lines: one at a time can't go out of step
            got = [llm.structured(Translated, TRANSLATE, f"Translate each line.\n1. {x}", max_tokens=200, temperature=0.1).lines[0].strip() for x in part]
        out += got
    return out


def missing(clip: Clip, to: str) -> bool:
    """True if this script was never made for the clip, or the clip has since gained words or corrections it doesn't cover."""
    if to == own_script(clip):
        return False
    have = ((clip.meta or {}).get("scripts") or {}).get(to)
    if not have:
        return True
    if have.get("from", {}) != corrections(clip):
        return True
    return to != "native" and any(str(int(w[0])) not in have["words"] for w in clip.render_stats.get("words") or [])


def use(clip: Clip, to: str) -> None:
    """Show a script that has been made. The hook and corrections you had are put away with the script you leave."""
    meta = dict(clip.meta or {})
    overlay, scripts = dict(meta.get("overlay") or {}), dict(meta.get("scripts") or {})
    own, now = own_script(clip), current(clip)
    if now != to:
        scripts[now] = {**(scripts.get(now) or {}), "kept": {k: overlay[k] for k in TEXT_KEYS if overlay.get(k) is not None}}
        for k in TEXT_KEYS:
            overlay.pop(k, None)
        there = scripts.get(to) or {}
        overlay.update(there["kept"] if "kept" in there else {k: there[k] for k in ("hook", "headline") if k in there})
    if to == own:
        overlay.pop("caption_script", None)
    else:
        overlay["caption_script"] = {"id": to, "words": scripts[to]["words"], "stress": scripts[to].get("stress")}
    clip.caption_edits = overlay.get("caption_edits") or {}
    clip.hook_text = overlay.get("hook") or (clip.render_stats.get("overlay") or {}).get("hook") or clip.hook_text
    meta.update(overlay=overlay, scripts=scripts)
    clip.meta = meta


def switch(clip_id: int, to: str) -> None:
    """Make the script if needed and show it. Works on a fresh copy, so edits made meanwhile aren't lost."""
    with session() as s:
        clip = s.get(Clip, clip_id)
    if clip is None or to not in SCRIPTS or not own_script(clip):
        return
    made = make(clip, to) if missing(clip, to) else None
    with session() as s:
        clip = s.get(Clip, clip_id)
        if made:
            scripts = dict((clip.meta or {}).get("scripts") or {})
            before = dict(scripts.get(to) or {})
            if "kept" in before and before.get("from", {}) != made["from"]:      # written over words that have moved
                before["kept"] = {k: v for k, v in before["kept"].items() if k != "caption_edits"}
            scripts[to] = {**before, **made}
            clip.meta = {**(clip.meta or {}), "scripts": scripts}
        use(clip, to)
        s.add(clip)
        s.commit()


def keep_up(clip_id: int, want: str = "") -> None:
    """After a render: cover words the clip has gained, or start a new clip in the script its show asks for."""
    with session() as s:
        clip = s.get(Clip, clip_id)
    to = want or (current(clip) if clip else "")
    try:
        if clip and to and own_script(clip) and (to != current(clip) or missing(clip, to)):
            switch(clip_id, to)
    except Exception as exc:
        log.warning("captions stay in the original script: %s", exc)


@task("caption_script", lane="light", max_attempts=1)
def caption_script(ctx: JobContext, p: dict) -> None:
    ctx.progress(0.2, "writing the captions")
    switch(int(p["clip_id"]), p["to"])
