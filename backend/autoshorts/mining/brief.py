"""The brief for a show: what it is, what to look for, and what to leave out. Written once, used on every video."""

from __future__ import annotations

from dataclasses import dataclass

from ..db import session
from ..models import Show, Source
from .request import ClipRequest


@dataclass
class Brief:
    niche: str = ""
    about: str = ""
    want: str = ""
    avoid: str = ""
    min_s: float | None = None
    max_s: float | None = None
    count: int | None = None

    def text(self) -> str:
        """The lines every prompt starts with."""
        out = [f"Page niche: {self.niche or 'general'}"]
        if self.about:
            out.append(f"About this show and its viewers: {self.about}")
        if self.want:
            out.append(f"The creator's brief, look for: {self.want}")
        if self.avoid:
            out.append(f"The creator's brief, never pick: {self.avoid}")
        return "\n".join(out)

    def fill(self, req: ClipRequest) -> ClipRequest:
        """What you asked for this time wins; the show's usual length and number fill the gaps."""
        new = {}
        if not (req.min_s or req.max_s) and (self.min_s or self.max_s):
            new.update(min_s=self.min_s, max_s=self.max_s)
        if not req.count and self.count:
            new["count"] = self.count
        return ClipRequest.model_validate({**req.model_dump(), **new}) if new else req


def show_of(src: Source | None) -> Show | None:
    if src is None or not src.show_id:
        return None
    with session() as s:
        return s.get(Show, src.show_id)


def brief_for(src: Source) -> Brief:
    show = show_of(src)
    if show is None:
        return Brief(niche=src.niche)
    return Brief(niche=src.niche or show.niche, about=show.about, want=show.want, avoid=show.avoid,
                 min_s=show.min_s, max_s=show.max_s, count=show.count)
