"""Hiragana readings for kanji, done locally (pykakasi). Text never leaves the machine here."""
import re

_KANJI = re.compile(r"[㐀-䶿一-鿿々]")
_KANA = re.compile(r"[぀-ヿ]")

_kks = None


def _converter():
    global _kks
    if _kks is None:
        import pykakasi

        _kks = pykakasi.kakasi()
    return _kks


def has_kanji(text: str) -> bool:
    return bool(_KANJI.search(text))


def _token_segments(orig: str, hira: str) -> list[tuple[str, str | None]]:
    """One pykakasi token -> [(text, reading or None)]. Okurigana is split off the
    kanji part: 送っ -> [(送, おく), (っ, None)]."""
    if not _KANJI.search(orig) or not hira:
        return [(orig, None)]
    tail = ""
    while len(orig) > 1 and _KANA.fullmatch(orig[-1]) and hira.endswith(orig[-1]) and len(hira) > 1:
        tail = orig[-1] + tail
        orig, hira = orig[:-1], hira[:-1]
    return [(orig, hira)] + ([(tail, None)] if tail else [])


def segments(text: str) -> list[list[tuple[str, str | None]]]:
    """Per line, a list of (text, hiragana reading or None) for ruby-style display."""
    kks = _converter() if has_kanji(text) else None
    lines = []
    for line in text.split("\n"):  # pykakasi mishandles newlines, so go line by line
        if kks is None or not has_kanji(line):
            lines.append([(line, None)] if line else [])
            continue
        segs = []
        for t in kks.convert(line):
            segs.extend(_token_segments(t["orig"], t["hira"]))
        lines.append(segs)
    return lines


def annotate(text: str) -> str:
    """Plain-text form with the reading in brackets: 会議 -> 会議(かいぎ)."""
    if not has_kanji(text):
        return text
    return "\n".join(
        "".join(b if r is None else f"{b}({r})" for b, r in line) for line in segments(text)
    )
