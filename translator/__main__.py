"""Entry point: python -m translator

Threads: Tk (main) <- queue <- hotkey thread; each hotkey press starts a worker thread
that captures the selection and calls the model. Only the Tk thread touches widgets.
"""
import ctypes
import queue
import sys
import threading
import tkinter as tk

from . import config, model, ocr, reading, screen
from .capture import CaptureError, capture_selection
from .hotkeys import HotkeyError, HotkeyListener
from .popup import Popup, cursor_pos, error_message, init_dpi
from .snip import Snipper
from .tray import Tray

ID_TO_EN, ID_TO_JA, ID_SCREEN_EN, ID_SCREEN_JA, ID_ESC_SNIP, ID_ESC = 1, 2, 3, 4, 98, 99
VK_ESCAPE = 0x1B
TARGETS = {ID_TO_EN: "en", ID_TO_JA: "ja"}
SCREEN_TARGETS = {ID_SCREEN_EN: "en", ID_SCREEN_JA: "ja"}
ERROR_ALREADY_EXISTS = 183


def _already_running() -> bool:
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = ctypes.c_void_p
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    handle = k.CreateMutexW(None, 1, "Local\\TranslatorHotkeyApp")
    _already_running.handle = handle  # keep alive for the process lifetime
    return ctypes.get_last_error() == ERROR_ALREADY_EXISTS


class App:
    def __init__(self, cfg: config.Config):
        self.cfg = cfg
        self.ui: queue.Queue = queue.Queue()
        self.capture_lock = threading.Lock()
        self.request_id = 0
        self.root = tk.Tk()
        self.root.withdraw()
        self.listener = HotkeyListener(lambda hid: self.ui.put(("hotkey", hid)))
        self.popup = Popup(
            self.root,
            on_focus_denied=lambda: self.listener.register_extra(ID_ESC, 0, VK_ESCAPE),
            on_closed=lambda: self.listener.unregister_extra(ID_ESC),
        )
        # The overlay's Esc has its own hotkey id so closing a popup can't unregister it.
        self.screen_target = "en"  # language the current screen selection translates into
        self.snipper = Snipper(
            self.root, self._screen_selected,
            on_closed=lambda: self.listener.unregister_extra(ID_ESC_SNIP),
        )

    def start(self) -> None:
        en = config.parse_hotkey(self.cfg.hotkey_to_en)
        ja = config.parse_hotkey(self.cfg.hotkey_to_ja)
        scr_en = config.parse_hotkey(self.cfg.hotkey_screen_to_en)
        scr_ja = config.parse_hotkey(self.cfg.hotkey_screen_to_ja)
        self.listener.start({
            ID_TO_EN: (*en, self.cfg.hotkey_to_en),
            ID_TO_JA: (*ja, self.cfg.hotkey_to_ja),
            ID_SCREEN_EN: (*scr_en, self.cfg.hotkey_screen_to_en),
            ID_SCREEN_JA: (*scr_ja, self.cfg.hotkey_screen_to_ja),
        })
        print(f"Translator running. {self.cfg.hotkey_to_en} -> English, "
              f"{self.cfg.hotkey_to_ja} -> Japanese. Screen area: {self.cfg.hotkey_screen_to_en} -> "
              f"English, {self.cfg.hotkey_screen_to_ja} -> Japanese. Ctrl+C here to quit.", flush=True)
        c = self.cfg
        self.tray = Tray("Translator", [
            f"{c.hotkey_to_en}: selected text to English",
            f"{c.hotkey_to_ja}: selected text to Japanese",
            f"{c.hotkey_screen_to_en}: screen area to English",
            f"{c.hotkey_screen_to_ja}: screen area to Japanese",
        ], lambda: self.ui.put(("quit",)))  # tray thread -> Tk thread via the queue
        self.tray.start()
        self.root.after(50, self._poll)
        try:
            self.root.mainloop()
        finally:
            self.tray.stop()
            self.listener.stop()

    def _poll(self) -> None:
        try:
            while True:
                self._handle(self.ui.get_nowait())
        except queue.Empty:
            pass
        self.root.after(50, self._poll)

    def _handle(self, item) -> None:
        kind = item[0]
        if kind == "quit":
            self.root.quit()
        elif kind == "hotkey":
            hid = item[1]
            if hid == ID_ESC:
                self.popup.close()
            elif hid == ID_ESC_SNIP:
                self.snipper.cancel()
            elif hid in SCREEN_TARGETS:
                target = SCREEN_TARGETS[hid]
                if self.snipper.is_active and target == self.screen_target:
                    self.snipper.cancel()  # pressing the same hotkey again cancels
                else:  # start, or switch language while the overlay is already up
                    self.popup.close()
                    self.screen_target = target
                    self.snipper.start()
                    self.listener.register_extra(ID_ESC_SNIP, 0, VK_ESCAPE)
            elif hid in TARGETS:
                self.snipper.cancel()
                self.request_id += 1
                threading.Thread(target=self._work, args=(self.request_id, TARGETS[hid], cursor_pos()),
                                 daemon=True).start()
        elif kind == "show":
            if item[1] == self.request_id:
                self.popup.show(item[1], item[2])
        elif kind == "result":
            self.popup.set_result(*item[1:])
        elif kind == "error":
            self.popup.set_error(item[1], item[2])

    def _work(self, rid: int, target: str, cursor) -> None:
        """Worker thread: capture, then translate. Never touches Tk."""
        try:
            with self.capture_lock:
                text = capture_selection()
        except CaptureError as e:
            self.ui.put(("show", rid, cursor))
            self.ui.put(("error", rid, str(e)))
            return
        self.ui.put(("show", rid, cursor))
        if text is None:
            self.ui.put(("error", rid, error_message("no_selection")))
            return
        self._translate(rid, text, target)

    def _screen_selected(self, rect) -> None:
        """Tk thread: the user finished dragging a box; do the heavy work off-thread."""
        self.request_id += 1
        threading.Thread(target=self._screen_work, args=(self.request_id, rect, self.screen_target),
                         daemon=True).start()

    def _screen_work(self, rid: int, rect, target: str) -> None:
        """Worker thread: grab pixels, OCR, translate. Pixels and text stay in memory."""
        left, top, w, h = rect
        anchor = (left, top + h)  # popup opens just below the selected box
        shown = False
        try:
            data, pw, ph = screen.grab(rect, screen.choose_scale(w, h))
            self.ui.put(("show", rid, anchor))  # after the grab, so it is not in the picture
            shown = True
            text = ocr.recognize(data, pw, ph)
        except (screen.ScreenError, ocr.OcrError) as e:
            if not shown:
                self.ui.put(("show", rid, anchor))
            self.ui.put(("error", rid, str(e)))
            return
        if not text.strip():
            self.ui.put(("error", rid, error_message("no_text")))
            return
        self._translate(rid, text, target)

    def _translate(self, rid: int, text: str, target: str) -> None:
        try:
            out = model.translate(text, target, self.cfg.ja_register)
            if target == "ja":  # show the Japanese output with hiragana on its kanji
                ruby = reading.segments(out) if reading.has_kanji(out) else None
                self.ui.put(("result", rid, out, ruby, None, text))  # + the English original
            else:  # show the Japanese source with hiragana under the English
                extra = reading.segments(text) if reading.has_kanji(text) else None
                self.ui.put(("result", rid, out, None, extra))
        except model.TranslationError as e:
            self.ui.put(("error", rid, error_message(e.kind, str(e))))
        except Exception:  # never include the exception text: it could carry user text
            self.ui.put(("error", rid, error_message("other")))


def _report(message: str, error: bool = True) -> None:
    """Console message, plus a dialog in the windowed .exe (it has no console to read)."""
    print(message, file=sys.stderr if error else sys.stdout)
    if getattr(sys, "frozen", False):
        ctypes.windll.user32.MessageBoxW(None, message, "Translator", 0x10 if error else 0x40)


def main() -> int:
    if _already_running():
        _report("Translator is already running. Look for its icon in the system tray.")
        return 1
    try:
        cfg = config.load()
    except config.ConfigError as e:
        _report(f"Config error: {e}")
        return 2
    init_dpi()
    app = App(cfg)
    try:
        app.start()
    except HotkeyError as e:
        _report(str(e))
        return 3
    except KeyboardInterrupt:
        pass
    return 0


def run() -> int:
    """main() plus a last-resort handler, so the windowed .exe never dies silently."""
    try:
        return main()
    except Exception as e:  # report the type only, never the message (it could hold user text)
        _report(f"Translator crashed ({type(e).__name__}).")
        return 4


if __name__ == "__main__":
    raise SystemExit(run())
