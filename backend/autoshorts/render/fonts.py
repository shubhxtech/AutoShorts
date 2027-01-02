"""Caption fonts you can choose: open-licensed ones fetched on first use, plus any you upload.

A font is known by its PostScript name everywhere (settings, looks, the final render, the live preview), and
the same file is used by all of them, so what you see in the editor is what gets burned in.
"""

from __future__ import annotations

import re
import struct
import threading
from pathlib import Path

from .. import logs
from ..config import paths

log = logs.get("fonts")
_G = "https://github.com/google/fonts/raw/main/ofl/"

# PostScript name -> (label, weight, has Devanagari, url). All SIL Open Font License.
LIBRARY: dict[str, tuple[str, int, bool, str]] = {
    "Montserrat-ExtraBold": ("Montserrat", 800, False,
                             "https://github.com/JulietaUla/Montserrat/raw/master/fonts/ttf/Montserrat-ExtraBold.ttf"),
    "Poppins-ExtraBold": ("Poppins", 800, True, _G + "poppins/Poppins-ExtraBold.ttf"),
    "Mukta-ExtraBold": ("Mukta", 800, True, _G + "mukta/Mukta-ExtraBold.ttf"),
    "Anton-Regular": ("Anton", 400, False, _G + "anton/Anton-Regular.ttf"),
    "BebasNeue-Regular": ("Bebas Neue", 400, False, _G + "bebasneue/BebasNeue-Regular.ttf"),
    "Bangers-Regular": ("Bangers", 400, False, _G + "bangers/Bangers-Regular.ttf"),
    "DMSerifDisplay-Regular": ("DM Serif", 400, False, _G + "dmserifdisplay/DMSerifDisplay-Regular.ttf"),
    "Kalam-Bold": ("Kalam", 700, True, _G + "kalam/Kalam-Bold.ttf"),
}
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
MAX_UPLOAD = 20 << 20

_lock = threading.Lock()
_registered: set[str] = set()       # with CoreText, in this process


def _custom_dir() -> Path:
    d = paths().fonts / "custom"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _custom_file(name: str) -> Path | None:
    if not SAFE_NAME.match(name or ""):
        return None
    return next((p for p in (_custom_dir() / f"{name}{ext}" for ext in (".ttf", ".otf")) if p.is_file()), None)


def known(name: str) -> bool:
    return name in LIBRARY or _custom_file(name) is not None


def file_for(name: str) -> Path | None:
    """The font file, downloaded if needed. None when it isn't one of ours, or can't be fetched right now."""
    custom = _custom_file(name)
    if custom or name not in LIBRARY:
        return custom
    p = paths().fonts / f"{name}.ttf"
    if p.exists():
        return p
    import httpx

    with _lock:
        if p.exists():
            return p
        try:
            r = httpx.get(LIBRARY[name][3], timeout=30, follow_redirects=True)
            r.raise_for_status()
            read_names(r.content)                 # an error page isn't a font
            tmp = p.with_suffix(f".{threading.get_ident()}.part")
            tmp.write_bytes(r.content)
            tmp.replace(p)
        except Exception as exc:
            log.warning("couldn't download the font %s (%s); using the style's own font", name, exc)
            return None
    return p


def weight(name: str) -> int:
    if name in LIBRARY:
        return LIBRARY[name][1]
    p = _custom_file(name)
    try:
        return read_names(p.read_bytes())["weight"] if p else 800
    except ValueError:
        return 800


def register_coretext(name: str) -> None:
    """Make one of our fonts available to CoreText in this process, without installing it on the Mac."""
    if name in _registered or not known(name):
        return
    p = file_for(name)
    if p is None:
        return                                    # try again next time: we may be back online
    import CoreText
    from Foundation import NSURL

    CoreText.CTFontManagerRegisterFontsForURL(NSURL.fileURLWithPath_(str(p)), CoreText.kCTFontManagerScopeProcess, None)
    _registered.add(name)


def catalog() -> list[dict]:
    out = [{"id": k, "name": label, "devanagari": deva, "custom": False} for k, (label, _w, deva, _u) in LIBRARY.items()]
    for p in sorted(_custom_dir().glob("*.[to]tf")):
        try:
            info = read_names(p.read_bytes())
        except ValueError:
            continue
        out.append({"id": p.stem, "name": info["family"] or p.stem, "devanagari": info["devanagari"], "custom": True})
    return out


def add(data: bytes) -> str:
    """Save an uploaded font. Returns its name."""
    info = read_names(data)
    name = re.sub(r"[^A-Za-z0-9._-]", "", info["postscript"])
    if not SAFE_NAME.match(name):
        raise ValueError("This font file has no usable name")
    if name in LIBRARY:
        return name
    for ext in (".ttf", ".otf"):
        (_custom_dir() / f"{name}{ext}").unlink(missing_ok=True)
    (_custom_dir() / f"{name}{'.otf' if data[:4] == b'OTTO' else '.ttf'}").write_bytes(data)
    return name


def remove(name: str) -> bool:
    p = _custom_file(name)
    if p:
        p.unlink(missing_ok=True)
    return p is not None


def read_names(data: bytes) -> dict:
    """PostScript name, family and weight of a TrueType/OpenType file. ValueError if it isn't one."""
    try:
        if data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true"):
            raise ValueError("Use a .ttf or .otf font file")
        tables = {}
        for i in range(struct.unpack(">H", data[4:6])[0]):
            tag, _sum, off, length = struct.unpack(">4sLLL", data[12 + 16 * i:28 + 16 * i])
            tables[tag] = (off, length)
        off, _ = tables[b"name"]
        count, strings = struct.unpack(">HH", data[off + 2:off + 6])
        names: dict[int, str] = {}
        for i in range(count):
            plat, _enc, _lang, nid, length, at = struct.unpack(">6H", data[off + 6 + 12 * i:off + 18 + 12 * i])
            raw = data[off + strings + at:off + strings + at + length]
            text = raw.decode("utf-16-be" if plat in (0, 3) else "latin-1", "ignore").strip("\x00 ")
            if text and (nid not in names or plat == 3):
                names[nid] = text
        w, deva = 800, False
        if b"OS/2" in tables:
            o = tables[b"OS/2"][0]
            w = struct.unpack(">H", data[o + 4:o + 6])[0]
            deva = bool(struct.unpack(">L", data[o + 42:o + 46])[0] >> 15 & 1)      # Unicode range bit 15
        return {"postscript": names.get(6, ""), "family": names.get(16) or names.get(1, ""),
                "weight": min(900, max(100, w)), "devanagari": deva}
    except (struct.error, KeyError, IndexError) as exc:
        raise ValueError("This font file is damaged or not supported") from exc
