"""Drag-a-box screen selection. Must be used from the Tk thread.

One opaque window covers every monitor and shows a frozen, dimmed copy of the screen; the
red box is a canvas rectangle drawn on it (a single window, so nothing can get out of sync
while the mouse moves). When the mouse is released the window is removed first, then
`on_select` is called so the overlay is not in the screenshot that is taken next.
"""
import tkinter as tk

from .screen import grab, normalize_rect, virtual_screen

MIN_SIZE = 8  # drags smaller than this (px) count as a cancel
HIDE_DELAY_MS = 150  # let the compositor drop the overlay before the screen is grabbed
DIM = 0.45  # brightness of the frozen screen behind the selection
OUTLINE = "#ff2d2d"


def to_ppm(bgra: bytes, w: int, h: int, brightness: float = DIM) -> bytes:
    """BGRA pixels -> dimmed binary PPM (what Tk's PhotoImage can load), using C-level
    slice assignment and a byte translate table so it is fast on multi-monitor screens."""
    rgb = bytearray(w * h * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    table = bytes(int(i * brightness) for i in range(256))
    return b"P6 %d %d 255\n" % (w, h) + bytes(rgb).translate(table)


class Snipper:
    def __init__(self, root: tk.Tk, on_select, on_cancel=None, on_closed=None):
        """on_select((left, top, w, h)) after the overlay is gone; on_cancel() on Esc,
        right-click or a tiny drag; on_closed() whenever the overlay closes."""
        self.root = root
        self.on_select, self.on_cancel, self.on_closed = on_select, on_cancel, on_closed
        self.win: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self._img = None
        self._box = None
        self._start = None

    @property
    def is_active(self) -> bool:
        return self.win is not None

    def start(self) -> None:
        self.close()
        x, y, w, h = virtual_screen()
        data, pw, ph = grab((x, y, w, h))  # frozen before our own window exists
        self._img = tk.PhotoImage(master=self.root, data=to_ppm(data, pw, ph), format="PPM")
        del data
        win = tk.Toplevel(self.root)
        self.win = win
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry(f"{w}x{h}{x:+d}{y:+d}")  # negative origins need the explicit sign
        canvas = tk.Canvas(win, width=w, height=h, highlightthickness=0, bd=0, cursor="crosshair")
        canvas.pack()
        canvas.create_image(0, 0, image=self._img, anchor="nw")
        self.canvas = canvas
        for widget in (win, canvas):
            widget.bind("<Escape>", lambda e: self.cancel())
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._motion)
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<ButtonPress-3>", lambda e: self.cancel())
        win.deiconify()
        win.lift()
        win.after(20, self._grab_focus)

    def _grab_focus(self) -> None:
        if self.win is not None:
            try:
                self.win.focus_force()
                self.canvas.focus_set()
            except tk.TclError:
                pass

    # --- mouse -----------------------------------------------------------
    def _press(self, e) -> None:
        self._start = (e.x_root, e.y_root, e.x, e.y)
        self._box = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=OUTLINE, width=2)

    def _motion(self, e) -> None:
        if self._start and self._box:
            _, _, cx, cy = self._start
            self.canvas.coords(self._box, cx, cy, e.x, e.y)

    def _release(self, e) -> None:
        if not self._start:
            return
        rx, ry, _, _ = self._start
        rect = normalize_rect(rx, ry, e.x_root, e.y_root, virtual_screen())
        if rect is None or rect[2] < MIN_SIZE or rect[3] < MIN_SIZE:
            self.cancel()
            return
        self.close()
        self.root.after(HIDE_DELAY_MS, lambda: self.on_select(rect))

    # --- lifecycle -------------------------------------------------------
    def cancel(self) -> None:
        was_active = self.is_active
        self.close()
        if was_active and self.on_cancel:
            self.on_cancel()

    def close(self) -> None:
        if self.win is None:
            return
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.win = self.canvas = self._img = self._box = self._start = None
        if self.on_closed:
            self.on_closed()
