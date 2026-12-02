import pytest

pytest.importorskip("pythainlp")

from conftest import make_words  # noqa: F401

from autoshorts import thai
from autoshorts.render import text as T
from autoshorts.understand.transcribe import build_sentences


def test_language_detection():
    assert thai.is_thai_language("th") and thai.is_thai_language("Thai") and thai.is_thai_language("th-TH")
    assert not thai.is_thai_language("en") and not thai.is_thai_language("hi")
    assert thai.has_thai("hello สวัสดี") and not thai.has_thai("hello")


def test_visible_len_skips_combining_marks():
    assert thai.visible_len("ที่") == 1


def test_join_has_no_spaces_between_thai_words():
    assert thai.join_words(["สวัสดี", "ครับ", "ทุกคน"]) == "สวัสดีครับทุกคน"
    assert thai.join_words(["iPhone", "ราคา", "25000", "บาท"]) == "iPhone ราคา 25000 บาท"


def test_tokenize_and_numbers():
    assert thai.tokenize("ไอโฟนราคา 25000 บาท") == ["ไอโฟน", "ราคา", "25000", "บาท"]


def test_questions():
    assert thai.is_question("คุณชอบอันนี้ไหม")
    assert not thai.is_question("ผมชอบอันนี้มาก")


def test_segment_pieces_keeps_text_and_orders_times():
    pieces = [("สวัสดีครับ", 0.0, 1.0, 0.9), ("ทุกคนวันนี้", 1.1, 2.2, 0.9)]
    words = thai.segment_pieces(pieces)
    assert "".join(w["w"] for w in words) == "สวัสดีครับทุกคนวันนี้"
    assert len(words) > 2
    assert all(a["s"] <= b["s"] for a, b in zip(words, words[1:]))
    assert words[0]["s"] >= 0.0 and words[-1]["e"] <= 2.2 + 1e-6


def test_build_sentences_thai_has_no_spaces():
    ws = [{"w": w, "s": i * 0.3, "e": i * 0.3 + 0.25, "p": 0.9} for i, w in enumerate(["วันนี้", "อากาศ", "ดี", "มาก"])]
    sents = build_sentences(ws, language="th")
    assert sents[0]["text"] == "วันนี้อากาศดีมาก"


def test_wrap_between_callback_controls_spaces():
    style = T.TextStyle(font="Arial-Black", size=60)
    words = ["สวัสดี", "ครับ", "ทุกคน", "วันนี้"]
    tight = T.wrap(words, style, 10_000, thai.needs_space)
    assert tight == [[0, 1, 2, 3]]
    # a width that fits the words only if no space is drawn between them
    w = sum(T.measure(x, style) for x in words)
    assert T.wrap(words, style, w + 1, thai.needs_space) == [[0, 1, 2, 3]]
    assert len(T.wrap(words, style, w + 1)) >= 1


def test_tts_normalisation():
    out = thai.normalize_for_tts("ลด 50%")
    assert "%" not in out and "50" not in out
