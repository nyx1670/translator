"""User settings: hotkeys and Japanese register. Never holds user text."""
import json
import os
from dataclasses import dataclass
from pathlib import Path

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8

_MODIFIERS = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}

JA_REGISTERS = ("business", "teineigo", "keigo")

DEFAULTS = {
    "hotkey_to_en": "ctrl+alt+t",
    "hotkey_to_ja": "ctrl+alt+j",
    "hotkey_screen_to_en": "ctrl+alt+shift+t",
    "hotkey_screen_to_ja": "ctrl+alt+shift+j",
    "ja_register": "business",
}


class ConfigError(ValueError):
    pass


def _key_to_vk(key: str) -> int:
    if len(key) == 1 and key.isalnum() and key.isascii():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        return 0x70 + int(key[1:]) - 1
    raise ConfigError(f"unsupported key {key!r} (use a letter, digit or F1-F12)")


def parse_hotkey(combo: str) -> tuple[int, int]:
    """'ctrl+alt+t' -> (modifiers, virtual-key code)."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if len(parts) < 2:
        raise ConfigError(f"hotkey {combo!r} needs at least one modifier and a key")
    *mods, key = parts
    modifiers = 0
    for m in mods:
        if m not in _MODIFIERS:
            raise ConfigError(f"unknown modifier {m!r} in hotkey {combo!r}")
        modifiers |= _MODIFIERS[m]
    return modifiers, _key_to_vk(key)


@dataclass(frozen=True)
class Config:
    hotkey_to_en: str
    hotkey_to_ja: str
    hotkey_screen_to_en: str
    hotkey_screen_to_ja: str
    ja_register: str


def default_path() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "translator" / "config.json"


def load(path: Path | None = None) -> Config:
    path = path or default_path()
    values = dict(DEFAULTS)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ConfigError(f"{path} is not valid JSON: {e.msg}") from None
        if not isinstance(data, dict):
            raise ConfigError(f"{path} must contain a JSON object")
        unknown = set(data) - set(DEFAULTS)
        if unknown:
            raise ConfigError(f"unknown setting(s): {', '.join(sorted(unknown))}")
        values.update(data)
    cfg = Config(**values)
    parsed = [parse_hotkey(h) for h in (cfg.hotkey_to_en, cfg.hotkey_to_ja,
                                      cfg.hotkey_screen_to_en, cfg.hotkey_screen_to_ja)]
    if len(set(parsed)) != len(parsed):
        raise ConfigError("the hotkeys must all differ")
    if cfg.ja_register not in JA_REGISTERS:
        raise ConfigError(f"ja_register must be one of {', '.join(JA_REGISTERS)}")
    return cfg
