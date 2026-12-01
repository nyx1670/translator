import pytest

from translator import popup

AREA = (0, 0, 1920, 1040)


def test_place_below_right_of_cursor():
    assert popup.place((100, 100), (400, 100), AREA) == (114, 118)


def test_place_flips_above_near_bottom():
    x, y = popup.place((100, 1000), (400, 100), AREA)
    assert y + 100 <= 1000 and y >= 0


def test_place_clamps_right_edge():
    x, y = popup.place((1900, 100), (400, 100), AREA)
    assert x + 400 + popup.MARGIN <= 1920


def test_place_secondary_monitor_offset():
    area = (-1920, 0, 0, 1040)
    x, y = popup.place((-50, 100), (400, 100), area)
    assert -1920 <= x and x + 400 <= 0


def test_place_never_leaves_top_left():
    x, y = popup.place((0, 0), (5000, 5000), AREA)
    assert x >= popup.MARGIN and y >= popup.MARGIN


def test_error_messages():
    assert "rate" in popup.error_message("rate_limit").lower()
    assert popup.error_message("zzz", "custom") == "custom"
    assert popup.error_message("zzz") == popup.ERROR_TEXT["other"]


@pytest.mark.gui
def test_popup_opens_at_cursor_and_closes_on_escape(tk_root):
    import ctypes

    root = tk_root
    closed = []
    p = popup.Popup(root, on_closed=lambda: closed.append(1))
    ctypes.windll.user32.SetCursorPos(400, 300)
    p.show(1)
    p.set_result(1, "テスト translation " * 5)
    root.update()
    assert p.is_open
    assert abs(p.win.winfo_rootx() - (400 + popup.CURSOR_OFFSET[0])) <= 2
    assert abs(p.win.winfo_rooty() - (300 + popup.CURSOR_OFFSET[1])) <= 2
    p.set_result(2, "stale")  # wrong request id is ignored
    assert "stale" not in p.text.get("1.0", "end")
    p.text.focus_force()  # key events go to the focus window; make that deterministic
    root.update()
    p.text.event_generate("<Escape>")
    root.update()
    assert not p.is_open and closed == [1]


def _m(s):
    return 10 * len(s)


def test_layout_ruby_centers_reading_over_base_and_wraps():
    kw, kr = "会議", "かいぎ"  # 会議 / かいぎ
    lines = [[(kw, kr), ("の", None)] * 3]
    placed, total = popup.layout_ruby(lines, _m, lambda s: 5 * len(s), 60, 20, 10)
    # each kanji unit is 20 wide (base) vs 15 (reading): reading is centred above it
    first = placed[0]
    assert first[3] == kw and first[4] == kr
    assert placed[0][1] == 2.5 and placed[0][0] == 0
    assert placed[0][2] == 10  # base sits below the 10px ruby band
    ys = sorted({p[2] for p in placed})
    assert len(ys) > 1 and total == len(ys) * 34  # wrapped; row height = 10 + 20 + 4


def test_layout_ruby_never_splits_a_pair_and_wraps_latin_by_word():
    lines = [[("hello world again", None)]]
    placed, _ = popup.layout_ruby(lines, _m, _m, 120, 20, 10)
    assert [p[3] for p in placed if p[2] == 0] == ["hello ", "world "]
    assert [p[3] for p in placed if p[2] > 0] == ["again"]


def test_layout_blank_line_keeps_height():
    placed, total = popup.layout_ruby([[("a", None)], [], [("b", None)]], _m, _m, 100, 20, 10)
    assert total == 3 * 24 and [p[2] for p in placed] == [0, 48]  # no ruby band without readings


@pytest.mark.gui
def test_popup_draws_ruby_and_extra_block(tk_root):
    import tkinter as tk

    from translator import reading

    root = tk_root
    p = popup.Popup(root)
    kanji = "会議"
    p.show(1, cursor=(300, 300))
    p.set_result(1, "plain", ruby=reading.segments(kanji))
    root.update()
    canvas = [w for w in p._ruby_frame.winfo_children() if isinstance(w, tk.Canvas)][0]
    texts = [canvas.itemcget(i, "text") for i in canvas.find_all()]
    assert kanji in texts and "かいぎ" in texts  # base and reading both drawn
    ys = {canvas.itemcget(i, "text"): canvas.coords(i)[1] for i in canvas.find_all()}
    assert ys["かいぎ"] < ys[kanji]  # reading sits above the kanji
    assert p._result == "plain"
    p.show(2, cursor=(300, 300))
    p.set_result(2, "english", extra_ruby=reading.segments(kanji))
    root.update()
    assert p.text.get("1.0", "end").strip() == "english"
    assert any(isinstance(w, tk.Label) and w.cget("text") == "Hiragana"
               for w in p._ruby_frame.winfo_children())
    p.close()


def test_clamp_drag_keeps_part_of_the_window_reachable():
    area = (0, 0, 1920, 1080)
    assert popup.clamp_drag(500, 300, (400, 200), area) == (500, 300)
    assert popup.clamp_drag(-5000, -50, (400, 200), area) == (40 - 400, 0)   # grip stays on screen, never above top
    assert popup.clamp_drag(5000, 5000, (400, 200), area) == (1920 - 40, 1080 - 40)
    # a monitor to the left of the primary (negative origin)
    assert popup.clamp_drag(-2500, 10, (400, 200), (-1920, 0, 3840, 1080)) == (-1920 + 40 - 400, 10)


@pytest.mark.gui
def test_popup_shows_original_text_under_the_result(tk_root):
    import tkinter as tk

    from translator import reading

    p = popup.Popup(tk_root)
    p.show(1, cursor=(300, 300))
    p.set_result(1, "金曜日", ruby=reading.segments("金曜日"),
                 source="Please send the report by Friday.")
    tk_root.update()
    labels = [w.cget("text") for w in p._source_frame.winfo_children() if isinstance(w, tk.Label)]
    assert labels == ["Original", "Please send the report by Friday."]
    assert p._result == "金曜日"  # Copy still copies only the translation
    p.set_result(1, "no kanji here", source="again")  # a plain (non-ruby) result also gets the block
    tk_root.update()
    assert [w.cget("text") for w in p._source_frame.winfo_children()][1] == "again"
    p.close()


@pytest.mark.gui
def test_popup_can_be_dragged_and_keeps_its_place(tk_root):
    import ctypes

    user32 = ctypes.windll.user32
    root = tk_root

    def pump(ms):
        root.after(ms, root.quit)
        root.mainloop()

    p = popup.Popup(root)
    user32.SetCursorPos(400, 300)
    p.show(1)
    p.set_result(1, "short result", source="original")
    pump(300)
    x0, y0 = p.win.winfo_rootx(), p.win.winfo_rooty()
    gx, gy = p.status.winfo_rootx() + 4, p.status.winfo_rooty() + 4  # grab the header
    user32.SetCursorPos(gx, gy)
    pump(150)
    user32.mouse_event(0x2, 0, 0, 0, 0)  # left down
    for i in range(1, 9):
        user32.SetCursorPos(gx + 25 * i, gy + 15 * i)
        pump(40)
    user32.mouse_event(0x4, 0, 0, 0, 0)  # left up
    pump(200)
    x1, y1 = p.win.winfo_rootx(), p.win.winfo_rooty()
    assert (x1 - x0, y1 - y0) == (200, 120)
    # new content arriving later must not snap it back to the cursor
    p.set_result(1, "a much longer result " * 8, source="original " * 5)
    pump(200)
    assert (p.win.winfo_rootx(), p.win.winfo_rooty()) == (x1, y1)
    assert p._pinned  # a moved popup no longer closes when it loses focus
    p.close()
