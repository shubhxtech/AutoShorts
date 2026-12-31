"""Looks, your brand (logo, colour, font) and caption fonts."""

from __future__ import annotations

import io
import secrets
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from .. import config, looks, settings
from ..db import get_session, save
from ..models import Clip, Look, Post
from ..render import fonts

router = APIRouter(prefix="/api")
MAX_LOGO = 10 << 20


@router.get("/looks")
def list_looks():
    return looks.catalog()


class LookIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    values: dict[str, Any] = {}
    preset: str = ""


@router.post("/looks")
def save_look(body: LookIn, s: Session = Depends(get_session)):
    if not body.name.strip():
        raise HTTPException(400, "Give the look a name")
    look = save(Look(name=body.name.strip(), preset=body.preset, style=looks.clean_values(body.values)), s)
    return next(x for x in looks.mine() if x["id"] == f"my-{look.id}")


def _mine(look_id: str, s: Session) -> Look:
    n = look_id.removeprefix("my-")
    look = s.get(Look, int(n)) if n.isdigit() else None
    if look is None:
        raise HTTPException(404, "Only looks you saved can be changed")
    return look


class Rename(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@router.patch("/looks/{look_id}")
def rename_look(look_id: str, body: Rename, s: Session = Depends(get_session)):
    look = _mine(look_id, s)
    look.name = body.name.strip() or look.name
    save(look, s)
    return {"ok": True}


@router.delete("/looks/{look_id}")
def delete_look(look_id: str, s: Session = Depends(get_session)):
    """Clips already made with it keep how they look."""
    s.delete(_mine(look_id, s))
    s.commit()
    if settings.get("default_look") == look_id:
        settings.set("default_look", looks.AUTO)
    return {"ok": True}


class ApplyIn(BaseModel):
    values: dict[str, Any]
    look: str = ""


@router.post("/videos/{vid}/look")
def apply_to_video(vid: int, body: ApplyIn, s: Session = Depends(get_session)):
    """Give every clip of a video the same look. Instant: only the text layer changes, not the footage."""
    values = looks.clean_values(body.values)
    n = 0
    for c in s.exec(select(Clip).where(Clip.video_id == vid)).all():
        if not (c.meta or {}).get("base_path") or c.status == "rejected":
            continue
        if s.exec(select(Post).where(Post.clip_id == c.id, Post.status.in_(("publishing", "published")))).first():
            continue                                   # already out there: leave its file as it was posted
        meta = dict(c.meta)
        meta["overlay"] = {**(meta.get("overlay") or {}), **values}
        if body.look:
            meta["look"] = body.look
        c.meta = meta
        c.caption_style = values.get("caption_style") or c.caption_style
        save(c, s)
        n += 1
        if c.status in ("approved", "scheduled"):
            from ..jobs.queue import enqueue

            enqueue("burn_clip", {"clip_id": c.id}, priority=12, dedupe_key=f"burn:{c.id}")
    return {"clips": n}


# ---------------------------------------------------------------- brand

@router.post("/brand/logo")
async def upload_logo(file: UploadFile = File(...)):
    from PIL import Image

    data = await file.read(MAX_LOGO + 1)
    if len(data) > MAX_LOGO:
        raise HTTPException(400, "Use a logo under 10 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGBA")
            im = im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size))     # empty margins would shrink it
            im.thumbnail((1200, 1200))
            name = f"logo_{secrets.token_hex(4)}.png"
            im.save(config.paths().brand / name)
    except Exception as exc:
        raise HTTPException(400, "That file isn't a picture AutoShorts can read. Use a PNG, JPG or WebP") from exc
    # Older logo files stay: clips made with them still need them.
    settings.set("brand_logo", name)
    return looks.brand()


@router.delete("/brand/logo")
def remove_logo():
    settings.set("brand_logo", "")
    return looks.brand()


@router.post("/fonts")
async def upload_font(file: UploadFile = File(...)):
    data = await file.read(fonts.MAX_UPLOAD + 1)
    if len(data) > fonts.MAX_UPLOAD:
        raise HTTPException(400, "Use a font file under 20 MB")
    try:
        name = fonts.add(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"id": name, "fonts": fonts.catalog()}


@router.delete("/fonts/{name}")
def delete_font(name: str):
    if not fonts.remove(name):
        raise HTTPException(404)
    if settings.get("caption_font") == name:
        settings.set("caption_font", "")
    return {"fonts": fonts.catalog()}
