"""Uploading a video from the dashboard: streamed straight to disk, then handed to POST /quick by its id."""

from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import config
from ..ingest.listing import AUDIO_EXTS, VIDEO_EXTS
from ..media import probe

router = APIRouter(prefix="/api")
HEADROOM = 2 << 30            # leave space for the transcript, the masters and the clips


def _folder() -> Path:
    # Uploads that never become a video are removed with the other day-old temporary files.
    return config.paths().tmp


@router.post("/uploads")
async def upload(request: Request, name: str = Query(..., max_length=500)):
    """The request body is the file itself (no form encoding), so nothing is buffered or written twice."""
    original = Path(name.replace("\\", "/")).name
    ext = Path(original).suffix.lower()
    if ext not in VIDEO_EXTS | AUDIO_EXTS:
        raise HTTPException(400, f"“{original}” isn't a video or audio file AutoShorts can read")
    size = int(request.headers.get("content-length") or 0)
    if size + HEADROOM > shutil.disk_usage(_folder()).free:
        raise HTTPException(507, f"Not enough disk space for this file ({size / 1e9:.1f} GB plus about 2 GB to work with)")
    uid = secrets.token_hex(8)
    stem = re.sub(r'[\x00-\x1f<>:"/\\|?*]', " ", Path(original).stem).strip(" .")[:60] or "video"
    dest = _folder() / f"upload_{uid}__{stem}{ext}"
    part = dest.with_name(f"upload_{uid}.part")
    try:
        with open(part, "wb") as f:
            async for chunk in request.stream():
                f.write(chunk)
        info = await run_in_threadpool(probe, part)
        if not info.duration:
            raise ValueError("no duration")
        part.rename(dest)
    except ClientDisconnect:                   # canceled in the browser: nobody is left to answer
        raise HTTPException(400, "Upload canceled") from None
    except OSError as exc:
        raise HTTPException(507, f"Couldn't save the file: {exc.strerror or exc}") from exc
    except Exception as exc:
        raise HTTPException(400, f"“{original}” couldn't be read as a video. Is the file complete?") from exc
    finally:
        part.unlink(missing_ok=True)
    return {"id": uid, "name": stem, "duration_s": info.duration}


def find(uid: str) -> Path:
    match = next(_folder().glob(f"upload_{uid}__*"), None) if re.fullmatch(r"[0-9a-f]{16}", uid) else None
    if match is None:
        raise HTTPException(400, "That upload is no longer there. Please add the file again.")
    return match


def title(path: Path) -> str:
    return path.stem.split("__", 1)[1]
