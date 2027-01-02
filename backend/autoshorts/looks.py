"""Looks: one named choice for how the text on a clip appears, plus your own logo, colour and font.

A look is a set of overlay values (`KEYS`). The final render, the burn step and the live preview all read those
same keys, so a clip can change look instantly, and one you saved gives the same result on every video.

With no look chosen ("auto") the editor keeps doing what it did before: it varies the style between versions of a
clip and learns which one does best.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlmodel import select

from . import settings
from .config import paths
from .db import session
from .models import Look

AUTO = "auto"
DEFAULT_BRAND = "#FFD400"
# Every value a look controls, with what it means when a look leaves it out.
KEYS: dict[str, Any] = {
    "caption_style": "clean", "brand": DEFAULT_BRAND, "caption_accent2": "", "caption_color": "", "caption_font": "",
    "caption_scale": 1.0, "caption_y": -1, "hook_style": "native", "hook_font": "", "progress_bar": True,
    "logo": "", "logo_pos": "top-left", "logo_scale": 1.0,
}
LOGO_POSITIONS = ("top-left", "top-right", "bottom-left")

# `preset` is the edit style a look goes with; the rest are overlay values.
BUILTIN: list[dict] = [
    {"id": "classic", "name": "Classic", "note": "Words appear as they're said",
     "values": {"caption_style": "clean"}, "preset": "clean"},
    {"id": "podcast", "name": "Podcast", "note": "The word being said is highlighted",
     "values": {"caption_style": "karaoke", "brand": "#FF4D6D", "caption_font": "Poppins-ExtraBold"}, "preset": "clean"},
    {"id": "beast", "name": "Big energy", "note": "Loud, for hooks and motivation",
     "values": {"caption_style": "bold", "caption_font": "Montserrat-ExtraBold", "hook_style": "bold",
                "hook_font": "Montserrat-ExtraBold"}, "preset": "hype"},
    {"id": "one-word", "name": "One word", "note": "One huge word at a time",
     "values": {"caption_style": "single", "caption_font": "Anton-Regular", "hook_style": "bold",
                "hook_font": "Anton-Regular", "brand": "#FF8A00"}, "preset": "hype"},
    {"id": "focus", "name": "Sing-along", "note": "The line fills in as it's spoken",
     "values": {"caption_style": "focus", "caption_font": "Poppins-ExtraBold", "brand": "#5CE1E6", "hook_style": "dark"},
     "preset": "clean"},
    {"id": "label", "name": "Label", "note": "Dark text on a white label",
     "values": {"caption_style": "label", "caption_font": "Poppins-ExtraBold", "brand": "#FF5A36"}, "preset": "clean"},
    {"id": "tiktok", "name": "White box", "note": "The familiar TikTok highlight",
     "values": {"caption_style": "boxed"}, "preset": "clean"},
    {"id": "neon", "name": "Neon", "note": "Glowing text for dark footage",
     "values": {"caption_style": "neon", "caption_font": "Montserrat-ExtraBold", "brand": "#B14CFF", "hook_style": "dark"},
     "preset": "hype"},
    {"id": "comic", "name": "Comic", "note": "Playful, for funny moments",
     "values": {"caption_style": "pop", "caption_font": "Bangers-Regular", "hook_style": "bold",
                "hook_font": "Bangers-Regular", "brand": "#FFE600", "caption_accent2": "#FF6AD5"}, "preset": "hype"},
    {"id": "poster", "name": "Poster", "note": "Tall capitals, two words at a time",
     "values": {"caption_style": "pop", "caption_font": "BebasNeue-Regular", "hook_style": "bold",
                "hook_font": "BebasNeue-Regular", "brand": "#FF453A", "caption_accent2": "#FFD400"}, "preset": "hype"},
    {"id": "story", "name": "Story", "note": "Elegant serif for calm stories",
     "values": {"caption_style": "minimal", "caption_font": "DMSerifDisplay-Regular", "caption_scale": 1.15,
                "hook_style": "dark", "hook_font": "DMSerifDisplay-Regular", "progress_bar": False}, "preset": "minimal"},
    {"id": "quiet", "name": "Quiet", "note": "Small and simple",
     "values": {"caption_style": "minimal", "progress_bar": False}, "preset": "minimal"},
    {"id": "explainer", "name": "Explainer", "note": "Small chips, room for graphics",
     "values": {"caption_style": "chip"}, "preset": "explainer"},
    {"id": "hindi", "name": "Hindi bold", "note": "Made for Devanagari captions",
     "values": {"caption_style": "karaoke", "caption_font": "Mukta-ExtraBold", "hook_font": "Mukta-ExtraBold",
                "brand": "#FF7A00", "caption_scale": 1.08}, "preset": "clean"},
    {"id": "handwritten", "name": "Handwritten", "note": "Friendly, works in Hindi too",
     "values": {"caption_style": "focus", "caption_font": "Kalam-Bold", "hook_font": "Kalam-Bold", "brand": "#FFD400"},
     "preset": "minimal"},
]


def _saved(look: Look) -> dict:
    return {"id": f"my-{look.id}", "name": look.name, "note": "Saved by you", "values": dict(look.style or {}),
            "preset": look.preset or "", "mine": True}


def mine() -> list[dict]:
    with session() as s:
        return [_saved(x) for x in s.exec(select(Look).order_by(Look.id)).all()]


def find(look_id: str) -> dict | None:
    if not look_id or look_id == AUTO:
        return None
    return next((x for x in [*BUILTIN, *mine()] if x["id"] == look_id), None)


def clean_values(values: dict) -> dict:
    """Only keys a look can hold, with values of the right kind (they come from the dashboard)."""
    out = {}
    for k, default in KEYS.items():
        v = values.get(k)
        if v is None:
            continue
        if isinstance(default, bool):
            out[k] = bool(v)
        elif isinstance(default, (int, float)):
            out[k] = float(v)
        else:
            out[k] = str(v)[:120]
    return out


def brand() -> dict:
    """Your logo, colour and font."""
    logo = str(settings.get("brand_logo") or "")
    if logo and not logo_path(logo):
        logo = ""
    return {"logo": logo, "logo_pos": settings.get("brand_logo_pos") or "top-left",
            "logo_scale": float(settings.get("brand_logo_scale") or 1.0), "color": settings.get("brand_color") or DEFAULT_BRAND,
            "font": settings.get("caption_font") or "", "everywhere": bool(settings.get("brand_everywhere"))}


def logo_path(name: str) -> Path | None:
    """A logo file by name. Only ever inside the brand folder, whatever the name says."""
    name = Path(str(name or "")).name
    p = paths().brand / name
    return p if name and p.is_file() else None


def values_for(look: dict | None) -> dict:
    """Every overlay value for this look (None = auto), with your logo, and your colour and font if you want them everywhere."""
    b = brand()
    if look is None:
        out = {**KEYS, "brand": b["color"], "caption_font": b["font"], "hook_style": settings.get("hook_style") or "native",
               "progress_bar": bool(settings.get("progress_bar"))}
        out.pop("caption_style")                  # auto: chosen per version of the clip
    else:
        out = {**KEYS, **look["values"]}
        if b["everywhere"] and not look.get("mine"):          # one you saved already holds the colours you chose
            out["brand"] = b["color"]
            if b["font"]:
                out["caption_font"] = out["hook_font"] = b["font"]
    if b["everywhere"] and not (look or {}).get("mine"):
        out["caption_accent2"] = b["color"]                   # no stray green next to your colour
    saved = look["values"] if look and look.get("mine") else {}
    out["logo"] = "" if saved.get("logo") == "" else b["logo"]          # always your current logo, unless saved without
    out["logo_pos"], out["logo_scale"] = saved.get("logo_pos") or b["logo_pos"], saved.get("logo_scale") or b["logo_scale"]
    return out


def for_video(video, src) -> tuple[str, dict | None]:
    """The look a video uses: its own choice, else the show's, else your default."""
    from .mining.brief import show_of

    show = show_of(src)
    for look_id in (video.look, show.look if show else "", settings.get("default_look")):
        if look_id == AUTO:
            return AUTO, None
        look = find(look_id or "")
        if look:
            return look["id"], look
    return AUTO, None


def catalog() -> dict:
    from .render.fonts import catalog as fonts

    return {"looks": [{**x, "values": values_for(x)} for x in [*BUILTIN, *mine()]], "auto": values_for(None),
            "default": settings.get("default_look") or AUTO, "brand": brand(), "fonts": fonts()}
