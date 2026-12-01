"""Text from a screen crop using Windows' built-in OCR (offline). Nothing is saved or logged."""
import asyncio
import re

_CJK = r"぀-ヿ㐀-䶿一-鿿　-〿＀-￯"
_CJK_RUN_SPACE = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")
_KANA = re.compile(r"[぀-ヿ]")
_IDEOGRAPH = re.compile(r"[㐀-䶿一-鿿]")
_ANY_JA = re.compile(r"[぀-ヿ㐀-䶿一-鿿]")
_ENDS_CJK = re.compile(rf"[{_CJK}]$")
_STARTS_CJK = re.compile(rf"^[{_CJK}]")


class OcrError(Exception):
    """Message names what is missing; it never contains recognised text."""


def clean_lines(lines: list[str]) -> str:
    """Windows OCR spaces out Japanese characters and keeps visual line breaks. Remove the
    spaces between CJK characters and join wrapped lines into one flowing text."""
    out = ""
    for raw in lines:
        line = _CJK_RUN_SPACE.sub("", raw.strip())
        if not line:
            continue
        if out and not (_ENDS_CJK.search(out) or _STARTS_CJK.search(line)):
            out += " "
        out += line
    return out


def looks_japanese(text: str) -> bool:
    """Kana, or at least 3 ideographs: a lone 一 or 口 that OCR invents from English
    noise (underscores, borders) must not flip the language."""
    return bool(_KANA.search(text)) or len(_IDEOGRAPH.findall(text)) >= 3


def pick_text(ja_text: str | None, en_text: str | None) -> str:
    """ja_text / en_text are the outputs of the Japanese and English engines
    (None = that engine is unavailable)."""
    if ja_text is not None and looks_japanese(ja_text):
        return ja_text
    if en_text is not None and en_text.strip():
        return en_text
    return (ja_text or en_text or "").strip()


def has_japanese(text: str) -> bool:
    return bool(_ANY_JA.search(text))


async def _recognize_async(data: bytes, w: int, h: int) -> tuple[str | None, str | None]:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    writer = DataWriter()
    writer.write_bytes(data)
    bmp = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, w, h, BitmapAlphaMode.IGNORE)

    async def run(tag: str) -> str | None:
        engine = OcrEngine.try_create_from_language(Language(tag))
        if engine is None:
            return None
        result = await engine.recognize_async(bmp)
        return clean_lines([line.text for line in result.lines])

    return await run("ja"), await run("en-US")


def recognize(data: bytes, w: int, h: int) -> str:
    """OCR a BGRA bitmap. Raises OcrError if no OCR language pack is available."""
    try:
        ja, en = asyncio.run(_recognize_async(data, w, h))
    except ImportError:
        raise OcrError("The Windows OCR packages are not installed (pip install -r requirements.txt).") from None
    except Exception as e:
        raise OcrError(f"Windows OCR failed ({type(e).__name__}).") from None
    if ja is None and en is None:
        raise OcrError("No Windows OCR language is installed (add the Japanese or English language pack).")
    return pick_text(ja, en)
