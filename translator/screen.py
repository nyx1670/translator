"""Screen capture of a rectangle (GDI). Pixels stay in memory: never saved or logged."""
import ctypes
from ctypes import wintypes

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
SRCCOPY, CAPTUREBLT, HALFTONE = 0x00CC0020, 0x40000000, 4
BI_RGB, DIB_RGB_COLORS = 0, 0
MAX_DIMENSION = 10000  # OcrEngine.MaxImageDimension


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def _load():
    u = ctypes.WinDLL("user32", use_last_error=True)
    g = ctypes.WinDLL("gdi32", use_last_error=True)
    u.GetSystemMetrics.argtypes, u.GetSystemMetrics.restype = [ctypes.c_int], ctypes.c_int
    u.GetDC.argtypes, u.GetDC.restype = [wintypes.HWND], wintypes.HDC
    u.ReleaseDC.argtypes, u.ReleaseDC.restype = [wintypes.HWND, wintypes.HDC], ctypes.c_int
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    g.SelectObject.argtypes, g.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
    g.DeleteObject.argtypes, g.DeleteObject.restype = [wintypes.HGDIOBJ], wintypes.BOOL
    g.DeleteDC.argtypes, g.DeleteDC.restype = [wintypes.HDC], wintypes.BOOL
    g.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    g.BitBlt.restype = wintypes.BOOL
    g.StretchBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.DWORD]
    g.StretchBlt.restype = wintypes.BOOL
    g.SetStretchBltMode.argtypes, g.SetStretchBltMode.restype = [wintypes.HDC, ctypes.c_int], ctypes.c_int
    g.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    g.SetBrushOrgEx.restype = wintypes.BOOL
    g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                            ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT]
    g.GetDIBits.restype = ctypes.c_int
    return u, g


user32, gdi32 = _load()


class ScreenError(Exception):
    """Capture failed. The message contains no screen content."""


def virtual_screen() -> tuple[int, int, int, int]:
    """(left, top, width, height) of all monitors together; left/top can be negative."""
    return (user32.GetSystemMetrics(SM_XVIRTUALSCREEN), user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
            user32.GetSystemMetrics(SM_CXVIRTUALSCREEN), user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))


def normalize_rect(x1, y1, x2, y2, bounds=None):
    """Drag corners in any order -> (left, top, width, height), clamped to `bounds`
    (left, top, width, height). None if the result is empty."""
    l, r = sorted((x1, x2))
    t, b = sorted((y1, y2))
    if bounds:
        bl, bt, bw, bh = bounds
        l, t, r, b = max(l, bl), max(t, bt), min(r, bl + bw), min(b, bt + bh)
    if r - l <= 0 or b - t <= 0:
        return None
    return l, t, r - l, b - t


def choose_scale(w: int, h: int, min_height: int = 40) -> int:
    """2x for short crops (small text OCRs badly), never beyond the OCR size limit."""
    if h < min_height and w * 2 <= MAX_DIMENSION and h * 2 <= MAX_DIMENSION:
        return 2
    return 1


def grab(rect, scale: int = 1) -> tuple[bytes, int, int]:
    """Copy rect=(left, top, w, h) from the screen. Returns (BGRA bytes with alpha 255, w, h)
    at `scale` times the size. CAPTUREBLT includes layered/topmost windows."""
    left, top, w, h = rect
    ow, oh = w * scale, h * scale
    if not (0 < ow <= MAX_DIMENSION and 0 < oh <= MAX_DIMENSION):
        raise ScreenError("The selected area has an unsupported size.")
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bmp = gdi32.CreateCompatibleBitmap(screen_dc, ow, oh)
    if not (screen_dc and mem_dc and bmp):
        raise ScreenError("Could not capture the screen.")
    old = gdi32.SelectObject(mem_dc, bmp)
    try:
        if scale == 1:
            ok = gdi32.BitBlt(mem_dc, 0, 0, w, h, screen_dc, left, top, SRCCOPY | CAPTUREBLT)
        else:
            gdi32.SetStretchBltMode(mem_dc, HALFTONE)
            gdi32.SetBrushOrgEx(mem_dc, 0, 0, None)
            ok = gdi32.StretchBlt(mem_dc, 0, 0, ow, oh, screen_dc, left, top, w, h, SRCCOPY | CAPTUREBLT)
        if not ok:
            raise ScreenError("Could not capture the screen.")
        info = BITMAPINFO()
        hdr = info.bmiHeader
        hdr.biSize, hdr.biWidth, hdr.biHeight = ctypes.sizeof(BITMAPINFOHEADER), ow, -oh  # top-down
        hdr.biPlanes, hdr.biBitCount, hdr.biCompression = 1, 32, BI_RGB
        buf = (ctypes.c_ubyte * (ow * oh * 4))()
        if gdi32.GetDIBits(mem_dc, bmp, 0, oh, buf, ctypes.byref(info), DIB_RGB_COLORS) != oh:
            raise ScreenError("Could not read the captured pixels.")
    finally:
        gdi32.SelectObject(mem_dc, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)
    data = bytearray(buf)
    data[3::4] = b"\xff" * (ow * oh)  # GDI leaves alpha at 0; OCR needs opaque pixels
    return bytes(data), ow, oh
