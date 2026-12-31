"""SRT and VTT files for a clip, timed to its final cut and using your caption corrections."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..models import Clip, Video
from . import edl as E

LINE = 42                 # characters per line, two lines per cue: the usual limit for readable subtitles
MAX_S = 6.0
PAUSE_S = 0.6


def final_words(clip: Clip, video: Video | None) -> list[tuple[str, float, float]]:
    """(text, start, end) for every word that is still in the clip after your cuts."""
    from ..pipeline import cut_ranges

    ranges = cut_ranges(clip)
    if ranges and video and video.transcript_path:
        source = json.loads(Path(video.transcript_path).read_text())["words"]
        words = [(w.index, w.text, w.start, w.end) for w in E.from_ranges(source, ranges).words]
    else:
        words = [tuple(w[:4]) for w in (clip.render_stats or {}).get("words", [])]
    script = (((clip.meta or {}).get("overlay") or {}).get("caption_script") or {}).get("words") or {}
    words = [(i, script.get(str(i), text), a, b) for i, text, a, b in words]
    edits = {**(clip.caption_edits or {}), **(((clip.meta or {}).get("overlay") or {}).get("caption_edits") or {})}
    out = [(str(edits.get(str(i), text)).strip(), float(a), float(b)) for i, text, a, b in words]
    return [w for w in out if w[0]]


def cues(words: list[tuple[str, float, float]]) -> list[tuple[float, float, str]]:
    groups: list[list[tuple[str, float, float]]] = []
    for w in words:
        cur = groups[-1] if groups else None
        if cur:
            text = " ".join(x[0] for x in cur)
            ended = re.search(r"[.!?…।॥][\"')\]]*$", text) or (len(text) > LINE and text.endswith((",", ";", ":")))
            if not (ended or w[1] - cur[-1][2] > PAUSE_S or len(text) + 1 + len(w[0]) > 2 * LINE or w[2] - cur[0][1] > MAX_S):
                cur.append(w)
                continue
        groups.append([w])
    out = []
    for k, g in enumerate(groups):
        start, end = g[0][1], g[-1][2]
        until = groups[k + 1][0][1] if k + 1 < len(groups) else end + 0.5
        out.append((start, max(end, min(until, max(end + 0.2, start + 1.0))), _lines([w[0] for w in g])))
    return out


def _lines(words: list[str]) -> str:
    text = " ".join(words)
    if len(text) <= LINE:
        return text
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))), default=0)
    return " ".join(words[:cut]) + "\n" + " ".join(words[cut:]) if cut else text


def _time(s: float, sep: str) -> str:
    ms = max(0, round(s * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}{sep}{ms % 1000:03d}"


def srt(items: list[tuple[float, float, str]]) -> str:
    return "\n".join(f"{n}\n{_time(a, ',')} --> {_time(b, ',')}\n{text}\n" for n, (a, b, text) in enumerate(items, 1))


def vtt(items: list[tuple[float, float, str]]) -> str:
    safe = [(a, b, t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")) for a, b, t in items]
    return "WEBVTT\n\n" + "\n".join(f"{_time(a, '.')} --> {_time(b, '.')}\n{text}\n" for a, b, text in safe)
