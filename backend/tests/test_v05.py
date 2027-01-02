"""v0.5: looks and brand, briefs, transcript clips, caption scripts, the sample."""

import io
import json
import re
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import select

from autoshorts import captionscript, llm, looks, settings
from autoshorts.api.app import app
from autoshorts.api.security import HEADER, token
from autoshorts.db import save, session
from autoshorts.mining import miner
from autoshorts.mining.brief import brief_for
from autoshorts.mining.prompts import BriefScore, LineLabels, score_prompt, scout_prompt
from autoshorts.mining.request import ClipRequest
from autoshorts.models import Clip, Moment, Show, Source, Video
from autoshorts.render import burn, fonts
from autoshorts.render.captions import NO_PUNCTUATION, STYLES
from autoshorts.render.overlays import NARROW
from autoshorts.understand import script
from autoshorts.understand.translit import romanise
from autoshorts.variants import plan_variants

PREVIEW = (Path(__file__).parents[2] / "frontend/src/components/OverlayPreview.tsx").read_text(encoding="utf-8")
BRAND_KEYS = ("brand_logo", "brand_logo_pos", "brand_logo_scale", "brand_color", "brand_everywhere", "caption_font", "default_look")


@pytest.fixture
def api():
    yield TestClient(app, base_url="http://localhost:3000", headers={HEADER: token()})
    for k in BRAND_KEYS:
        settings.set(k, settings.DEFAULTS[k])


def png(size=(400, 200), box=(100, 50, 300, 150)) -> bytes:
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    im.paste((255, 0, 0, 255), box)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def make_clip(**meta) -> Clip:
    src = save(Source(name="show", kind="direct_url", url="u", rights_type="own", proof_notes="ok"))
    v = save(Video(source_id=src.id, external_id=f"v5-{src.id}", url="u", title="Talk"))
    m = save(Moment(video_id=v.id, start_s=0, end_s=20, title="t", hooks=[{"text": "a", "style": "question"}, {"text": "b", "style": "story"}]))
    return save(Clip(moment_id=m.id, video_id=v.id, source_id=src.id, status="review", caption_style="clean",
                     meta={"base_path": "/x.mp4", **meta}))


# ---------------------------------------------------------------- looks

def test_preview_and_final_render_share_the_same_caption_styles():
    """The browser has its own copy of the style table. If they drift, the preview lies about the final video."""
    table = PREVIEW[PREVIEW.index("export const STYLES"):PREVIEW.index("const NO_PUNCTUATION")]
    rows = dict(re.findall(r"^  (\w+): \{ (.+) \},$", table, re.M))
    assert set(rows) == set(STYLES)
    for name, st in STYLES.items():
        got = {k: v.strip('"') for k, v in re.findall(r'(\w+): ("[^"]*"|[\w.]+)', rows[name])}
        want = {"size": st.size, "maxWords": st.max_words, "maxChars": st.max_chars, "lines": st.lines, "stroke": st.stroke,
                "shadow": st.shadow, "pop": st.pop}
        assert {k: float(got[k]) for k in want} == want, name
        assert got["hl"] == st.highlight and (got["upper"] == "true") == st.upper, name
        assert ("reveal" in got, "capsEmph" in got, "bg" in got, "glow" in got) == (st.reveal, st.caps_emphasis, bool(st.bg), st.glow), name
    assert re.findall(r'"(\w+)"', re.search(r"NO_PUNCTUATION = \[(.+)\]", PREVIEW)[1]) == list(NO_PUNCTUATION)
    assert {k: float(v) for k, v in re.findall(r'"([\w-]+)": ([\d.]+)', re.search(r"NARROW.+?= \{(.+)\}", PREVIEW)[1])} == NARROW


def test_every_built_in_look_is_complete_and_can_be_applied_live():
    assert len({x["id"] for x in looks.BUILTIN}) == len(looks.BUILTIN)
    for x in looks.BUILTIN:
        v = looks.values_for(x)
        assert set(v) == set(looks.KEYS) and set(v) <= burn.LIVE_KEYS
        assert v["caption_style"] in STYLES
        for f in (v["caption_font"], v["hook_font"]):
            assert not f or f in fonts.LIBRARY
    assert {"caption_style"} == set(looks.KEYS) - set(looks.values_for(None))       # auto leaves only the style open


def test_a_chosen_look_is_used_for_every_version(api):
    c = make_clip()
    with session() as s:
        m, v, src = s.get(Moment, c.moment_id), s.get(Video, c.video_id), s.get(Source, c.source_id)
    assert looks.for_video(v, src) == ("auto", None)
    settings.set("default_look", "neon")
    assert looks.for_video(v, src)[0] == "neon"
    src.show_id = save(Show(name="Pod", look="label")).id
    assert looks.for_video(v, src)[0] == "label"                # the show's look beats the default…
    v.look = "auto"
    assert looks.for_video(v, src)[0] == "auto"                 # …and the video's own choice beats both
    v.look = "my-999"
    assert looks.for_video(v, src)[0] == "label"                # a deleted look falls back instead of failing
    specs = plan_variants(m, n=2, look=looks.find("neon"))
    assert [(x.caption_style, x.preset) for x in specs] == [("neon", "hype")] * 2 and specs[0].hook_text != specs[1].hook_text
    assert specs[0].look["brand"] == "#B14CFF"


def test_saving_a_look_keeps_only_what_a_look_can_hold(api):
    r = api.post("/api/looks", json={"name": " Mine ", "values": {"caption_style": "bold", "brand": "#112233", "hook": "x", "logo": ""}}).json()
    assert r["name"] == "Mine" and "hook" not in r["values"]
    settings.set("brand_everywhere", True)
    api.post("/api/brand/logo", files={"file": ("l.png", png())})
    shown = next(x for x in api.get("/api/looks").json()["looks"] if x["id"] == r["id"])["values"]
    assert shown["brand"] == "#112233" and shown["logo"] == ""  # what you saved wins over the brand kit
    settings.set("default_look", r["id"])
    assert api.delete(f"/api/looks/{r['id']}").status_code == 200 and settings.get("default_look") == "auto"
    assert api.delete("/api/looks/neon").status_code == 404


def test_brand_everywhere_recolours_the_built_in_looks(api):
    settings.set("brand_color", "#FF2D78")
    assert looks.values_for(looks.find("neon"))["brand"] == "#B14CFF"
    settings.set("brand_everywhere", True)
    settings.set("caption_font", "Poppins-ExtraBold")
    v = looks.values_for(looks.find("neon"))
    assert v["brand"] == v["caption_accent2"] == "#FF2D78" and v["caption_font"] == v["hook_font"] == "Poppins-ExtraBold"


def test_logo_is_trimmed_drawn_and_confined_to_its_folder(api):
    r = api.post("/api/brand/logo", files={"file": ("l.png", png())})
    name = r.json()["logo"]
    with Image.open(looks.logo_path(name)) as im:
        assert im.size == (200, 100)                            # the transparent margin is gone
    assert api.get(f"/media/brand/{name}").status_code == 200
    assert api.post("/api/brand/logo", files={"file": ("l.png", b"nope")}).status_code == 400
    for bad in ("../autoshorts.db", "/etc/passwd", "..", ""):
        assert looks.logo_path(bad) is None
    spec = {**looks.values_for(looks.find("quiet")), "duration": 10, "hook": "Hello", "hook_seconds": 3}
    _, over, _ = burn.build(spec, [])

    def logo_at(t):
        f = np.zeros((1920, 1080, 3), np.uint8)
        over.draw(f, t, 0.68, layer="text")
        return bool((f[..., 2] > 200)[170:290, 48:300].any() and not (f[..., 1] > 200)[170:290, 48:300].any())
    assert not logo_at(1.0) and logo_at(5.0)                    # waits for the hook, so they never overlap


def test_look_for_a_whole_video_skips_posted_clips(api):
    from autoshorts.models import Account, Post

    a = make_clip()
    b = save(Clip(moment_id=a.moment_id, video_id=a.video_id, source_id=a.source_id, status="published", meta={"base_path": "/y.mp4"}))
    acc = save(Account(platform="youtube", name="p"))
    from autoshorts.models import utcnow
    save(Post(clip_id=b.id, account_id=acc.id, platform="youtube", status="published", scheduled_at=utcnow()))
    r = api.post(f"/api/videos/{a.video_id}/look", json={"look": "neon", "values": {**looks.values_for(looks.find("neon")), "hook": "no"}})
    assert r.json() == {"clips": 1}
    with session() as s:
        got, posted = s.get(Clip, a.id), s.get(Clip, b.id)
    assert got.meta["overlay"]["caption_style"] == got.caption_style == "neon" and "hook" not in got.meta["overlay"]
    assert "overlay" not in posted.meta


def test_font_upload_checks_the_file(api):
    assert api.post("/api/fonts", files={"file": ("x.ttf", b"not a font")}).status_code == 400
    assert api.get("/media/fonts/..%2Fautoshorts.db").status_code == 404 and api.get("/media/fonts/Nope-Bold").status_code == 404
    assert fonts.known("Anton-Regular") and not fonts.known("../x")


# ---------------------------------------------------------------- briefs and hand-picked clips

SENTENCES = ["We lost ten lakh rupees in one night.", "Nobody tells you how that feels.", "I called my father at three in the morning.",
             "This episode is sponsored by a mattress.", "Use the code podcast for a discount.", "मैंने सोचा पैसा सब कुछ है।"]


def transcribed(tmp_path, **src_kw) -> Video:
    """A video with a six-sentence transcript, five seconds each."""
    words, sents = [], []
    for i, text in enumerate(SENTENCES):
        w0, ws = len(words), text.split()
        words += [{"w": w, "s": i * 5 + k * 0.4, "e": i * 5 + k * 0.4 + 0.3} for k, w in enumerate(ws)]
        sents.append({"i": i, "s": i * 5.0, "e": i * 5 + 4.8, "text": text, "w0": w0, "w1": len(words), "energy": 0.5, "laughs": 0, "peak": 0.5})
    (tmp_path / "t.json").write_text(json.dumps({"words": words}))
    (tmp_path / "tl.json").write_text(json.dumps({"duration": 30, "sentences": sents, "energy": [0.5] * 60, "hop": 0.5, "laughs": []}))
    (tmp_path / "v.mp4").write_bytes(b"0123456789")
    src = save(Source(name="s", kind="direct_url", url="u", rights_type="own", proof_notes="ok", **src_kw))
    return save(Video(source_id=src.id, external_id=f"tr-{src.id}", url="u", title="Talk", status="ready", language="en", file_path=str(tmp_path / "v.mp4"),
                      transcript_path=str(tmp_path / "t.json"), timeline_path=str(tmp_path / "tl.json")))


def test_a_brief_reaches_the_prompts_and_fills_only_what_you_left_out():
    show = save(Show(name="Pod", niche="business", want="money mistakes", avoid="sponsor reads", min_s=30, max_s=60, count=4))
    b = brief_for(Source(name="s", kind="direct_url", url="u", rights_type="own", show_id=show.id))
    for text in (b.text(), score_prompt([(0, 0.0, "hi")], "T", b.text()), scout_prompt([(0, 0.0, "hi")], "T", b.text())):
        assert "money mistakes" in text and "sponsor reads" in text and "business" in text
    r = b.fill(ClipRequest(count=2))
    assert (r.min_s, r.max_s, r.count) == (30, 60, 2)
    r = b.fill(ClipRequest(min_s=15, max_s=30))
    assert (r.min_s, r.max_s, r.count) == (15, 30, 4)
    assert not brief_for(Source(name="s", kind="direct_url", url="u", rights_type="own", show_id=99999)).want       # a deleted show


def test_moments_the_brief_rules_out_are_never_clipped(tmp_path, monkeypatch):
    v = transcribed(tmp_path, show_id=save(Show(name="P", want="money", avoid="sponsor reads", min_s=8, max_s=20)).id)
    with session() as s:
        src = s.get(Source, v.source_id)

    def answer(schema, system, prompts, **kw):
        if schema is miner.ScoutResult:
            return [None] * len(prompts)
        if schema is BriefScore:
            return [BriefScore(hook=8, standalone=8, emotion=8, surprise=8, value=8, payoff=8, quotable=8, best_start=0, best_end=5, hook_style="story",
                               reason="r", fit=8) for p in prompts]
        if schema is LineLabels:
            return [LineLabels(labels=[{"line": int(n), "topic": "t", "item": "Sponsor read" if "mattress" in t or "discount" in t else "none" if "father" in t else "dull"}
                                       for n, t in re.findall(r"^\[(\d+)\] (.+)$", p, re.M)]) for p in prompts]
        return [None] * len(prompts)
    monkeypatch.setattr(miner.llm, "available", lambda: True)
    monkeypatch.setattr(miner.llm, "structured_many", answer)
    got = miner.mine(v, src, lambda *_: None)
    assert got and all("father" in m.text or "lakh" in m.text for m in got)      # an item that isn't on the list doesn't count

    def broken(schema, *a, **kw):
        if schema is LineLabels:
            raise RuntimeError("no model")
        return answer(schema, *a, **kw)
    monkeypatch.setattr(miner.llm, "structured_many", broken)
    assert miner._ruled_out(json.loads(Path(v.timeline_path).read_text())["sentences"], [(3, 4)], "sponsor reads") == [False]


def test_show_settings_apply_to_a_new_video(api, tmp_path):
    from autoshorts.models import Job
    show = api.post("/api/shows", json={"name": "Pod", "niche": "business", "credit_text": "Pod", "caption_script": "latin", "look": "neon"}).json()
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x")
    r = api.post("/api/quick", json={"url": str(f), "attest": True, "show_id": show["id"], "credit_text": "Guest"}).json()
    src = r["source"]
    assert (src["show_id"], src["niche"], src["credit_text"], src["caption_script"]) == (show["id"], "business", "Guest", "latin")
    assert api.put(f"/api/shows/{show['id']}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert api.delete(f"/api/shows/{show['id']}").status_code == 200
    with session() as s:
        assert s.get(Source, src["id"]).show_id is None         # the video stays, only the link goes
        for j in s.exec(select(Job)).all():
            s.delete(j)
        s.commit()


def test_clip_a_passage_from_the_transcript(api, tmp_path, monkeypatch):
    v = transcribed(tmp_path)
    t = api.get(f"/api/videos/{v.id}/transcript").json()
    assert "paisa" in t["sentences"][5]["latin"] and "latin" not in t["sentences"][0]
    assert api.get(t["media_url"], headers={"Range": "bytes=2-4"}).content == b"234"
    body = {"video_id": v.id, "start": 0.0, "end": 14.8, "hook": "My own hook"}
    m = api.post("/api/moments/custom", json=body).json()
    assert "father" in m["text"] and "mattress" not in m["text"]
    assert api.post("/api/moments/custom", json={**body, "end": 4.8}).status_code == 400
    monkeypatch.setattr(miner.llm, "available", lambda: False)
    with session() as s:
        moment, src = s.get(Moment, m["id"]), s.get(Source, v.source_id)
    moment = miner.package(moment, v, src)
    assert moment.hooks[0]["text"] == "My own hook" and moment.meta["youtube_title"] and moment.meta["no_llm"]
    specs = plan_variants(moment)
    assert len(specs) == 1 and specs[0].hook_text == "My own hook"
    Path(v.file_path).unlink()
    assert api.get(f"/api/videos/{v.id}/transcript").json()["media_url"] == ""
    assert "no longer" in api.post("/api/moments/custom", json=body).json()["detail"]


def test_romanising_reads_the_way_people_type():
    for hindi, roman in {"मैंने सोचा था कि पैसा सब कुछ है।": "maine socha tha ki paisa sab kuchh hai.", "ज्ञान": "gyan", "समझना ज़रूरी है": "samajhna zaruri hai",
                         "2024 में startup शुरू किया": "2024 mein startup shuru kiya", "only English": "only English"}.items():
        assert romanise(hindi) == roman


# ---------------------------------------------------------------- captions in Devanagari, Hinglish and English

HINDI = [[0, "मैंने", 0.0, 0.3, 1], [1, "दस", 0.3, 0.6, 1], [2, "लाख", 0.6, 0.9, 1], [3, "रुपये", 0.9, 1.2, 1], [4, "खो", 1.2, 1.5, 1], [5, "दिए।", 1.5, 1.8, 1],
         [6, "फिर", 2.8, 3.1, 1], [7, "सब", 3.1, 3.4, 1], [8, "बदल", 3.4, 3.7, 1], [9, "गया।", 3.7, 4.0, 1]]


@pytest.fixture
def hindi(tmp_path, monkeypatch):
    """A Hindi clip, and a language model that translates it."""
    english = {**dict.fromkeys(("मैंने दस लाख रुपये खो दिए।", "मैंने 10 लाख रुपये खो दिए।"), "I lost 10 lakh rupees."), "फिर सब बदल गया।": "Then everything changed completely.", "एक रात में सब खत्म": "All gone in one night"}
    asked = []

    def answer(schema, system, prompt, **kw):
        lines = [x.split(". ", 1)[1] for x in prompt.splitlines() if re.match(r"\d+\. ", x)]
        asked.append(schema.__name__)
        if schema is captionscript.Translated:
            return schema(lines=[english[x] for x in lines])
        return schema(words=[{"लाख": "lakh"}.get(x, "") or romanise(x) for x in lines])
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "structured", answer)
    (tmp_path / "t.json").write_text(json.dumps({"words": [{"w": w[1], "s": w[2], "e": w[3]} for w in HINDI]}))
    c = make_clip()
    with session() as s:
        v = s.get(Video, c.video_id)
        v.transcript_path, v.language = str(tmp_path / "t.json"), "hi"
        s.add(v)
        s.commit()
    c.hook_text = "एक रात में सब खत्म"
    c.render_stats = {"words": HINDI, "overlay": {**looks.values_for(None), "caption_style": "clean", "duration": 5, "hook": c.hook_text, "emphasis": [2]}}
    return save(c), asked


def reload(c: Clip) -> Clip:
    with session() as s:
        return s.get(Clip, c.id)


def test_switching_captions_keeps_your_edits_with_each_script(api, hindi):
    c, asked = hindi
    assert captionscript.current(c) == "native"
    c.meta = {**c.meta, "overlay": {"caption_edits": {"1": "10"}, "brand": "#112233"}}
    save(c)
    assert api.post(f"/api/clips/{c.id}/script", json={"to": "english"}).json() == {"ready": False}
    captionscript.switch(c.id, "english")                       # what the queued job does
    ov = reload(c).meta["overlay"]
    assert ov["hook"] == "All gone in one night" and "caption_edits" not in ov and ov["brand"] == "#112233"
    shown = ov["caption_script"]["words"]
    assert " ".join(shown[str(i)] for i in range(10) if shown[str(i)]) == "I lost 10 lakh rupees. Then everything changed completely."
    assert ov["caption_script"]["stress"] == [2]                # the number, as the Hindi line stressed one word
    r = api.post(f"/api/clips/{c.id}/script", json={"to": "native"}).json()
    assert r["ready"] and r["clip"]["overlay"] == {"caption_edits": {"1": "10"}, "brand": "#112233"} and r["clip"]["script"] == "native"
    assert "scripts" not in r["clip"]["meta"] and r["clip"]["hook_text"] == "एक रात में सब खत्म"
    n = len(asked)
    assert api.post(f"/api/clips/{c.id}/script", json={"to": "english"}).json()["clip"]["overlay"]["hook"] == "All gone in one night"
    assert len(asked) == n                                      # made once, then instant
    captionscript.switch(c.id, "latin")
    words = reload(c).meta["overlay"]["caption_script"]["words"]
    assert words["0"] == "maine" and not any(captionscript.DEVANAGARI.search(w) for w in words.values())
    assert api.post(f"/api/clips/{make_clip().id}/script", json={"to": "english"}).status_code == 400


def test_the_chosen_script_is_in_the_video_and_the_subtitles(hindi):
    from autoshorts.pipeline import overlay_hash
    from autoshorts.render import subtitles
    c, _ = hindi
    before = overlay_hash(c)
    captionscript.switch(c.id, "english")
    c = reload(c)
    assert overlay_hash(c) != before                            # so the final video is made again
    caps, _over, _ = burn.build(c.render_stats["overlay"], HINDI, c.meta["overlay"])
    said = [" ".join(caps._word_text(i) for i in ch.words) for ch in caps.chunks]
    assert " ".join(said).lower().replace(".", "") == "i lost 10 lakh rupees then everything changed completely"
    assert all(ch.words and all(caps._word_text(i) for i in ch.words) for ch in caps.chunks)
    text = subtitles.srt(subtitles.cues(subtitles.final_words(c, None)))
    assert "I lost 10 lakh rupees." in text and "मैंने" not in text


def test_a_romanised_transcript_can_go_back_to_devanagari(hindi):
    c, _ = hindi
    with session() as s:
        path = Path(s.get(Video, c.video_id).transcript_path)
    path.write_text(json.dumps({"words": [{"w": romanise(w[1]), "wn": w[1], "s": w[2], "e": w[3]} for w in HINDI]}))
    c.render_stats = {**c.render_stats, "words": [[w[0], romanise(w[1]), *w[2:]] for w in HINDI]}
    save(c)
    assert captionscript.current(c) == "latin"
    captionscript.switch(c.id, "native")
    assert reload(c).meta["overlay"]["caption_script"]["words"]["0"] == "मैंने"


def test_hinglish_works_without_the_language_model(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    out = script.romanise_words([{"w": "मैंने"}, {"w": "startup"}, {"w": "शुरू"}])
    assert [w["w"] for w in out] == ["maine", "startup", "shuru"] and out[0]["wn"] == "मैंने" and "wn" not in out[1]


def test_a_translation_is_spread_over_the_words_in_order():
    assert captionscript.spread([4, 5, 6, 7], "one two") == {"4": "one", "5": "", "6": "two", "7": ""}
    assert captionscript.spread([4, 5], "a b c d e") == {"4": "a b c", "5": "d e"}
    assert " ".join(captionscript.spread(list(range(7)), "a b c d e").values()).split() == list("abcde")


# ---------------------------------------------------------------- found while testing on real videos

def test_hindi_written_with_commas_only_still_gives_clips():
    """Whisper often ends Hindi sentences with a comma. The restored sentence ends have to count."""
    from autoshorts.mining import candidates
    from autoshorts.understand.transcribe import build_sentences
    words = []
    for i in range(6):
        for k, w in enumerate(["मैंने", "सारा", "पैसा", "लगा", "दिया,"]):
            words.append({"w": w, "s": i * 5 + k, "e": i * 5 + k + 0.9, **({"eos": True} if k == 4 else {})})
    sents = build_sentences(words)
    assert len(sents) == 6 and all(x["end"] for x in sents)
    assert candidates.generate({"sentences": sents}, 14, 30)
    assert not candidates.finished({"text": "और फिर,"}) and candidates.finished({"text": "Done."})       # older transcripts have no `end`


def test_clip_sound_is_as_long_as_the_picture_and_starts_on_time(tmp_path):
    from autoshorts.media import ffmpeg, load_wav_mono
    from autoshorts.render.audio import master_voice
    src = tmp_path / "a.wav"
    ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*440*t)*gte(t,40)':s=48000:d=45", str(src))      # silent, then a tone from 40 s
    master_voice(str(src), 38, 50, tmp_path / "v.wav")
    audio, sr = load_wav_mono(tmp_path / "v.wav")
    assert abs(len(audio) / sr - 12) < 0.01                     # the sound stops at 45 s: the rest is silence, not missing
    assert abs(np.argmax(np.abs(audio) > 0.05) / sr - 2) < 0.05


def test_lines_to_translate_break_where_the_speaker_does():
    words = [[i, w, i * 0.4, i * 0.4 + 0.35, 1] for i, w in enumerate(["एक", "दो", "तीन", "चार", "पाँच,", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह,", "बारह"])]
    assert captionscript.sentences(words) == [[0, 1, 2, 3, 4], [5, 6, 7, 8, 9, 10], [11]]
    assert captionscript.sentences(words, {1}) == [[0, 1], [2, 3, 4, 5, 6, 7, 8, 9, 10], [11]]
    words[3][0] = 40                                            # a cut: what follows is a different part of the talk
    assert captionscript.sentences(words)[0] == [0, 1, 2]


def test_the_sample_starts_with_its_licence_on_record(api):
    from autoshorts.models import Job
    r = api.post("/api/sample").json()
    src = r["source"]
    assert r["started"] and src["credit_text"] == "NASA" and "Public domain" in src["proof_notes"] and src["rights"]["ok"]
    assert r["video"]["request"]["count"] == 3 and r["video"]["title"].startswith("How do we do research")
    with session() as s:
        for j in s.exec(select(Job)).all():
            s.delete(j)
        s.commit()


def test_stressed_words_survive_a_teaser(hindi):
    """A teaser repeats later words first, so a word's place in the clip isn't its place in the talk."""
    c, _ = hindi
    teaser = [[w[0], w[1], i * 0.4, i * 0.4 + 0.35, *w[4:]] for i, w in enumerate(HINDI[-2:])]
    later = [[w[0], w[1], w[2] + 1, w[3] + 1, *w[4:]] for w in HINDI]
    c.render_stats = {**c.render_stats, "words": teaser + later, "overlay": {**c.render_stats["overlay"], "emphasis": [4]}}
    made = captionscript.make(save(c), "english")
    assert made["stress"] == [2]


def test_downloads_say_what_they_are(monkeypatch, tmp_path):
    """Wikimedia answers 403 to a download with no name on it."""
    import httpx

    from autoshorts.ingest import download
    seen = {}

    def stream(method, url, **kw):
        seen.update(kw)
        raise httpx.ConnectError("stop here")
    monkeypatch.setattr(httpx, "stream", stream)
    fn = next(f for n, f in vars(download).items() if callable(f) and getattr(f, "__module__", "") == download.__name__ and "httpx" in f.__code__.co_names)
    with pytest.raises(httpx.ConnectError):
        fn("https://example.org/a.webm", tmp_path, "a", lambda *_: None)
    assert "AutoShorts" in seen["headers"]["User-Agent"]


def test_only_pictures_the_image_model_can_draw_are_asked_for():
    from autoshorts.render.plan import drawable
    assert drawable("a red planet floating in deep space") and drawable("a café at dusk – warm light")
    assert not drawable("एक घड़ी जिसके डिस्प्ले पर '26 महीने' लिखा हो")


def test_hindi_voices_use_the_speech_library_that_comes_with_the_app():
    pytest.importorskip("espeakng_loader")
    wrapper = pytest.importorskip("phonemizer.backend.espeak.wrapper")
    from autoshorts import voices
    voices.use_bundled_espeak()
    assert wrapper.EspeakWrapper._ESPEAK_LIBRARY


def test_other_scripts_are_made_from_your_corrections(hindi):
    c, asked = hindi
    first = captionscript.make(c, "latin")["words"]
    c.meta = {**c.meta, "overlay": {"caption_edits": {"0": "हमने", "1": ""}}}
    save(c)
    captionscript.switch(c.id, "latin")
    shown = reload(c).meta["overlay"]["caption_script"]["words"]
    assert shown["0"] == "hamne" != first["0"] and shown["1"] == ""
    assert not captionscript.missing(reload(c), "latin")
    captionscript.switch(c.id, "native")                        # fix one more word: the Roman captions are out of date
    c = reload(c)
    assert c.meta["overlay"]["caption_edits"] == {"0": "हमने", "1": ""} and not captionscript.missing(c, "latin")
    c.meta = {**c.meta, "overlay": {"caption_edits": {"1": ""}}}
    save(c)
    assert captionscript.missing(c, "latin")
