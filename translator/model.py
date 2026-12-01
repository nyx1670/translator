"""The only module that talks to the translation provider. Swap providers here.

Provider: Google Translate's unofficial web endpoint (no key, no register control; it
can change or rate-limit at any time). Rules: never log the input text, and never let
it into an exception. Text is sent in the POST body, not the URL.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

URL = "https://translate.googleapis.com/translate_a/single"
TIMEOUT_S = 15
MAX_CHUNK = 4000  # characters per request

_JA = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
_LATIN = re.compile(r"[A-Za-z]")


class TranslationError(Exception):
    """Raised with a short `kind` and a message that never contains user text."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def source_language(text: str, target: str) -> str:
    """Mixed JA+EN text confuses auto-detect, so pin the source to the language that
    must change: Japanese when going to English, English when going to Japanese."""
    if target == "en":
        return "ja" if _JA.search(text) else "auto"
    if target == "ja":
        return "en" if _LATIN.search(text) else "auto"
    raise ValueError(f"target must be 'en' or 'ja', got {target!r}")


def split_chunks(text: str, limit: int = MAX_CHUNK) -> list[str]:
    """Split at line breaks into pieces of at most `limit` characters."""
    chunks, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:  # a single very long line: cut it
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + 1 + len(line) > limit:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    chunks.append(cur)
    return chunks


def _http_post(url: str, form: dict) -> str:
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(form).encode("utf-8"),
        headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return r.read().decode("utf-8")


def _parse(body: str) -> str:
    data = json.loads(body)
    return "".join(seg[0] for seg in data[0] if seg and seg[0])


def translate(text: str, target: str, ja_register: str = "business", client=None) -> str:
    """`ja_register` is accepted for interface compatibility; Google Translate ignores it.
    `client(url, form) -> str` can be injected for tests."""
    if not text or not text.strip():
        raise ValueError("empty text")
    sl = source_language(text, target)
    post = client or _http_post

    failure = None  # (kind, message); raised outside `except` so no context is chained
    parts = []
    for chunk in split_chunks(text):
        if not chunk.strip():
            parts.append(chunk)
            continue
        try:
            body = post(URL, {"client": "gtx", "sl": sl, "tl": target, "dt": "t", "q": chunk})
            parts.append(_parse(body))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                failure = ("rate_limit", "Google Translate is limiting requests. Try again in a minute.")
            else:
                failure = ("api", f"Google Translate returned an error ({e.code}).")
        except (urllib.error.URLError, TimeoutError, OSError):
            failure = ("network", "Could not reach Google Translate.")
        except (ValueError, KeyError, IndexError, TypeError):
            failure = ("api", "Google Translate returned an unexpected response.")
        except Exception as e:
            failure = ("other", f"Translation failed ({type(e).__name__}).")
        if failure:
            break
    if failure:
        raise TranslationError(*failure)
    out = "\n".join(parts).strip()
    if not out:
        raise TranslationError("blocked", "Google Translate returned no translation.")
    return out
