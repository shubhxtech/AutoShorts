"""Moment mining: shortlist windows, score them with the local LLM, keep the best, write packaging."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from sqlmodel import select

from .. import llm, logs, settings
from ..db import session
from ..models import Clip, Job, Moment, Source, Video
from ..understand.signals import episode_keywords, norm_word
from . import candidates as cand
from .brief import Brief, brief_for
from .prompts import (
    AVOID_SYSTEM,
    CREATIVE_SYSTEM,
    HOOK_STYLES,
    REFINE_SYSTEM,
    SCORE_SYSTEM,
    SCOUT_SYSTEM,
    BriefDirectedScore,
    BriefScore,
    Creative,
    DirectedScore,
    Hook,
    LineLabels,
    MomentScore,
    Refined,
    ScoutResult,
    avoid_prompt,
    creative_prompt,
    refine_prompt,
    score_prompt,
    scout_prompt,
)
from .request import ClipRequest, mentions

log = logs.get("miner")
MIN_RELEVANCE = 6.0         # below this (0-10) a clip isn't really about what you asked for

DEFAULT_WEIGHTS = {"hook": 0.24, "standalone": 0.16, "emotion": 0.12, "surprise": 0.12, "value": 0.12,
                   "payoff": 0.12, "quotable": 0.12}


def score_weights() -> dict[str, float]:
    learned = settings.get("score_weights") or {}
    w = {k: float(learned.get(k, v)) for k, v in DEFAULT_WEIGHTS.items()}
    total = sum(w.values()) or 1
    return {k: v / total for k, v in w.items()}


def _lines(sents: list[dict], s0: int, s1: int, origin: float) -> list[tuple[int, float, str]]:
    return [(s["i"], s["s"] - origin, s["text"]) for s in sents[s0:s1 + 1]]


def _heuristic_scores(w: cand.Window) -> MomentScore:
    f = w.features
    def c(x):
        return max(0.0, min(10.0, x))
    return MomentScore(
        hook=c(3 + 2.2 * f["hook_signal"]), standalone=c(6 - 2 * (f["hook_signal"] < 0)),
        emotion=c(3 + 6 * f["peak"]), surprise=c(3 + 4 * f["mean_intensity"]), value=5,
        payoff=c(4 + 2 * f["ends_clean"] + f["laughs"]), quotable=c(3 + 5 * f["peak"]),
        best_start=w.s0, best_end=w.s1, hook_style="bold_claim", reason="Picked by simple rules (energy, questions, pauses): the language model wasn't available")


def _template_creative(sents: list[dict], w: cand.Window, keywords: list[str]) -> Creative:
    first = sents[w.s0]["text"]
    words = first.split()
    short = " ".join(words[:8]).rstrip(",.;:") + ("…" if len(words) > 8 else "")
    top = [k for k in keywords[:6]]
    hooks = [Hook(text=short, style="bold_claim"), Hook(text="Nobody talks about this…", style="curiosity_gap"),
             Hook(text="Wait for the end 👀", style="curiosity_gap"), Hook(text=f"The truth about {top[0]}" if top else "Listen to this", style="controversy")]
    strongest = max(range(w.s0, w.s1 + 1), key=lambda i: sents[i].get("peak", 0))
    return Creative(hooks=hooks, title=short, youtube_title=short[:80], youtube_description=first[:200], tags=top,
                    instagram_caption=f"{short}\n\nWhat do you think? 👇", hashtags=[t.replace(" ", "") for t in top] + ["shorts", "podcast"],
                    emphasis=top, emoji={}, punchline_line=strongest)


def _score_all(sents, windows: list[cand.Window], title: str, brief: Brief, req: ClipRequest,
               min_s: float) -> list[MomentScore | None]:
    """Score every candidate in one batched pass (several times faster than one call each)."""
    schema = (BriefDirectedScore if brief.want else DirectedScore) if req.topic else BriefScore if brief.want else MomentScore
    prompts = [score_prompt(_lines(sents, w.s0, w.s1, w.start), title, brief.text(), req.topic, req.length) for w in windows]
    kw = {"max_tokens": 700, "temperature": 0.2, "model": settings.get("llm_fast_model")}
    try:
        results = llm.structured_many(schema, SCORE_SYSTEM, prompts, **kw)
    except llm.LLMUnavailable:
        return [None] * len(windows)
    except Exception as exc:
        log.warning("batched scoring failed (%s); scoring one by one", exc)
        results = []
        for w, prompt in zip(windows, prompts):
            try:
                results.append(llm.structured(schema, SCORE_SYSTEM, prompt, **kw))
            except Exception as exc:
                log.warning("LLM scoring failed for window %s-%s: %s", w.s0, w.s1, exc)
                results.append(None)
    return [_fit_bounds(res, w, sents, min_s) if res is not None else None for res, w in zip(results, windows)]


def _fit_bounds(res: MomentScore, w: cand.Window, sents, min_s: float) -> MomentScore:
    # Keep LLM-proposed bounds only if they're inside the window and still a valid length.
    lo, hi = sorted((res.best_start, res.best_end))
    lo, hi = max(w.s0, lo), min(w.s1, hi)
    if hi <= lo or sents[hi]["e"] - sents[lo]["s"] < min_s * 0.9:
        lo, hi = w.s0, w.s1
    res.best_start, res.best_end = lo, hi
    return res


def _llm_scout(sents: list[dict], title: str, brief: Brief, min_s: float, max_s: float,
               progress: Callable[[float, str], None], window_words: int = 2200, req: ClipRequest | None = None,
               span: tuple[int, int] | None = None, taken: list[cand.Window] = ()) -> list[cand.Window] | None:
    """Let the LLM skim the whole episode (or the part you asked for) in overlapping sections and propose story arcs.
    None means it couldn't look at all, which is different from looking and finding nothing."""
    req = req or ClipRequest()
    first, last = span or (0, len(sents) - 1)
    sections: list[tuple[int, int]] = []
    i = first
    while i <= last:
        n, j = 0, i
        while j <= last and n < window_words:
            n += len(sents[j]["text"].split())
            j += 1
        sections.append((i, j - 1))
        if j > last:
            break
        i = max(i + 1, j - max(3, (j - i) // 6))       # ~15% overlap so arcs at boundaries aren't lost
    out: list[cand.Window] = []
    progress(0.05, f"skimming the episode ({len(sections)} section{'s' if len(sections) > 1 else ''})")
    try:
        results = llm.structured_many(
            ScoutResult, SCOUT_SYSTEM,
            [scout_prompt([(x["i"], x["s"], x["text"]) for x in sents[a:b + 1]], title, brief.text(), req.topic, req.length,
                          [(w.s0, w.s1) for w in taken if w.s0 <= b and w.s1 >= a]) for a, b in sections],
            max_tokens=900, temperature=0.3, model=settings.get("llm_fast_model"))
    except Exception as exc:
        log.warning("scout pass failed: %s", exc)
        return None
    for k, ((a, b), res) in enumerate(zip(sections, results)):
        if res is None:
            log.warning("scout pass failed on section %d", k)
            continue
        for p in res.picks:
            lo, hi = sorted((p.start_line, p.end_line))
            if not (a <= lo <= b and a <= hi <= b + 8 and hi <= last):
                continue
            # Stretch or trim to a valid length on sentence boundaries.
            while hi < last and sents[hi]["e"] - sents[lo]["s"] < min_s:
                hi += 1
            while hi > lo and sents[hi]["e"] - sents[lo]["s"] > max_s * 1.6:
                hi -= 1
            dur = sents[hi]["e"] - sents[lo]["s"]
            if dur < min_s * 0.9:
                continue
            score, feats = cand.score_window(sents, lo, hi)
            feats["scout_reason"] = p.why[:120]
            out.append(cand.Window(lo, hi, sents[lo]["s"], sents[hi]["e"], score + 3.0, feats))
    log.info("scout proposed %d arcs", len(out))
    return out if any(r is not None for r in results) else None


# Hindi words a sentence can't start with (they attach to what came before).
HINDI_CONTINUATION = {"ने", "को", "से", "का", "की", "के", "में", "पर", "कि", "भी", "तक", "वाला", "वाली", "वाले"}


def snap_to_sentences(sents: list[dict], lo: int, hi: int) -> tuple[int, int]:
    """Whisper splits long sentences at pauses; never start or end a clip on a sentence fragment."""
    def continues(text: str) -> bool:
        first = text.strip()[:1]
        word = text.strip().split(" ")[0].strip(",") if text.strip() else ""
        # Lowercase start (Latin), a Hindi postposition/conjunction start, or any non-Latin line after a fragment.
        return first.islower() or word in HINDI_CONTINUATION

    while lo > 0 and not cand.finished(sents[lo - 1]) and continues(sents[lo]["text"]) \
            and sents[hi]["e"] - sents[lo - 1]["s"] < 95:
        lo -= 1
    while lo > 0 and sents[lo]["text"].strip().split(" ")[0].strip(",") in HINDI_CONTINUATION \
            and sents[hi]["e"] - sents[lo - 1]["s"] < 95:
        lo -= 1
    while hi + 1 < len(sents) and not cand.finished(sents[hi]) \
            and sents[hi + 1]["e"] - sents[lo]["s"] < 95:
        hi += 1
    return lo, hi


def _refine_request(sents: list[dict], lo: int, hi: int, title: str, req: ClipRequest,
                    span: tuple[int, int]) -> tuple[int, int, str]:
    a, b = max(span[0], lo - 10), min(span[1], hi + 15)
    lines = [(sents[i]["i"], sents[i]["s"] - sents[a]["s"], sents[i]["text"]) for i in range(a, b + 1)]
    return a, b, refine_prompt(lines, lo, hi, title, req.topic, req.length)


def _refine_many(sents: list[dict], spans: list[tuple[int, int]], title: str, min_s: float, max_s: float,
                 req: ClipRequest | None = None, within: tuple[int, int] | None = None) -> list[dict]:
    """The editor pass for several candidates in one batch: widen/tighten boundaries with context, cut tangents,
    judge if each stands alone. `within` keeps it inside the part of the video you asked for."""
    within = within or (0, len(sents) - 1)
    reqs = [_refine_request(sents, lo, hi, title, req or ClipRequest(), within) for lo, hi in spans]
    try:
        results = llm.structured_many(Refined, REFINE_SYSTEM, [r[2] for r in reqs], max_tokens=700, temperature=0.2)
    except Exception as exc:
        log.warning("editor pass failed, keeping the scored bounds: %s", exc)
        results = [None] * len(spans)
    return [_refine_result(r, sents, lo, hi, a, b, min_s, max_s, within)
            for r, (lo, hi), (a, b, _) in zip(results, spans, reqs)]


def _refine_result(r, sents, lo: int, hi: int, a: int, b: int, min_s: float, max_s: float,
                   within: tuple[int, int]) -> dict:
    if r is None:
        return {"lo": lo, "hi": hi, "drop": [], "structure": "other", "note": "", "ok": True, "sense": True}
    nlo, nhi = sorted((r.start_line, r.end_line))
    nlo, nhi = max(a, nlo), min(b, nhi)
    nlo, nhi = snap_to_sentences(sents, nlo, nhi)
    nlo, nhi = max(within[0], nlo), min(within[1], nhi)
    drop = sorted({d for d in r.drop_lines if nlo < d < nhi})          # never drop the hook or the payoff
    dur = sum(sents[i]["e"] - sents[i]["s"] for i in range(nlo, nhi + 1) if i not in drop) + 0.3 * (nhi - nlo)
    # Too long even after drops: let the editor's call stand only if it's close; otherwise cut drops back.
    span = sents[nhi]["e"] - sents[nlo]["s"]
    ok = r.makes_sense_alone and r.complete and min_s * 0.8 <= dur <= max_s and span <= dur * 1.8 + 10
    why = "" if ok else f"sense={r.makes_sense_alone} complete={r.complete} dur={dur:.0f}s"
    return {"lo": nlo, "hi": nhi, "drop": drop, "structure": r.structure, "note": r.note, "ok": ok, "why": why,
            "sense": bool(r.makes_sense_alone), "hook": max(0.0, min(10.0, float(r.opening_hook or 5)))}


def _ruled_out(sents: list[dict], spans: list[tuple[int, int]], avoid: str) -> list[bool]:
    """True for the moments that are mostly something the brief says never to pick. If the check fails, nothing is."""
    try:
        results = llm.structured_many(LineLabels, AVOID_SYSTEM, [avoid_prompt(_lines(sents, a, b, 0), avoid) for a, b in spans],
                                      max_tokens=1200, temperature=0.0, model=settings.get("llm_fast_model"))
    except Exception as exc:
        log.warning("couldn't check the brief's never-pick list: %s", exc)
        return [False] * len(spans)

    def words(text: str) -> set[str]:
        return {norm_word(w)[:5] for w in re.split(r"[\s,;/-]+", text) if len(norm_word(w)) > 2} - {"none", "and", "the", "anyth", "about"}
    listed, out = words(avoid), []
    for (a, b), r in zip(spans, results):
        bad = {x.line for x in r.labels if a <= x.line <= b and words(x.item) & listed} if r else set()
        share = sum(sents[i]["e"] - sents[i]["s"] for i in bad) / max(0.1, sum(sents[i]["e"] - sents[i]["s"] for i in range(a, b + 1)))
        if share >= 0.5:
            log.info("left out lines %s-%s: %.0f%% of it is on the brief's never-pick list", a, b, share * 100)
        out.append(share >= 0.5)
    return out


def weighted(scores: MomentScore, weights: dict[str, float]) -> float:
    return round(sum(getattr(scores, k) * v for k, v in weights.items()), 3)


def _keep_existing(video_id: int) -> tuple[list[Moment], int]:
    """Moments that already have clips (or are about to): new ones are added around them. Leftovers of an
    interrupted run, which have neither, are removed so a retry doesn't find the same clips twice."""
    with session() as s:
        moments = s.exec(select(Moment).where(Moment.video_id == video_id)).all()
        clipped = {c.moment_id for c in s.exec(select(Clip).where(Clip.video_id == video_id)).all()}
        waiting = {j.payload.get("moment_id") for j in s.exec(select(Job).where(
            Job.kind == "render_moment", Job.status.in_(("queued", "running")))).all()}
        keep = [m for m in moments if m.id in clipped | waiting]
        for m in moments:
            if m not in keep:
                s.delete(m)
        s.commit()
        for m in keep:
            s.refresh(m)
    return keep, 1 + max((int((m.meta or {}).get("batch") or 0) for m in keep), default=-1)


def mine(video: Video, src: Source, progress: Callable[[float, str], None]) -> list[Moment]:
    """Find new moments, guided by `video.request` if you asked for something, and never on top of existing clips."""
    timeline = json.loads(Path(video.timeline_path).read_text())
    transcript = json.loads(Path(video.transcript_path).read_text())
    sents = timeline["sentences"]
    if len(sents) < 3:
        return []
    brief = brief_for(src)
    req = brief.fill(ClipRequest.model_validate(video.request or {}))
    min_s, max_s = req.length or (float(settings.get("min_moment_s")), float(settings.get("max_moment_s")))
    span = _span(sents, req)
    if span is None:
        return []
    existing, batch = _keep_existing(video.id)
    taken = [cand.Window(*_lines_at(sents, m.start_s, m.end_s), m.start_s, m.end_s) for m in existing]

    def free(w: cand.Window) -> bool:
        return all(cand.overlap(w, t) <= 0.3 for t in taken)

    windows = [w for w in cand.generate(timeline, min_s, max_s) if w.s0 >= span[0] and w.s1 <= span[1] and free(w)]
    if not windows:
        return []
    keep_n = req.count or int(settings.get("moments_per_video"))
    k = max(int(settings.get("llm_candidates_per_video")), keep_n * 3)
    use_llm = llm.available()
    scouted = _llm_scout(sents, video.title, brief, min_s, max_s, progress, req=req, span=span, taken=taken) \
        if use_llm else None
    could_scout = scouted is not None
    scouted = [w for w in scouted or [] if free(w)]
    if req.topic:
        # Search the exact words too, in case the skim missed a mention. Without the LLM that's all there is.
        words = req.topic_words()
        found = [(mentions(words, " ".join(x["text"] for x in sents[w.s0:w.s1 + 1])), w) for w in windows]
        need = 1 if use_llm else (len(words) + 1) // 2
        hits = [cand.Window(w.s0, w.s1, w.start, w.end, w.heuristic + 3 * n, w.features) for n, w in found if n >= max(1, need)]
        windows = hits or ([] if could_scout or not use_llm else windows)
    # LLM-scouted arcs first (they read like an editor's picks), then the best heuristic windows.
    shortlist = cand.shortlist(scouted, k if req.topic else k // 2) if scouted else []
    for w in cand.shortlist(windows, k):
        if len(shortlist) >= k:
            break
        if all(cand.overlap(w, c) <= 0.35 for c in shortlist):
            shortlist.append(w)
    if not shortlist:
        return []
    heur = sorted(w.heuristic for w in shortlist)
    weights = score_weights()
    keywords = episode_keywords(transcript["words"], 30)

    scored: list[tuple[cand.Window, MomentScore, float]] = []
    progress(0.3, f"scoring {len(shortlist)} candidate moments")
    llm_scores = _score_all(sents, shortlist, video.title, brief, req, min_s) if use_llm else [None] * len(shortlist)
    for w, res in zip(shortlist, llm_scores):
        if res is None:
            res = _heuristic_scores(w)
        rank = heur.index(w.heuristic) / max(1, len(heur) - 1)       # 0..1 heuristic percentile
        final = 0.8 * weighted(res, weights) + 0.2 * (rank * 10) if use_llm else weighted(res, weights)
        if isinstance(res, BriefScore):
            final = 0.75 * final + 0.25 * res.fit
        if isinstance(res, DirectedScore):
            if res.relevance < MIN_RELEVANCE:
                continue                     # good or not, it isn't what you asked for
            final = 0.6 * final + 0.4 * res.relevance
        elif req.topic and use_llm:
            continue                         # the model never judged it, so we can't say it's on topic
        scored.append((w, res, round(final, 3)))

    if use_llm and brief.avoid and scored:
        progress(0.62, "leaving out what your brief rules out")
        out = _ruled_out(sents, [(r.best_start, r.best_end) for _, r, _ in scored], brief.avoid)
        scored = [x for x, bad in zip(scored, out) if not bad]

    from ..analytics.predictor import predict_moment

    min_final = float(settings.get("min_final_score"))
    scored.sort(key=lambda t: t[2], reverse=True)

    # Editor pass: fix boundaries with surrounding context, cut tangents, reject clips that don't stand alone.
    chosen: list[tuple[cand.Window, MomentScore, float, dict]] = []
    near_miss: list[tuple[float, cand.Window, MomentScore, float, dict]] = []
    refined: dict[int, dict] = {}            # index in `scored` -> editor result, filled 4 at a time

    def refine_at(i: int) -> dict:
        if i not in refined:
            batch = [j for j in range(i, len(scored)) if j not in refined][:4]
            spans = [(scored[j][1].best_start, scored[j][1].best_end) for j in batch]
            for j, r in zip(batch, _refine_many(sents, spans, video.title, min_s, max_s, req, span)):
                refined[j] = r
        return refined[i]

    for i, (w, res, final) in enumerate(scored):
        if len(chosen) >= keep_n:
            break
        if final < min_final and len(chosen) >= 2:
            continue
        if res.hook < 4 and len(near_miss) >= 4:
            continue
        edit_ = refine_at(i) if use_llm else \
            {"lo": res.best_start, "hi": res.best_end, "drop": [], "structure": "other", "note": "", "ok": True, "sense": True}
        progress(0.7 + 0.1 * len(chosen) / max(1, keep_n), f"editing clip {len(chosen) + 1}/{keep_n}")
        if "hook" in edit_:
            res.hook = edit_["hook"]         # the editor may have moved the start to a stronger line
        weak_hook = res.hook < 4            # a weak first line loses the viewer before the payoff
        if not edit_["ok"] or weak_hook:
            log.info("editor %s lines %s-%s: %s", "held back" if edit_.get("sense") else "rejected",
                     res.best_start, res.best_end, edit_.get("why") or "weak hook")
            if edit_.get("sense"):
                near_miss.append((final - (2 if weak_hook else 0), w, res, final, edit_))
            continue
        final_cut = cand.Window(edit_["lo"], edit_["hi"], sents[edit_["lo"]]["s"], sents[edit_["hi"]]["e"])
        if not free(final_cut) or any(cand.overlap(final_cut, cand.Window(e["lo"], e["hi"], sents[e["lo"]]["s"], sents[e["hi"]]["e"])) > 0.3
               for _, _, _, e in chosen):
            continue
        res.best_start, res.best_end = edit_["lo"], edit_["hi"]
        chosen.append((w, res, final, edit_))

    # Never leave a video empty: if the strict pass found fewer than two clips, use the best near-misses
    # (clips the editor said make sense, but that were a little long, loose or slow to hook).
    if len(chosen) < 2 and near_miss:
        for _, w, res, final, edit_ in sorted(near_miss, key=lambda x: -x[0]):
            if len(chosen) >= max(2, min(keep_n, 3)):
                break
            final_cut = cand.Window(edit_["lo"], edit_["hi"], sents[edit_["lo"]]["s"], sents[edit_["hi"]]["e"])
            if not free(final_cut) or any(cand.overlap(final_cut, cand.Window(e["lo"], e["hi"], sents[e["lo"]]["s"], sents[e["hi"]]["e"])) > 0.3
                   for _, _, _, e in chosen):
                continue
            # If too many lines were dropped, fall back to the continuous span.
            if sents[edit_["hi"]]["e"] - sents[edit_["lo"]]["s"] > max_s * (1.1 if req.length else 1.3):
                lo_, hi_ = edit_["lo"], edit_["hi"]
                while hi_ > lo_ and sents[hi_]["e"] - sents[lo_]["s"] > max_s:
                    hi_ -= 1
                if sents[hi_]["e"] - sents[lo_]["s"] < min_s:
                    continue                  # can't be made into a sensible clip; skip rather than ship a stub
                edit_ = {**edit_, "drop": [], "hi": hi_}
            res.best_start, res.best_end = edit_["lo"], edit_["hi"]
            chosen.append((w, res, final, edit_))

    moments: list[Moment] = []
    progress(0.85, f"writing hooks and titles for {len(chosen)} clips")
    packs: list = [None] * len(chosen)
    if use_llm and chosen:
        prompts = []
        for _w, res, _f, edit_ in chosen:
            lo, hi = res.best_start, res.best_end
            keep_lines = [i for i in range(lo, hi + 1) if i not in set(edit_["drop"])]
            prompts.append(creative_prompt([(sents[i]["i"], sents[i]["s"] - sents[lo]["s"], sents[i]["text"]) for i in keep_lines],
                                           video.title, brief.text(), _creative_language(video, src)))
        try:
            packs = llm.structured_many(Creative, CREATIVE_SYSTEM, prompts, max_tokens=1400, temperature=0.6)
        except Exception as exc:
            log.warning("LLM packaging failed: %s", exc)
    for idx, (w, res, final, edit_) in enumerate(chosen):
        lo, hi = res.best_start, res.best_end
        keep_lines = [i for i in range(lo, hi + 1) if i not in set(edit_["drop"])]
        creative = packs[idx]
        if creative is None:
            creative = _template_creative(sents, cand.Window(lo, hi, sents[lo]["s"], sents[hi]["e"]), keywords)
        creative = _clean_creative(creative, transcript["words"], sents, lo, hi)

        punch = creative.punchline_line if lo <= creative.punchline_line <= hi else None
        features = dict(w.features)
        features.update({k: getattr(res, k) for k in DEFAULT_WEIGHTS})
        drop_ranges = [[sents[i]["s"] - 0.02, sents[i]["e"] + 0.02] for i in edit_["drop"]]
        m = Moment(
            video_id=video.id, start_s=sents[lo]["s"], end_s=sents[hi]["e"],
            tight_start_s=None, tight_end_s=None,
            text=" ".join(sents[i]["text"] for i in keep_lines),
            title=creative.title, hooks=[h.model_dump() for h in creative.hooks],
            scores={k: getattr(res, k) for k in DEFAULT_WEIGHTS},
            heuristic_score=round(w.heuristic, 3), llm_score=weighted(res, weights), final_score=final,
            hook_style=res.hook_style, reason=(res.reason or edit_.get("note") or ""),
            punchline_s=([sents[punch]["s"], sents[punch]["e"]] if punch is not None and punch != lo
                         and punch not in edit_["drop"] and edit_["structure"] != "question_answer" else None),
            emphasis=creative.emphasis, emoji=creative.emoji,
            meta={"youtube_title": creative.youtube_title, "youtube_description": creative.youtube_description,
                  "tags": creative.tags, "instagram_caption": creative.instagram_caption,
                  "hashtags": creative.hashtags, "drop": drop_ranges, "structure": edit_["structure"],
                  **({} if use_llm else {"no_llm": True}), **({"batch": batch} if batch else {}),
                  **({"asked_for": req.topic} if req.topic else {})},
            features=features, status="selected",
        )
        m.predicted_score = predict_moment(m)
        with session() as s:
            s.add(m)
            s.commit()
            s.refresh(m)
        moments.append(m)
    llm.unload()
    return moments


def package(m: Moment, video: Video, src: Source) -> Moment:
    """Hook, title and post text for a passage you picked yourself, written by the language model if it's running."""
    sents = json.loads(Path(video.timeline_path).read_text())["sentences"]
    transcript = json.loads(Path(video.transcript_path).read_text())
    lo, hi = _lines_at(sents, m.start_s + 0.05, m.end_s - 0.05)
    creative = None
    if llm.available():
        try:
            creative = llm.structured(Creative, CREATIVE_SYSTEM, creative_prompt(
                _lines(sents, lo, hi, sents[lo]["s"]), video.title, brief_for(src).text(), _creative_language(video, src)),
                max_tokens=1400, temperature=0.6)
        except Exception as exc:
            log.warning("packaging failed: %s", exc)
    no_llm = creative is None
    if creative is None:
        creative = _template_creative(sents, cand.Window(lo, hi, m.start_s, m.end_s), episode_keywords(transcript["words"], 30))
    creative = _clean_creative(creative, transcript["words"], sents, lo, hi)
    own = (m.meta or {}).get("hook") or ""
    m.title = creative.title or m.title
    m.hooks = [h.model_dump() for h in creative.hooks]
    if own:
        m.hooks = [{"text": own, "style": "bold_claim"}, *m.hooks]
    m.emphasis, m.emoji = creative.emphasis, creative.emoji
    m.meta = {**(m.meta or {}), "packaged": True, "youtube_title": creative.youtube_title, "youtube_description": creative.youtube_description,
              "tags": creative.tags, "instagram_caption": creative.instagram_caption, "hashtags": creative.hashtags,
              **({"no_llm": True} if no_llm else {})}
    with session() as s:
        s.add(m)
        s.commit()
        s.refresh(m)
    return m


def _span(sents: list[dict], req: ClipRequest) -> tuple[int, int] | None:
    """First and last sentence of the part of the video to search."""
    a, b = req.start_s or 0, req.end_s if req.end_s is not None else float("inf")
    inside = [i for i, x in enumerate(sents) if x["s"] >= a - 0.5 and x["e"] <= b + 0.5]
    return (inside[0], inside[-1]) if inside else None


def _lines_at(sents: list[dict], start: float, end: float) -> tuple[int, int]:
    inside = [i for i, x in enumerate(sents) if x["e"] > start and x["s"] < end]
    return (inside[0], inside[-1]) if inside else (0, 0)


def _creative_language(video: Video, src: Source) -> str:
    from ..understand.transcribe import allowed_language

    lang = allowed_language((video.language or "en").lower())
    if lang == "hi":
        return {"latin": "hinglish", "english": "english"}.get(src.caption_script, "hindi_devanagari")
    return lang


def _clean_creative(c: Creative, words: list[dict], sents: list[dict], lo: int, hi: int) -> Creative:
    clip_words = {norm_word(w["w"]) for w in words[sents[lo]["w0"]:sents[hi]["w1"]]}
    c.emphasis = [e for e in c.emphasis if norm_word(e) in clip_words][:10]
    c.emoji = {k: v for k, v in (c.emoji or {}).items() if norm_word(k) in clip_words and len(v) <= 4}
    seen, hooks = set(), []
    for h in c.hooks:
        t = re.sub(r"\s+", " ", h.text.replace("#", "")).strip().strip('"')
        if t and t.lower() not in seen:
            seen.add(t.lower())
            hooks.append(Hook(text=t[:70], style=h.style))
    if not hooks:
        hooks = [Hook(text=sents[lo]["text"][:60], style="bold_claim")]
    c.hooks = hooks[:5]
    c.hashtags = [re.sub(r"[^\w\u0900-\u097F]", "", h.lstrip("#")) for h in c.hashtags if h.strip("# ")][:15]
    c.tags = [t.strip() for t in c.tags if t.strip()][:12]
    c.youtube_title = c.youtube_title.strip()[:95]
    return c


__all__ = ["mine", "HOOK_STYLES", "score_weights"]
