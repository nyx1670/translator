import json
import urllib.error

import pytest

from translator import model

SECRET = "SECRET-INPUT-123"


def body(*segments):
    return json.dumps([[[s, "src", None, None, 1] for s in segments], None, "en"])


def fake_post(response=None, exc=None):
    calls = []

    def post(url, form):
        calls.append((url, form))
        if exc:
            raise exc
        return response

    post.calls = calls
    return post


def test_translate_joins_segments_and_sends_text_in_body():
    post = fake_post(body("こんにちは。", "お元気ですか。"))
    assert model.translate("Hello. How are you?", "ja", client=post) == "こんにちは。お元気ですか。"
    url, form = post.calls[0]
    assert SECRET not in url and "?" not in url
    assert form["tl"] == "ja" and form["q"] == "Hello. How are you?"


@pytest.mark.parametrize(
    "text, target, sl",
    [
        ("Hello 来週の会議", "en", "ja"),  # mixed -> English: pin source to Japanese
        ("Hello 来週の会議", "ja", "en"),  # mixed -> Japanese: pin source to English
        ("Hello", "en", "auto"),
        ("会議", "ja", "auto"),
    ],
)
def test_source_language_pinned_for_mixed_text(text, target, sl):
    assert model.source_language(text, target) == sl


def test_bad_target():
    with pytest.raises(ValueError):
        model.source_language("x", "fr")


@pytest.mark.parametrize("text", ["", "   \n"])
def test_empty_rejected(text):
    with pytest.raises(ValueError):
        model.translate(text, "en", client=fake_post(body("x")))


def test_long_text_is_chunked_and_rejoined():
    text = "\n".join(["line"] * 3000)  # ~15k chars
    chunks = model.split_chunks(text)
    assert len(chunks) > 1 and all(len(c) <= model.MAX_CHUNK for c in chunks)
    assert "\n".join(chunks) == text
    post = fake_post(body("x"))
    model.translate(text, "ja", client=post)
    assert len(post.calls) == len(chunks)


def test_single_huge_line_is_cut():
    assert all(len(c) <= 10 for c in model.split_chunks("a" * 25, limit=10))


def test_empty_response_is_blocked():
    with pytest.raises(model.TranslationError) as ei:
        model.translate("x", "en", client=fake_post(body()))
    assert ei.value.kind == "blocked"


@pytest.mark.parametrize(
    "exc, kind",
    [
        (urllib.error.HTTPError("u", 429, SECRET, {}, None), "rate_limit"),
        (urllib.error.HTTPError("u", 500, SECRET, {}, None), "api"),
        (urllib.error.URLError(SECRET), "network"),
        (TimeoutError(SECRET), "network"),
        (RuntimeError(SECRET), "other"),
    ],
)
def test_errors_carry_no_text_or_context(exc, kind):
    with pytest.raises(model.TranslationError) as ei:
        model.translate(SECRET, "en", client=fake_post(exc=exc))
    e = ei.value
    assert e.kind == kind
    assert SECRET not in str(e)
    assert e.__cause__ is None and e.__context__ is None


def test_garbage_response_is_api_error():
    with pytest.raises(model.TranslationError) as ei:
        model.translate("x", "en", client=fake_post("<html>blocked</html>"))
    assert ei.value.kind == "api"


@pytest.mark.live
def test_live_translation():
    out = model.translate("Please send the report by Friday.", "ja")
    assert any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in out)
    mixed = model.translate("Please send me the report by Friday. 来週の会議の資料も確認お願いします。", "en")
    assert not any("぀" <= ch <= "ヿ" or "一" <= ch <= "鿿" for ch in mixed)
