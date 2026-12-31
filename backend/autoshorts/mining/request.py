"""What you asked for: a topic, a length, how many clips, and which part of the video. All optional."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from .. import settings
from ..understand.signals import STOPWORDS, norm_word

# Words people use to phrase a request, which say nothing about the topic itself.
ASKING = {"about", "clip", "clips", "moment", "moments", "part", "parts", "video", "find", "give", "show", "talk", "talks",
          "talking", "says", "said", "where", "when", "anything", "everything", "something", "best", "please", "only"}


class ClipRequest(BaseModel):
    topic: str = Field("", max_length=300, description="what the clips should be about, in your own words")
    min_s: float | None = Field(None, ge=5, le=170, description="shortest clip, seconds")
    max_s: float | None = Field(None, ge=10, le=180, description="longest clip, seconds")
    count: int | None = Field(None, ge=1, le=20, description="how many clips")
    start_s: float | None = Field(None, ge=0, description="only look after this point of the video, seconds")
    end_s: float | None = Field(None, ge=0, description="only look before this point of the video, seconds")

    @field_validator("topic", mode="before")
    @classmethod
    def _topic(cls, v):
        return re.sub(r"\s+", " ", str(v or "")).strip()

    @model_validator(mode="after")
    def _order(self):
        if self.min_s and self.max_s and self.min_s >= self.max_s:
            raise ValueError("The shortest clip must be shorter than the longest")
        if self.end_s is not None and self.end_s - (self.start_s or 0) < 10:
            raise ValueError("The part of the video to search must be at least 10 seconds long")
        return self

    def saved(self) -> dict:
        return self.model_dump(exclude_none=True, exclude_defaults=True)

    @property
    def length(self) -> tuple[float, float] | None:
        """The lengths you asked for, or None to use the usual ones."""
        if not (self.min_s or self.max_s):
            return None
        lo, hi = self.min_s or float(settings.get("min_moment_s")), self.max_s or float(settings.get("max_moment_s"))
        if lo >= hi:                                   # only one end was given, on the far side of the default
            lo, hi = (lo, min(180.0, lo * 1.8)) if self.min_s else (hi * 0.5, hi)
        return lo, hi

    def topic_words(self) -> set[str]:
        words = {norm_word(w) for w in self.topic.split()}
        return {w for w in words if len(w) > 1 and w not in STOPWORDS and w not in ASKING}

    def describe(self) -> str:
        """For "No clips … in this video"."""
        out = f" about “{self.topic}”" if self.topic else ""
        if self.length:
            out += " of {:.0f}-{:.0f} seconds".format(*self.length)
        if self.start_s or self.end_s is not None:
            out += f" between {_clock(self.start_s or 0)} and {_clock(self.end_s) if self.end_s is not None else 'the end'}"
        return out


def _clock(s: float) -> str:
    h, m = divmod(int(s) // 60, 60)
    return f"{h}:{m:02d}:{int(s) % 60:02d}" if h else f"{m}:{int(s) % 60:02d}"


def mentions(topic: set[str], text: str) -> int:
    """How many of the topic's words the text contains (allowing for endings: "invest" finds "investing")."""
    words = {norm_word(w) for w in text.split()}
    def hit(t: str) -> bool:
        stem = t[:max(4, len(t) - 2)] if len(t) >= 4 else ""
        return t in words or bool(stem) and any(w.startswith(stem) for w in words)
    return sum(hit(t) for t in topic)
