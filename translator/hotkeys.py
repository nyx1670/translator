"""Global hotkeys via RegisterHotKey on a dedicated message-loop thread.

RegisterHotKey is per-thread, so every (un)registration, including later ones,
is queued to this thread. The callback runs on this thread: it must not touch Tk.
"""
import ctypes
import queue
import threading
from ctypes import wintypes

MOD_NOREPEAT = 0x4000
WM_HOTKEY, WM_APP, WM_QUIT = 0x0312, 0x8000, 0x0012
PM_NOREMOVE = 0


class HotkeyError(Exception):
    """Message names the combos that could not be registered."""


def _load():
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    u.RegisterHotKey.restype = wintypes.BOOL
    u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    u.UnregisterHotKey.restype = wintypes.BOOL
    u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u.GetMessageW.restype = ctypes.c_int
    u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                               wintypes.UINT, wintypes.UINT]
    u.PeekMessageW.restype = wintypes.BOOL
    u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.PostThreadMessageW.restype = wintypes.BOOL
    k.GetCurrentThreadId.argtypes, k.GetCurrentThreadId.restype = [], wintypes.DWORD
    return u, k


user32, kernel32 = _load()


class HotkeyListener:
    def __init__(self, on_hotkey):
        """on_hotkey(hotkey_id) is called on the listener thread."""
        self._on_hotkey = on_hotkey
        self._cmds: queue.Queue = queue.Queue()
        self._ready = threading.Event()
        self._tid = 0
        self._thread = threading.Thread(target=self._run, name="hotkeys", daemon=True)

    def start(self, bindings: dict[int, tuple[int, int, str]]) -> None:
        """bindings: id -> (modifiers, vk, name). Raises HotkeyError listing failures."""
        self._failed: list[str] = []
        self._initial = bindings
        self._thread.start()
        self._ready.wait(5)
        if self._failed:
            self.stop()
            raise HotkeyError("Could not register: " + ", ".join(self._failed)
                              + " (already used by another program?)")

    def _register(self, hid: int, mods: int, vk: int) -> bool:
        return bool(user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk))

    def _run(self) -> None:
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)  # create the queue
        self._tid = kernel32.GetCurrentThreadId()
        for hid, (mods, vk, name) in self._initial.items():
            if not self._register(hid, mods, vk):
                self._failed.append(name)
        self._ready.set()
        if self._failed:
            for hid in self._initial:
                user32.UnregisterHotKey(None, hid)
            return
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self._on_hotkey(int(msg.wParam))
            elif msg.message == WM_APP:
                while True:
                    try:
                        self._cmds.get_nowait()()
                    except queue.Empty:
                        break
        for hid in self._initial:
            user32.UnregisterHotKey(None, hid)

    def run_on_thread(self, fn) -> None:
        """Run fn() on the listener thread (e.g. a temporary Esc registration)."""
        self._cmds.put(fn)
        user32.PostThreadMessageW(self._tid, WM_APP, 0, 0)

    def register_extra(self, hid: int, mods: int, vk: int) -> None:
        self.run_on_thread(lambda: self._register(hid, mods, vk))

    def unregister_extra(self, hid: int) -> None:
        self.run_on_thread(lambda: user32.UnregisterHotKey(None, hid))

    def stop(self) -> None:
        if self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(2)
