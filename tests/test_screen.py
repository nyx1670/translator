import tkinter as tk

import pytest

from translator import screen


def test_normalize_any_drag_direction():
    assert screen.normalize_rect(100, 80, 10, 20) == (10, 20, 90, 60)
    assert screen.normalize_rect(10, 20, 100, 80) == (10, 20, 90, 60)


def test_normalize_clamps_to_bounds_including_negative_origin():
    bounds = (-1920, 0, 3840, 1080)
    assert screen.normalize_rect(-2000, -10, 50, 2000, bounds) == (-1920, 0, 1970, 1080)


def test_normalize_empty_is_none():
    assert screen.normalize_rect(5, 5, 5, 50) is None
    assert screen.normalize_rect(5000, 5, 6000, 50, (0, 0, 100, 100)) is None


def test_choose_scale():
    assert screen.choose_scale(300, 30) == 2
    assert screen.choose_scale(300, 60) == 1
    assert screen.choose_scale(9000, 30) == 1  # 2x would exceed the OCR size limit


def test_grab_rejects_oversize():
    with pytest.raises(screen.ScreenError):
        screen.grab((0, 0, 10001, 10))


def _solid_window(root, color, x=300, y=300, size=120):
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg=color)
    win.geometry(f"{size}x{size}+{x}+{y}")
    win.update()
    win.after(200, root.quit)
    root.mainloop()
    return win


@pytest.mark.gui
def test_grab_returns_known_pixels_with_opaque_alpha(tk_root):
    win = _solid_window(tk_root, "#ff0000")
    try:
        data, w, h = screen.grab((320, 320, 40, 40))
    finally:
        win.destroy()
    assert (w, h) == (40, 40) and len(data) == 40 * 40 * 4
    b, g, r, a = data[0], data[1], data[2], data[3]  # BGRA
    assert (r, g, b, a) == (255, 0, 0, 255)
    assert data[3::4] == b"\xff" * (40 * 40)


@pytest.mark.gui
def test_grab_scaled_doubles_size(tk_root):
    win = _solid_window(tk_root, "#0000ff")
    try:
        data, w, h = screen.grab((320, 320, 30, 20), scale=2)
    finally:
        win.destroy()
    assert (w, h) == (60, 40) and len(data) == 60 * 40 * 4
    assert data[0] == 255 and data[2] == 0  # blue in BGRA
