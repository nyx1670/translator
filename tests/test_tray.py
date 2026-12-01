import ctypes
import threading
import time
from ctypes import wintypes

import pytest

from translator import tray
from translator.capture import INPUT, KEYBDINPUT, user32 as cu

pytestmark = pytest.mark.gui
u = ctypes.WinDLL("user32", use_last_error=True)
u.IsWindowVisible.argtypes = [wintypes.HWND]
u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u.EnumWindows.argtypes = [CB, wintypes.LPARAM]


def menu_windows():
    out = []

    def cb(h, _):
        b = ctypes.create_unicode_buffer(32)
        u.GetClassNameW(h, b, 32)
        if b.value == "#32768" and u.IsWindowVisible(h):
            out.append(h)
        return True

    u.EnumWindows(CB(cb), 0)
    return out


def press(vk):
    def k(up):
        i = INPUT(type=1)
        i.ki = KEYBDINPUT(wVk=vk, dwFlags=2 if up else 0)
        return i

    arr = (INPUT * 2)(k(False), k(True))
    cu.SendInput(2, arr, ctypes.sizeof(INPUT))


def wait_for(pred, timeout=5.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_icon_file_exists():
    assert tray.resource_path("assets/translator.ico").is_file()


def test_menu_opens_on_click_and_quit_item_calls_back():
    quit_called = threading.Event()
    t = tray.Tray("Translator test", ["line one", "line two"], quit_called.set)
    t.start()
    try:
        assert t.hwnd
        user32 = tray.user32
        user32.PostMessageW(t.hwnd, tray.CALLBACK_MSG, 0, tray.WM_RBUTTONUP)  # what a right-click sends
        assert wait_for(menu_windows), "context menu did not appear"
        press(0x51)  # 'Q': the &Quit mnemonic
        assert quit_called.wait(5), "Quit did not call back"
        assert wait_for(lambda: not menu_windows()), "menu stayed open"
    finally:
        t.stop()
    assert not t._thread.is_alive()


def test_escape_closes_menu_without_quitting():
    quit_called = threading.Event()
    t = tray.Tray("Translator test", [], quit_called.set)
    t.start()
    try:
        tray.user32.PostMessageW(t.hwnd, tray.CALLBACK_MSG, 0, tray.WM_RBUTTONUP)
        assert wait_for(menu_windows)
        press(0x1B)
        assert wait_for(lambda: not menu_windows())
        assert not quit_called.is_set()
    finally:
        t.stop()
