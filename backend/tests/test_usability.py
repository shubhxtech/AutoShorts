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
