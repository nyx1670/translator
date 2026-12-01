"""Read the user's current selection by copying it, then put the clipboard back.

Uses Ctrl+Insert (not Ctrl+C: Ctrl+C interrupts programs in terminals). The text
is returned to the caller and never logged or stored here.
"""
import ctypes
import time
from ctypes import wintypes

CF_UNICODETEXT = 13
_GDI_FORMATS = {2, 3, 9, 14}  # bitmap, metafilepict, palette, enhmetafile: not HGLOBAL
MAX_FORMAT_BYTES = 20 * 1024 * 1024

VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN, VK_INSERT = 0x10, 0x11, 0x12, 0x5B, 0x5C, 0x2D
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 0x1, 0x2
GMEM_MOVEABLE = 0x2

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _load():
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.OpenClipboard.argtypes, u.OpenClipboard.restype = [wintypes.HWND], wintypes.BOOL
    u.CloseClipboard.argtypes, u.CloseClipboard.restype = [], wintypes.BOOL
    u.EmptyClipboard.argtypes, u.EmptyClipboard.restype = [], wintypes.BOOL
    u.EnumClipboardFormats.argtypes, u.EnumClipboardFormats.restype = [wintypes.UINT], wintypes.UINT
    u.GetClipboardData.argtypes, u.GetClipboardData.restype = [wintypes.UINT], wintypes.HANDLE
    u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u.SetClipboardData.restype = wintypes.HANDLE
    u.GetClipboardSequenceNumber.argtypes = []
    u.GetClipboardSequenceNumber.restype = wintypes.DWORD
    u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    u.RegisterClipboardFormatW.restype = wintypes.UINT
    u.GetAsyncKeyState.argtypes, u.GetAsyncKeyState.restype = [ctypes.c_int], ctypes.c_short
    u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    u.SendInput.restype = wintypes.UINT
    k.GlobalAlloc.argtypes, k.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], wintypes.HGLOBAL
    k.GlobalLock.argtypes, k.GlobalLock.restype = [wintypes.HGLOBAL], ctypes.c_void_p
    k.GlobalUnlock.argtypes, k.GlobalUnlock.restype = [wintypes.HGLOBAL], wintypes.BOOL
    k.GlobalSize.argtypes, k.GlobalSize.restype = [wintypes.HGLOBAL], ctypes.c_size_t
    k.GlobalFree.argtypes, k.GlobalFree.restype = [wintypes.HGLOBAL], wintypes.HGLOBAL
    return u, k


user32, kernel32 = _load()


class Win32:
    """Thin wrapper over the real Windows calls (swapped for a fake in unit tests)."""

    def sleep(self, s: float) -> None:
        time.sleep(s)

    def modifiers_down(self) -> bool:
        return any(user32.GetAsyncKeyState(vk) & 0x8000
                   for vk in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN))

    def seq(self) -> int:
        return user32.GetClipboardSequenceNumber()

    def send_copy(self) -> None:
        def key(vk, flags):
            i = INPUT(type=INPUT_KEYBOARD)
            i.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
            return i

        ext = KEYEVENTF_EXTENDEDKEY
        events = (INPUT * 4)(key(VK_CONTROL, 0), key(VK_INSERT, ext),
                             key(VK_INSERT, ext | KEYEVENTF_KEYUP), key(VK_CONTROL, KEYEVENTF_KEYUP))
        if user32.SendInput(4, events, ctypes.sizeof(INPUT)) != 4:
            raise OSError("SendInput was blocked")

    def _open(self) -> bool:
        for _ in range(20):
            if user32.OpenClipboard(None):
                return True
            time.sleep(0.01)
        return False

    def snapshot(self) -> list[tuple[int, bytes]]:
        if not self._open():
            return []
        out = []
        try:
            fmt = 0
            while True:
                fmt = user32.EnumClipboardFormats(fmt)
                if not fmt:
                    break
                if fmt in _GDI_FORMATS or 0x80 <= fmt <= 0xFF:
                    continue
                h = user32.GetClipboardData(fmt)
                if not h:
                    continue
                size = kernel32.GlobalSize(h)
                if not size or size > MAX_FORMAT_BYTES:
                    continue
                p = kernel32.GlobalLock(h)
                if not p:
                    continue
                try:
                    out.append((fmt, ctypes.string_at(p, size)))
                finally:
                    kernel32.GlobalUnlock(h)
        finally:
            user32.CloseClipboard()
        return out

    def read_text(self) -> str | None:
        if not self._open():
            return None
        try:
            h = user32.GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None
            p = kernel32.GlobalLock(h)
            if not p:
                return None
            try:
                return ctypes.wstring_at(p)
            finally:
                kernel32.GlobalUnlock(h)
        finally:
            user32.CloseClipboard()

    def restore(self, snap: list[tuple[int, bytes]]) -> None:
        if not self._open():
            return
        try:
            user32.EmptyClipboard()
            items = list(snap)
            # Ask Win+V history / cloud sync not to store our restore write.
            items.append((user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory"), bytes(4)))
            items.append((user32.RegisterClipboardFormatW("CanUploadToCloudClipboard"), bytes(4)))
            items.append((user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), bytes(1)))
            for fmt, data in items:
                h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data) or 1)
                if not h:
                    continue
                p = kernel32.GlobalLock(h)
                ctypes.memmove(p, data, len(data))
                kernel32.GlobalUnlock(h)
                if not user32.SetClipboardData(fmt, h):
                    kernel32.GlobalFree(h)
        finally:
            user32.CloseClipboard()


class CaptureError(Exception):
    """Message is safe to show the user (contains no selected text)."""


def capture_selection(api=None, release_timeout: float = 1.5, copy_timeout: float = 0.8,
                      text_timeout: float = 0.8, settle: float = 0.06) -> str | None:
    """Return the selected text, or None if nothing is selected. Clipboard is restored."""
    api = api or Win32()
    waited = 0.0
    while api.modifiers_down():
        if waited >= release_timeout:
            raise CaptureError("Release the hotkey keys and try again.")
        api.sleep(0.02)
        waited += 0.02

    snap = api.snapshot()
    before = api.seq()
    try:
        api.send_copy()
    except OSError:
        raise CaptureError("Could not read the selection from this window.") from None

    waited = 0.0
    while api.seq() == before:
        if waited >= copy_timeout:
            return None  # nothing selected, or the app ignored the copy; clipboard untouched
        api.sleep(0.02)
        waited += 0.02

    # Some apps (Acrobat) fill the clipboard in several steps: the sequence number changes
    # first and the text arrives a moment later. Wait for the text, then for things to settle.
    text, waited = None, 0.0
    while True:
        text = api.read_text()
        if text and text.strip():
            break
        if waited >= text_timeout:
            break
        api.sleep(0.02)
        waited += 0.02
    for _ in range(10):
        after = api.seq()
        api.sleep(settle)
        if api.seq() == after:
            break
    else:
        return text if text and text.strip() else None  # clipboard still changing: leave it alone
    api.restore(snap)  # nobody copied something else meanwhile
    return text if text and text.strip() else None
