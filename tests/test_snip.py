import ctypes
import pytest

from translator.snip import Snipper

pytestmark = pytest.mark.gui

user32 = ctypes.windll.user32
LEFTDOWN, LEFTUP, RIGHTDOWN, RIGHTUP = 0x2, 0x4, 0x8, 0x10


def pump(root, ms=250):
    root.after(ms, root.quit)
    root.mainloop()


def drag(root, start, end):
    user32.SetCursorPos(*start)
    pump(root, 100)
    user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
    pump(root, 100)
    user32.SetCursorPos(*end)
    pump(root, 100)
    user32.mouse_event(LEFTUP, 0, 0, 0, 0)
    pump(root, 500)  # past the hide delay


@pytest.fixture
def env(tk_root):
    root = tk_root
    events = {"select": [], "cancel": 0, "closed": 0}
    s = Snipper(root, events["select"].append,
                lambda: events.__setitem__("cancel", events["cancel"] + 1),
                lambda: events.__setitem__("closed", events["closed"] + 1))
    yield root, s, events
    s.close()


@pytest.mark.parametrize("a, b", [((500, 400), (700, 500)), ((700, 500), (500, 400))])
def test_drag_in_any_direction_selects_the_box_and_hides_overlay(env, a, b):
    root, s, ev = env
    s.start()
    pump(root)
    assert s.is_active
    drag(root, a, b)
    assert ev["select"] == [(500, 400, 200, 100)]
    assert not s.is_active and ev["cancel"] == 0


def test_tiny_drag_cancels(env):
    root, s, ev = env
    s.start()
    pump(root)
    drag(root, (500, 400), (503, 402))
    assert ev["select"] == [] and ev["cancel"] == 1 and not s.is_active


def test_right_click_cancels(env):
    root, s, ev = env
    s.start()
    pump(root)
    user32.SetCursorPos(600, 450)
    pump(root, 100)
    user32.mouse_event(RIGHTDOWN, 0, 0, 0, 0)
    user32.mouse_event(RIGHTUP, 0, 0, 0, 0)
    pump(root)
    assert ev["select"] == [] and ev["cancel"] == 1 and not s.is_active


def test_to_ppm_converts_bgra_to_dimmed_rgb():
    from translator.snip import to_ppm

    # two pixels: BGRA (0,0,200,255) = red, BGRA (100,0,0,255) = blue
    out = to_ppm(bytes([0, 0, 200, 255, 100, 0, 0, 255]), 2, 1, brightness=0.5)
    assert out == b"P6 2 1 255\n" + bytes([100, 0, 0, 0, 0, 50])


def test_all_four_outline_edges_are_drawn_while_dragging(env):
    from translator import screen

    root, s, ev = env
    s.start()
    pump(root)
    user32.SetCursorPos(500, 400)
    pump(root, 150)
    user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
    pump(root, 150)
    for i in range(1, 11):  # a real hand moves in many small steps
        user32.SetCursorPos(500 + i * 30, 400 + i * 20)
        pump(root, 40)
    pump(root, 200)

    def is_red(x, y):
        d, _, _ = screen.grab((x, y, 1, 1))
        return (d[2], d[1], d[0]) == (255, 45, 45)

    assert is_red(650, 400) and is_red(500, 500), "top/left edges"
    assert is_red(650, 599) and is_red(799, 500), "bottom/right edges"
    user32.mouse_event(LEFTUP, 0, 0, 0, 0)
    pump(root, 600)
    assert ev["select"] == [(500, 400, 300, 200)]
