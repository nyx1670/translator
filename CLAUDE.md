# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Windows hotkey app: highlight text in any app, press a hotkey, get a translation popup (English and Japanese both ways).

- Run: `python -m translator` (inside `.venv`), or the built app `dist\Translator\Translator.exe` (desktop shortcut; quit from the tray icon's right-click menu)
- Build the exe: `.venv\Scripts\Activate.ps1; pip install -r requirements-build.txt; .\build.ps1` (PyInstaller, `translator.spec`, one folder, no console). Rebuild after every code change: the exe is a snapshot.
- Install: `pip install -r requirements.txt`
- Test: `pytest` (unit tests only). `pytest -m gui` injects real key presses and opens windows. `pytest -m live` calls the real translation endpoint.
- Hotkeys are set in `%APPDATA%\translator\config.json`. Defaults: Ctrl+Alt+T to English, Ctrl+Alt+J to Japanese, Ctrl+Alt+Shift+T / Ctrl+Alt+Shift+J drag a box on screen (OCR, then translate to English / to Japanese).

## Layout

- `translator/model.py` is the only place that calls the model provider. Keep it that way so the provider can be swapped.
- `capture.py` copies the selection (Ctrl+Insert) and restores the clipboard. `hotkeys.py` runs RegisterHotKey on its own thread. `popup.py` is the Tk popup. `tray.py` is the tray icon + Quit menu (own thread, ctypes), `snip.py` is the drag-a-box overlay, `screen.py` grabs pixels (GDI), `ocr.py` reads them with Windows built-in OCR (ja + en-US language packs), `reading.py` adds hiragana. `__main__.py` wires them: only the Tk thread touches widgets.
- Never log or save the user's text or screenshots (memory only), and never let either into an exception message.
- GUI tests share one Tk root (`tests/conftest.py`); creating several `Tk()` in one process breaks Tk on this install.

## Environment

- Python 3.11.5 virtualenv at `.venv/`, created from Anaconda. Dependencies come from `requirements.txt`.
  - Activate (PowerShell): `.venv\Scripts\Activate.ps1`
  - Activate (Git Bash): `source .venv/Scripts/activate`
- Translation uses Google Translate's unofficial web endpoint (no key, no register control; may break or be rate-limited). `.env` is no longer used; never print or commit its values if present.
- `.gitignore` excludes `.env`, `.venv/`, `__pycache__/`, and `*.log`.
