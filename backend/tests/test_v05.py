"""v0.5: looks and brand, briefs, transcript clips, caption scripts, the sample."""

import io
import re
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from autoshorts import looks, settings
from autoshorts.api.app import app
from autoshorts.api.security import HEADER, token
from autoshorts.db import save, session
from autoshorts.models import Clip, Moment, Source, Video
from autoshorts.render import burn, fonts
from autoshorts.render.captions import NO_PUNCTUATION, STYLES
from autoshorts.render.overlays import NARROW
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
    src.look = "label"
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
