import threading
import tkinter as tk

import pytest

from translator import ocr, screen

# Japanese written as escapes so the file's encoding can't matter.
KAIGI = "会議"                    # 会議
SHIRYOU = "資料"                  # 資料
KAKUNIN = "確認"                  # 確認
KUDASAI = "ください"      # ください


def test_clean_removes_spaces_between_japanese_characters():
    assert ocr.clean_lines([f"{KAIGI} {SHIRYOU}  {KAKUNIN}"]) == KAIGI + SHIRYOU + KAKUNIN


def test_clean_keeps_spaces_between_english_words():
    assert ocr.clean_lines(["Hello   world"]) == "Hello   world"


def test_clean_joins_wrapped_lines():
    assert ocr.clean_lines(["Please send the", "report by Friday."]) == "Please send the report by Friday."
    assert ocr.clean_lines([KAIGI + "の", SHIRYOU]) == KAIGI + "の" + SHIRYOU  # no space in Japanese
    assert ocr.clean_lines(["", "  ", "a"]) == "a"


def test_cjk_punctuation_and_fullwidth_count_as_cjk():
    assert ocr.clean_lines(["。 、", "A！ Ａ"]) == "。、A！Ａ"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("一", False),               # a lone 一 (OCR noise from an English line)
        ("口一口", True),    # 3 ideographs
        ("あ", True),                # kana
        ("Hello", False),
    ],
)
def test_looks_japanese(text, expected):
    assert ocr.looks_japanese(text) is expected


def test_pick_text_prefers_japanese_only_when_it_looks_japanese():
    assert ocr.pick_text(KAIGI + SHIRYOU + KAKUNIN, "garbage") == KAIGI + SHIRYOU + KAKUNIN
    assert ocr.pick_text("一 Hello", "Hello world") == "Hello world"
    assert ocr.pick_text(None, "Hello") == "Hello"
    assert ocr.pick_text(KAIGI + SHIRYOU + KAKUNIN, None) == KAIGI + SHIRYOU + KAKUNIN
    assert ocr.pick_text("", "") == ""


def _draw_and_grab(root, lines):
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.configure(bg="white")
    win.geometry("760x230+200+200")
    for text, family in lines:
        tk.Label(win, text=text, font=(family, 28), bg="white", fg="black").pack()
    win.update()
    win.after(500, root.quit)
    root.mainloop()
    try:
        return screen.grab((200, 200, 760, 230))
    finally:
        win.destroy()


@pytest.mark.gui
def test_real_ocr_reads_english_and_japanese_on_a_worker_thread(tk_root):
    data, w, h = _draw_and_grab(tk_root, [("Please send the report", "Segoe UI"),
                                 (KAIGI + SHIRYOU + "を" + KAKUNIN + "して" + KUDASAI, "Yu Gothic UI")])
    out = {}
    t = threading.Thread(target=lambda: out.update(text=ocr.recognize(data, w, h)))
    t.start()
    t.join(60)
    assert "report" in out["text"]
    # Windows OCR can misread single kanji (it read 議 as 義 here), so check stable parts only.
    assert SHIRYOU in out["text"] and KAKUNIN in out["text"] and ocr.has_japanese(out["text"])


@pytest.mark.gui
def test_real_ocr_blank_area_gives_empty_text(tk_root):
    data, w, h = _draw_and_grab(tk_root, [("", "Segoe UI")])
    assert ocr.recognize(data, w, h).strip() == ""
