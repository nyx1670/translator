"""Real-hotkey tests: inject key presses with SendInput. Run with: pytest -m gui"""
import ctypes
import threading

import pytest

from translator import config
from translator.capture import INPUT, KEYBDINPUT, user32
from translator.hotkeys import HotkeyError, HotkeyListener

pytestmark = pytest.mark.gui

COMBO = "ctrl+alt+shift+f12"  # obscure on purpose


def _press(vks):
    def key(vk, up):
        i = INPUT(type=1)
        i.ki = KEYBDINPUT(wVk=vk, dwFlags=2 if up else 0)
        return i

    evs = [key(v, False) for v in vks] + [key(v, True) for v in reversed(vks)]
    arr = (INPUT * len(evs))(*evs)
    assert user32.SendInput(len(evs), arr, ctypes.sizeof(INPUT)) == len(evs)


def test_hotkey_fires_and_taken_combo_errors():
    mods, vk = config.parse_hotkey(COMBO)
    hit = threading.Event()
    seen = []
    a = HotkeyListener(lambda hid: (seen.append(hid), hit.set()))
    a.start({7: (mods, vk, COMBO)})
    try:
        _press([0x11, 0x12, 0x10, vk])
        assert hit.wait(3)
        assert seen == [7]

        b = HotkeyListener(lambda hid: None)
        with pytest.raises(HotkeyError) as ei:
            b.start({8: (mods, vk, COMBO)})
        assert COMBO in str(ei.value)

        # extra registration (Esc fallback path) works from another thread
        esc_hit = threading.Event()
        a._on_hotkey = lambda hid: esc_hit.set() if hid == 99 else None
        a.register_extra(99, 0, 0x1B)  # Esc, no modifiers
        threading.Event().wait(0.3)
        _press([0x1B])
        assert esc_hit.wait(3)
        a.unregister_extra(99)
    finally:
        a.stop()
