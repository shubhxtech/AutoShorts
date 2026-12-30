"""v0.4: first-run problems, upgrades, uploads, directed clips and exports."""

import sqlite3
import threading

import pytest
from fastapi.testclient import TestClient
from sqlmodel import create_engine

from autoshorts import llm, settings
from autoshorts.api.app import app
from autoshorts.api.security import HEADER, token
from autoshorts.db import add_missing_columns, save, session
from autoshorts.models import Job, Setting, Source, Video


@pytest.fixture
def api():
    return TestClient(app, base_url="http://localhost:3000", headers={HEADER: token()})


@pytest.fixture
def clean_settings():
    def wipe():
        with session() as s:
            for k in ("llm_server_url", "llm_server_model", "repaired_shadowed_env", "hook_seconds"):
                row = s.get(Setting, k)
                if row:
                    s.delete(row)
            s.commit()
    wipe()
    yield
    wipe()


DOCKER_URL = "http://ollama:11434/v1"


def make_video(**kw) -> Video:
    src = save(Source(name="t", kind="direct_url", url="u", rights_type="own", proof_notes="ok"))
    return save(Video(**{"source_id": src.id, "external_id": f"x{src.id}", "url": "https://x/v", "title": "Talk", **kw}))


# ---------------------------------------------------------------- settings in Docker

def test_saving_a_setting_keeps_the_docker_llm(api, clean_settings, monkeypatch):
    monkeypatch.setenv("AUTOSHORTS_LLM_URL", DOCKER_URL)
    shown = api.get("/api/settings").json()
    assert shown["llm_server_url"] == DOCKER_URL                       # what the page shows is what is used
    # An old dashboard sends the whole page back: nothing you didn't change may be stored.
    api.put("/api/settings", json={**{k: v for k, v in shown.items() if k[0] != "_"}, "hook_seconds": 4.5})
    assert settings.get("hook_seconds") == 4.5 and settings.get("llm_server_url") == DOCKER_URL
    with session() as s:
        assert s.get(Setting, "llm_server_url") is None
    settings.update({"llm_server_url": "http://lmstudio:1234/v1"})      # a real choice still wins
    assert settings.get("llm_server_url") == "http://lmstudio:1234/v1"


def test_broken_docker_installs_are_repaired_once(clean_settings, monkeypatch):
    monkeypatch.setenv("AUTOSHORTS_LLM_URL", DOCKER_URL)
    default = settings.DEFAULTS["llm_server_url"]
    settings.set("llm_server_url", default)
    assert settings.get("llm_server_url") == default
    assert settings.repair_shadowed_env() == ["llm_server_url"]
    assert settings.get("llm_server_url") == DOCKER_URL
    settings.set("llm_server_url", default)                            # chosen on purpose afterwards
    assert settings.repair_shadowed_env() == [] and settings.get("llm_server_url") == default


# ---------------------------------------------------------------- the LLM is really there

def test_llm_status_explains_what_is_missing(monkeypatch):
    vals = {"llm_enabled": True, "llm_backend": "server", "llm_server_url": "http://x:11434/v1", "llm_server_model": "qwen3:8b"}
    monkeypatch.setattr(settings, "get", lambda k, d=None: vals.get(k, d))
    monkeypatch.setattr(llm, "_server_models", lambda: None)
    assert not llm.available() and "no LLM server" in llm.status()["detail"]
    monkeypatch.setattr(llm, "_server_models", lambda: [{"id": "llama3:latest"}])
    st = llm.status()
    assert not st["ok"] and "isn't installed" in st["detail"] and st["command"] == "ollama pull qwen3:8b"
    monkeypatch.setattr(llm, "_server_models", lambda: [{"id": "qwen3:8b"}])
    assert llm.available()
    vals["llm_server_model"] = "llama3"                                 # Ollama's implicit :latest
    monkeypatch.setattr(llm, "_server_models", lambda: [{"id": "llama3:latest"}])
    assert llm.available()
    monkeypatch.setattr(llm, "_server_models", lambda: [{"id": "/models/a.gguf", "owned_by": "llamacpp"}])
    assert llm.available()


# ---------------------------------------------------------------- failed videos

def test_failures_say_whether_a_retry_is_coming_and_retry_works_at_once(api, monkeypatch):
    from autoshorts import pipeline
    from autoshorts.jobs.queue import JobContext, enqueue
    from autoshorts.models import utcnow

    v = make_video(status="queued")

    def boom(ctx, p):
        raise RuntimeError("Video unavailable")

    monkeypatch.setattr(pipeline, "_process_video", boom)
    job = enqueue("process_video", {"video_id": v.id}, dedupe_key=f"process:{v.id}", delay_s=600)
    job.attempts = 1
    with pytest.raises(RuntimeError):
        pipeline.process_video(JobContext(job), {"video_id": v.id})
    out = api.get(f"/api/videos/{v.id}").json()
    assert out["status"] == "queued" and "Trying again" in out["stage_message"] and out["error"] == "Video unavailable"
    job.attempts = job.max_attempts
    with pytest.raises(RuntimeError):
        pipeline.process_video(JobContext(job), {"video_id": v.id})
    assert api.get(f"/api/videos/{v.id}").json()["status"] == "failed"

    assert api.post(f"/api/videos/{v.id}/process").status_code == 200    # Retry: the waiting job runs now
    with session() as s:
        assert s.get(Job, job.id).run_after.replace(tzinfo=None) <= utcnow().replace(tzinfo=None)
        s.delete(s.get(Job, job.id))
        s.commit()


# ---------------------------------------------------------------- uploads and links

@pytest.fixture
def video_file(tmp_path):
    from autoshorts.media import ffmpeg

    p = tmp_path / "मेरा talk.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=160x90:d=1", "-f", "lavfi", "-i", "sine=d=1", "-shortest", str(p))
    return p


def test_upload_becomes_a_video_and_leaves_no_second_copy(api, video_file):
    from autoshorts import config

    r = api.post("/api/uploads", params={"name": video_file.name}, content=video_file.read_bytes())
    assert r.status_code == 200, r.text
    up = r.json()
    ask = {"upload_id": up["id"], "rights_type": "own"}
    assert api.post("/api/quick", json=ask).status_code == 400            # the rights check still applies
    v = api.post("/api/quick", json={**ask, "attest": True}).json()["video"]
    assert v["title"] == "मेरा talk"
    from pathlib import Path

    stored = Path(v["url"])
    assert stored.exists() and stored.is_relative_to(config.paths().library)
    assert not list(config.paths().tmp.glob("upload_*"))
    # The pipeline picks it up from there, in place.
    from autoshorts.ingest.download import download

    with session() as s:
        video, src = s.get(Video, v["id"]), s.get(Source, v["source_id"])
    assert download(video, src, lambda *a: None) == stored
    assert api.post("/api/quick", json={**ask, "attest": True}).status_code == 400    # an id works once


def test_bad_uploads_are_refused_and_cleaned_up(api):
    from autoshorts import config

    assert api.post("/api/uploads", params={"name": "notes.txt"}, content=b"hi").status_code == 400
    assert api.post("/api/uploads", params={"name": "../../evil.mp4"}, content=b"not a video").status_code == 400
    assert not list(config.paths().tmp.glob("upload_*"))
    for uid in ("../../secrets", "*", "0" * 16):
        assert api.post("/api/quick", json={"upload_id": uid, "attest": True}).status_code == 400


def test_mistyped_paths_and_bare_links():
    from fastapi import HTTPException

    from autoshorts.api.routes import _as_link

    assert _as_link("youtube.com/watch?v=abc") == "https://youtube.com/watch?v=abc"
    assert _as_link("https://youtu.be/abc") == "https://youtu.be/abc"
    for bad in ("/Users/me/nope.mp4", "~/nope.mov", "C:\\Videos\\nope.mp4", "nope.mp4", "hello there"):
        with pytest.raises(HTTPException):
            _as_link(bad)


# ---------------------------------------------------------------- clips about what you asked for

@pytest.fixture
def talk(tmp_path):
    """A ten-minute talk: sentences 40-51 are about sailing, everything else about budgets."""
    import json

    from conftest import make_words

    from autoshorts.understand.transcribe import build_sentences

    lines = [("Sailing across the ocean taught me how the wind decides everything." if 40 <= i < 52 else
              "Most people never check the monthly budget until it is too late.") for i in range(120)]
    words = make_words(" ".join(lines), dur=0.35, gap=0.05, pauses={i * 11 + 10: 0.5 for i in range(120)})
    sents = build_sentences(words)
    assert len(sents) == 120
    for i, x in enumerate(sents):
        x["i"] = i
    (tmp_path / "t.json").write_text(json.dumps({"words": words, "language": "en"}))
    (tmp_path / "l.json").write_text(json.dumps({"sentences": sents, "duration": sents[-1]["e"]}))
    return make_video(status="ready", transcript_path=str(tmp_path / "t.json"), timeline_path=str(tmp_path / "l.json"),
                      duration_s=sents[-1]["e"]), sents


@pytest.fixture
def fake_llm(monkeypatch):
    """Answers the way a sensible model would, from the text in each prompt. Records the prompts."""
    import re

    from autoshorts.mining.prompts import MomentScore, Refined, ScoutResult

    seen = []

    def answer(schema, system, users, **kw):
        out = []
        for u in users:
            seen.append((schema.__name__, u))
            lines = [int(n) for n in re.findall(r"\[(\d+)\]", u)]
            sail = [int(n) for n in re.findall(r"\[(\d+)\] \([^)]*\) Sailing", u)]
            topic = "asked for clips about: sailing" in u
            if schema is ScoutResult:
                picks = [{"start_line": sail[0], "end_line": sail[-1], "why": "x"}] if topic and sail else []
                out.append(ScoutResult(picks=picks))
            elif issubclass(schema, MomentScore):
                extra = {"relevance": 10 * len(sail) / len(lines)} if topic else {"relevance": 0}
                out.append(schema(hook=8, standalone=8, emotion=7, surprise=7, value=7, payoff=8, quotable=7,
                                  best_start=lines[0], best_end=lines[-1], reason="A clear story", **extra))
            elif schema is Refined:
                a, b = map(int, re.search(r"clip is lines (\d+)-(\d+)", u).groups())
                out.append(Refined(start_line=a, end_line=b, makes_sense_alone=True, complete=True, opening_hook=8))
            else:
                out.append(None)                  # packaging falls back to templates
        return out

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "structured_many", answer)
    monkeypatch.setattr(llm, "unload", lambda: None)
    return seen


def _mine(video, **request):
    from autoshorts.mining.miner import mine

    video.request = request
    with session() as s:
        src = s.get(Source, video.source_id)
    return mine(video, src, lambda *a: None)


def test_topic_gives_only_clips_about_it(talk, fake_llm):
    video, sents = talk
    found = _mine(video, topic="sailing", min_s=15, max_s=30)
    assert found and all("Sailing" in m.text for m in found)
    assert all(m.text.count("Sailing") >= m.text.count("budget") for m in found)
    assert all(m.end_s - m.start_s <= 33 for m in found)
    assert found[0].meta["asked_for"] == "sailing" and found[0].reason == "A clear story"
    kinds = {k for k, u in fake_llm if "asked for clips about: sailing" in u}
    assert {"ScoutResult", "DirectedScore"} <= kinds                       # guides both passes


def test_nothing_on_topic_gives_nothing_rather_than_filler(talk, fake_llm):
    assert _mine(talk[0], topic="volcanoes") == []


def test_topic_without_the_llm_matches_words_only(talk, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(llm, "unload", lambda: None)
    found = _mine(talk[0], topic="the clip about sailing", count=2)
    assert found and all("Sailing" in m.text and m.meta["no_llm"] for m in found)
    assert _mine(talk[0], topic="volcanoes") == []


def test_count_and_time_range(talk, fake_llm):
    video, sents = talk
    found = _mine(video, count=2, start_s=300, end_s=480)
    assert len(found) == 2 and all(m.start_s >= 299 and m.end_s <= 481 for m in found)


def test_find_more_keeps_existing_clips_and_avoids_them(talk, fake_llm):
    from sqlmodel import select

    from autoshorts.models import Clip, Moment

    video, _ = talk
    first = _mine(video, count=3)
    for m in first:
        save(Clip(moment_id=m.id, video_id=video.id, source_id=video.source_id, variant="A", status="review"))
    more = _mine(video, count=3)
    assert len(more) == 3 and all(m.meta["batch"] == 1 for m in more)
    for a in first:
        for b in more:
            assert min(a.end_s, b.end_s) - max(a.start_s, b.start_s) <= 0.31 * min(a.end_s - a.start_s, b.end_s - b.start_s)
    # The second batch has no clips yet, as after a crash: trying again replaces it instead of doubling it.
    again = _mine(video, count=3)
    with session() as s:
        ids = {m.id for m in s.exec(select(Moment).where(Moment.video_id == video.id)).all()}
    assert ids == {m.id for m in first} | {m.id for m in again}


def test_find_more_api_saves_the_request(api):
    v = make_video(status="ready")
    bad = api.post(f"/api/videos/{v.id}/find", json={"min_s": 60, "max_s": 30})
    assert bad.status_code == 422 and "shorter" in bad.text
    assert api.post(f"/api/videos/{v.id}/find", json={"topic": " his  first job ", "count": 4}).status_code == 200
    out = api.get(f"/api/videos/{v.id}").json()
    assert out["request"] == {"topic": "his first job", "count": 4} and out["status"] == "queued"
    assert api.post(f"/api/videos/{v.id}/find", json={}).status_code == 409          # already on it
    api.post(f"/api/videos/{v.id}/cancel")


def test_adding_a_known_link_again_searches_it_instead(api):
    v = make_video(status="ready", url="https://example.com/known")
    ask = {"url": "https://example.com/known", "attest": True}
    assert api.post("/api/quick", json=ask).json()["started"] is False
    res = api.post("/api/quick", json={**ask, "request": {"topic": "pricing"}}).json()
    assert res["duplicate"] and res["started"] and res["video"]["request"] == {"topic": "pricing"}
    api.post(f"/api/videos/{v.id}/cancel")


def test_request_lengths_make_sense_when_only_one_is_given():
    from autoshorts.mining.request import ClipRequest

    assert ClipRequest().length is None
    for r in (ClipRequest(max_s=15), ClipRequest(min_s=100), ClipRequest(min_s=30), ClipRequest(max_s=60)):
        lo, hi = r.length
        assert 5 <= lo < hi <= 180


# ---------------------------------------------------------------- setup check

def test_doctor_prints_the_exact_fix(monkeypatch):
    from typer.testing import CliRunner

    from autoshorts.cli import app as cli

    monkeypatch.setattr(llm, "status", lambda: {"ok": False, "detail": "no server", "fix": "Start it.", "command": "ollama pull x"})
    out = CliRunner().invoke(cli, ["doctor"]).output
    assert "ffmpeg" in out and "Start it." in out and "ollama pull x" in out
    assert "telegram" not in out                                          # optional extras aren't setup problems


# ---------------------------------------------------------------- upgrades

def test_old_database_gets_missing_columns(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE video (id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, external_id VARCHAR NOT NULL)")
    con.execute("CREATE TABLE moment (id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL)")
    con.execute("INSERT INTO video VALUES (1, 1, 'abc')")
    con.execute("INSERT INTO moment VALUES (1, 1)")
    con.commit()
    con.close()
    eng = create_engine(f"sqlite:///{db}", connect_args={"timeout": 30})
    errors = []

    def upgrade():
        try:
            add_missing_columns(eng)
        except Exception as exc:
            errors.append(exc)

    both = [threading.Thread(target=upgrade) for _ in range(2)]          # the API and the worker start together
    [t.start() for t in both]
    [t.join() for t in both]
    assert not errors
    con = sqlite3.connect(db)
    assert con.execute("SELECT external_id, title, status, source_deleted FROM video").fetchone() == ("abc", "", "discovered", 0)
    assert con.execute("SELECT hooks, meta FROM moment").fetchone() == ("[]", "{}")
    assert add_missing_columns(eng) == []                                # nothing left to do


# ---------------------------------------------------------------- Hindi

def test_hindi_narration_keeps_its_vowel_signs():
    from autoshorts.faceless import speakable

    line = "क्या आप जानते हैं कि हिंदी में पैसे की कीमत क्या है?"
    assert speakable(line) == line


# ---------------------------------------------------------------- subtitles and export

@pytest.fixture
def cut_clip(tmp_path):
    """Ten one-second words from 100 s in the source, with words 3-5 deleted in the editor."""
    import json

    from autoshorts.models import Clip, Moment

    words = [{"w": f"word{i}", "s": 100.0 + i, "e": 100.9 + i, "p": 1.0} for i in range(10)]
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"words": words}))
    v = make_video(transcript_path=str(path))
    m = save(Moment(video_id=v.id, start_s=100, end_s=110))
    base = tmp_path / "base.mp4"
    base.write_bytes(b"draft")
    return save(Clip(moment_id=m.id, video_id=v.id, source_id=v.source_id, status="ready", caption_edits={"7": "Seven."},
                     render_stats={"words": [[i, w["w"], w["s"] - 100, w["e"] - 100, 1.0] for i, w in enumerate(words)],
                                   "edl": [[100.0, 110.0, "main", 1.0]], "overlay": {}},
                     meta={"base_path": str(base), "cut": [[100.0, 102.95], [105.95, 110.0]]}))


def test_subtitles_follow_the_cut_and_the_corrections(api, cut_clip):
    r = api.get(f"/api/clips/{cut_clip.id}/subtitles.srt")
    assert r.status_code == 200 and r.text.startswith("1\n00:00:00,000 --> ")
    assert "word2" in r.text and "Seven." in r.text and "word7" not in r.text
    assert not any(f"word{i}" in r.text for i in (3, 4, 5))
    from autoshorts.render import subtitles as S
    with session() as s:
        words = {t: (a, b) for t, a, b in S.final_words(cut_clip, s.get(Video, cut_clip.video_id))}
    assert words["word2"] == pytest.approx((2.0, 2.9)) and words["word6"] == pytest.approx((3.0, 3.9))
    assert api.get(f"/api/clips/{cut_clip.id}/subtitles.vtt").text.startswith("WEBVTT\n\n00:00:00.000 --> ")


def test_cues_are_readable_and_never_overlap():
    from autoshorts.render import subtitles as S

    words = [(f"longish{i}" + ("." if i % 17 == 16 else ""), i * 0.3, i * 0.3 + 0.28) for i in range(80)]
    items = S.cues(words)
    assert sum(len(t.split()) for _, _, t in items) == 80
    assert all(b > a and b - a <= S.MAX_S + 0.5 and t.count("\n") <= 1 for a, b, t in items)
    assert all(x[1] <= y[0] for x, y in zip(items, items[1:]))


def test_export_reports_progress_failure_and_the_finished_file(api, cut_clip, tmp_path):
    url = f"/api/clips/{cut_clip.id}/export"
    assert api.post(url).json() == {"ready": False, "active": True, "progress": 0, "error": ""}
    assert api.get(url).json()["active"]
    with session() as s:
        from sqlmodel import select
        j = s.exec(select(Job).where(Job.dedupe_key == f"burn:{cut_clip.id}")).one()
        j.status, j.error = "failed", "ffmpeg: disk full\ntrace"
        s.add(j)
        s.commit()
    out = api.get(url).json()
    assert out["error"] == "ffmpeg: disk full" and not out["active"]


def test_an_edit_during_the_burn_still_needs_a_render(cut_clip, tmp_path, monkeypatch):
    from autoshorts import pipeline
    from autoshorts.jobs.queue import JobContext
    from autoshorts.models import Clip
    from autoshorts.render import compositor

    def slow_render(video, src, moment, spec, out, **kw):
        out.write_bytes(b"mp4")
        with session() as s:                                            # the user keeps editing
            c = s.get(Clip, cut_clip.id)
            c.meta = {**c.meta, "cut": [[100.0, 104.0]]}
            s.add(c)
            s.commit()

    monkeypatch.setattr(compositor, "render", slow_render)
    monkeypatch.setattr(pipeline, "_clip_path", lambda clip: tmp_path / "final.mp4")
    pipeline.burn_clip(JobContext(save(Job(kind="burn_clip"))), {"clip_id": cut_clip.id})
    with session() as s:
        assert pipeline.needs_burn(s.get(Clip, cut_clip.id))
