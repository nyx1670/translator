"""Translation popup shown next to the cursor. Tk must only be used from the thread
that created it; other threads hand results over via a queue (see __main__)."""
import ctypes
import re
import tkinter as tk
from ctypes import wintypes
from tkinter import font as tkfont

from .screen import virtual_screen

MARGIN = 8
CURSOR_OFFSET = (14, 18)
MAX_LINES = 14
MAX_SOURCE_CHARS = 1000

ERROR_TEXT = {
    "no_selection": "No text is selected.",
    "no_text": "No text found in the selected area.",
    "capture": "Could not read the selection from this window.",
    "rate_limit": "Rate limit reached. Try again in a minute.",
    "network": "Could not reach Google Translate. Check your connection.",
    "blocked": "Google Translate returned no translation.",
    "api": "Google Translate had a problem. Try again shortly.",
    "other": "Translation failed.",
}


def error_message(kind: str, fallback: str = "") -> str:
    return ERROR_TEXT.get(kind) or fallback or ERROR_TEXT["other"]


def place(cursor, size, area):
    """Top-left for a (w, h) window near `cursor`, kept inside `area` (l, t, r, b)."""
    (cx, cy), (w, h) = cursor, size
    l, t, r, b = area
    x, y = cx + CURSOR_OFFSET[0], cy + CURSOR_OFFSET[1]
    if y + h + MARGIN > b:  # no room below: put it above the cursor
        y = cy - h - CURSOR_OFFSET[1]
    if x + w + MARGIN > r:
        x = r - w - MARGIN
    x = max(l + MARGIN, x)
    y = max(t + MARGIN, min(y, b - h - MARGIN))
    return x, y


def clamp_drag(x, y, size, bounds, grip=40):
    """Keep a dragged window reachable: at least `grip` px of it stays on the virtual
    screen (left, top, w, h), and its title strip never goes above the top edge."""
    (w, h), (bl, bt, bw, bh) = size, bounds
    x = max(bl + grip - w, min(x, bl + bw - grip))
    y = max(bt, min(y, bt + bh - grip))
    return x, y


_UNIT = re.compile(r"[A-Za-z0-9_'’]+[^\w\s]*\s*|\s+|.", re.S)


def layout_ruby(lines, measure_base, measure_ruby, max_width, base_h, ruby_h, line_gap=4):
    """Lay out ruby text (small reading above its base). Pure function, no Tk.

    lines: [[(text, reading or None), ...], ...]. Returns (placements, total_height);
    each placement is (base_x, ruby_x, base_y, text, reading), and the reading is drawn
    at base_y - ruby_h. Plain text wraps at word (Latin) or character (Japanese)
    boundaries; a base+reading pair never splits. A row with no reading gets no ruby band.
    """
    rows = []  # each row: list of (x, w, bw, rw, unit, reading)
    for line in lines:
        row, x = [], 0
        for text, reading in line:
            units = [(text, reading)] if reading else [(u, None) for u in _UNIT.findall(text)]
            for u, r in units:
                bw = measure_base(u)
                rw = measure_ruby(r) if r else 0
                w = max(bw, rw)
                if x > 0 and x + w > max_width and u.strip():
                    rows.append(row)
                    row, x = [], 0
                if x == 0 and not u.strip():
                    continue  # no leading blanks on a wrapped line
                row.append((x, w, bw, rw, u, r))
                x += w
        rows.append(row)
    out, y = [], 0
    for row in rows:
        has_ruby = any(r for *_, r in row)
        base_y = y + (ruby_h if has_ruby else 0)
        for x, w, bw, rw, u, r in row:
            out.append((x + (w - bw) / 2, x + (w - rw) / 2, base_y, u, r))
        y = base_y + base_h + line_gap
    return out, y


def init_dpi() -> None:
    """Per-monitor DPI awareness; call before creating Tk so coordinates match."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        ctypes.windll.user32.SetProcessDPIAware()


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def work_area_at(x: int, y: int) -> tuple[int, int, int, int]:
    u = ctypes.windll.user32
    u.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    u.MonitorFromPoint.restype = wintypes.HANDLE
    u.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
    mon = u.MonitorFromPoint(wintypes.POINT(x, y), 2)  # MONITOR_DEFAULTTONEAREST
    info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    u.GetMonitorInfoW(mon, ctypes.byref(info))
    r = info.rcWork
    return r.left, r.top, r.right, r.bottom


class Popup:
    def __init__(self, root: tk.Tk, on_focus_denied=None, on_closed=None):
        self.root = root
        self.on_focus_denied = on_focus_denied  # e.g. register a temporary Esc hotkey
        self.on_closed = on_closed
        self.win: tk.Toplevel | None = None
        self.text: tk.Text | None = None
        self.request_id = 0
        self._had_focus = False
        self._font = tkfont.Font(family="Segoe UI", size=11)

    # --- lifecycle -------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.win is not None

    def show(self, request_id: int, cursor=None) -> None:
        """Open (or reuse) the popup in 'Translating...' state at the cursor."""
        self.close()
        self.request_id = request_id
        self._cursor = cursor or cursor_pos()
        w = tk.Toplevel(self.root)
        self.win = w
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg="#8a8a8a", padx=1, pady=1)
        body = tk.Frame(w, bg="#ffffff", padx=10, pady=8)
        body.pack(fill="both", expand=True)
        bar = tk.Frame(body, bg="#ffffff")
        bar.pack(fill="x")
        self.status = tk.Label(bar, text="Translating...", bg="#ffffff", fg="#666666",
                               font=(self._font.actual("family"), 9))
        self.status.pack(side="left")
        tk.Button(bar, text="✕", relief="flat", bg="#ffffff", command=self.close,
                  borderwidth=0, cursor="hand2").pack(side="right")
        self.copy_btn = tk.Button(bar, text="Copy", relief="groove", state="disabled",
                                  command=self._copy, cursor="hand2")
        self.copy_btn.pack(side="right", padx=6)
        self.text = tk.Text(body, width=48, height=2, wrap="word", font=self._font,
                            bg="#ffffff", fg="#1a1a1a", relief="flat", borderwidth=0,
                            highlightthickness=0, padx=0, pady=4)
        self.text.pack(fill="both", expand=True)
        self.text.insert("1.0", "…")
        self.text.configure(state="disabled")
        self._body = body
        self._ruby_frame = None
        self._source_frame = None
        self._result = ""
        self._user_pos = None  # set once the user drags the popup somewhere
        self._drag = None
        self._pinned = False   # a moved popup stays open when it loses focus (Esc or X closes it)
        for widget in (bar, self.status, body):
            self._make_draggable(widget)
        for widget in (w, self.text):
            widget.bind("<Escape>", lambda e: self.close())
        self.text.bind("<Control-a>", self._select_all)
        w.bind("<Control-c>", lambda e: self._copy())
        w.bind("<FocusIn>", self._focus_in)
        w.bind("<FocusOut>", self._focus_out)
        self._reposition()
        w.deiconify()
        w.lift()
        w.after(30, self._grab_focus)
        w.after(300, self._check_focus)

    def close(self) -> None:
        if self.win is None:
            return
        win, self.win, self.text = self.win, None, None
        self._had_focus = False
        try:
            win.destroy()
        except tk.TclError:
            pass
        if self.on_closed:
            self.on_closed()

    # --- content ---------------------------------------------------------
    def set_result(self, request_id: int, text: str, ruby=None, extra_ruby=None, source=None) -> None:
        """`text` is what Copy copies. `ruby` (segments from reading.segments) replaces
        the plain text with kanji + small hiragana above. `extra_ruby` is shown under
        the text with a "Hiragana" label (the source Japanese). `source` is the plain
        original text, shown under the result with an "Original" label."""
        if not self._current(request_id):
            return
        self._result = text
        self._fill("" if ruby else text, ruby or extra_ruby, labelled=not ruby, source=source)
        self.status.configure(text="Translation", fg="#666666")
        self.copy_btn.configure(state="normal")

    def set_error(self, request_id: int, message: str) -> None:
        if not self._current(request_id):
            return
        self._result = message
        self._fill(message)
        self.status.configure(text="Error", fg="#b00020")

    def _current(self, request_id: int) -> bool:
        return self.win is not None and request_id == self.request_id

    def _fill(self, text: str, ruby=None, labelled: bool = False, source=None) -> None:
        t = self.text
        for attr in ("_ruby_frame", "_source_frame"):
            if getattr(self, attr) is not None:
                getattr(self, attr).destroy()
                setattr(self, attr, None)
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("1.0", text)
        t.update_idletasks()
        if text:
            if not t.winfo_manager():
                t.pack(fill="both", expand=True)
            # Count wrapped lines by measuring, not t.count(): the widget may not be laid
            # out yet when a result arrives right after show().
            h = self._font.metrics("linespace")
            _, total = layout_ruby([[(ln, None)] for ln in text.split("\n")], self._font.measure,
                                   self._font.measure, self._font.measure("0") * 48, h, 0, 0)
            n_lines = max(1, round(total / h))
            t.configure(height=max(2, min(n_lines, MAX_LINES)))
            if n_lines > MAX_LINES and not getattr(self, "_sb", None):
                self._sb = tk.Scrollbar(t.master, command=t.yview)
                t.configure(yscrollcommand=self._sb.set)
                self._sb.pack(side="right", fill="y", before=t)
        else:
            t.pack_forget()
        t.configure(state="disabled")
        if ruby:
            self._draw_ruby(ruby, labelled)
        if source:
            self._draw_source(source)
        self._reposition()

    def _draw_source(self, source: str) -> None:
        """The original (untranslated) text, small, under the result."""
        family = self._font.actual("family")
        if len(source) > MAX_SOURCE_CHARS:
            source = source[:MAX_SOURCE_CHARS] + "…"
        frame = tk.Frame(self._body, bg="#ffffff")
        frame.pack(fill="x", pady=(8, 0))
        self._source_frame = frame
        tk.Label(frame, text="Original", bg="#ffffff", fg="#888888", font=(family, 9)).pack(anchor="w")
        tk.Label(frame, text=source, bg="#ffffff", fg="#444444", font=(family, 10), justify="left",
                 anchor="w", wraplength=self._font.measure("0") * 48).pack(fill="x")
        self._make_draggable(frame)

    def _draw_ruby(self, segments, labelled: bool) -> None:
        """Karaoke style: kanji with its hiragana reading in a smaller font above it."""
        family = self._font.actual("family")
        big = self._font
        small = tkfont.Font(family=family, size=7)
        self._small = small  # keep a reference
        max_w = big.measure("0") * 48
        base_h, ruby_h = big.metrics("linespace"), small.metrics("linespace")
        placed, total = layout_ruby(segments, big.measure, small.measure, max_w, base_h, ruby_h)
        frame = tk.Frame(self._body, bg="#ffffff")
        frame.pack(fill="x", pady=(6 if labelled else 0, 0))
        self._ruby_frame = frame
        if labelled:
            tk.Label(frame, text="Hiragana", bg="#ffffff", fg="#888888",
                     font=(family, 9)).pack(anchor="w")
        view_h = min(total, MAX_LINES * (base_h + ruby_h + 4))
        c = tk.Canvas(frame, width=max_w, height=view_h, bg="#ffffff", highlightthickness=0,
                      scrollregion=(0, 0, max_w, total))
        c.pack(fill="x")
        for bx, rx, by, text, reading in placed:
            if reading:
                c.create_text(rx, by - ruby_h, text=reading, font=small, fill="#555555", anchor="nw")
            c.create_text(bx, by, text=text, font=big, fill="#1a1a1a", anchor="nw")
        self._make_draggable(c)
        if total > view_h:
            c.bind("<MouseWheel>", lambda e: c.yview_scroll(-1 if e.delta > 0 else 1, "units"))

    def _select_all(self, _e):
        self.text.tag_add("sel", "1.0", "end-1c")
        return "break"

    def _copy(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self._result)

    # --- placement / focus ----------------------------------------------
    def _reposition(self) -> None:
        w = self.win
        w.update_idletasks()
        size = (w.winfo_reqwidth(), w.winfo_reqheight())
        if self._user_pos:  # the user moved it: keep its place when the content changes
            x, y = self._user_pos
        else:
            x, y = place(self._cursor, size, work_area_at(*self._cursor))
        w.geometry(f"{size[0]}x{size[1]}{x:+d}{y:+d}")  # explicit sign: negative = left/above primary

    # --- dragging --------------------------------------------------------
    def _make_draggable(self, widget) -> None:
        """Drag the popup by this widget (not used on the selectable text)."""
        widget.bind("<ButtonPress-1>", self._drag_start, add="+")
        widget.bind("<B1-Motion>", self._drag_move, add="+")
        try:
            widget.configure(cursor="fleur")
        except tk.TclError:
            pass

    def _drag_start(self, e) -> None:
        if self.win is not None:
            self._drag = (e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())

    def _drag_move(self, e) -> None:
        if self.win is None or self._drag is None:
            return
        self._user_pos = clamp_drag(e.x_root - self._drag[0], e.y_root - self._drag[1],
                                    (self.win.winfo_width(), self.win.winfo_height()), virtual_screen())
        self._pinned = True
        self.win.geometry(f"{self._user_pos[0]:+d}{self._user_pos[1]:+d}")

    def _grab_focus(self) -> None:
        if self.win is not None:
            try:
                self.win.focus_force()
                self.text.focus_set()
            except tk.TclError:
                pass

    def _focus_in(self, _e) -> None:
        self._had_focus = True

    def _focus_out(self, _e) -> None:
        # Click elsewhere closes it, but only once we actually had focus.
        if self._had_focus and self.win is not None and not self._pinned:
            self.win.after(80, self._close_if_unfocused)

    def _close_if_unfocused(self) -> None:
        if self.win is not None and self.root.focus_displayof() is None:
            self.close()

    def _check_focus(self) -> None:
        if self.win is not None and not self._had_focus and self.on_focus_denied:
            self.on_focus_denied()
