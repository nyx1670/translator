import json

import pytest

from translator import config


def test_defaults_when_no_file(tmp_path):
    cfg = config.load(tmp_path / "missing.json")
    assert cfg.hotkey_to_en == "ctrl+alt+t"
    assert cfg.hotkey_to_ja == "ctrl+alt+j"
    assert cfg.hotkey_screen_to_en == "ctrl+alt+shift+t"
    assert cfg.hotkey_screen_to_ja == "ctrl+alt+shift+j"
    assert cfg.ja_register == "business"


def test_override_from_file(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"hotkey_to_en": "ctrl+shift+e", "ja_register": "keigo"}))
    cfg = config.load(p)
    assert cfg.hotkey_to_en == "ctrl+shift+e"
    assert cfg.ja_register == "keigo"
    assert cfg.hotkey_to_ja == "ctrl+alt+j"


def test_parse_hotkey():
    assert config.parse_hotkey("ctrl+alt+t") == (config.MOD_CONTROL | config.MOD_ALT, ord("T"))
    assert config.parse_hotkey("Win+F5") == (config.MOD_WIN, 0x74)


@pytest.mark.parametrize("bad", ["t", "ctrl+", "foo+t", "ctrl+alt+esc", "ctrl+f13"])
def test_invalid_hotkey_raises(bad):
    with pytest.raises(config.ConfigError):
        config.parse_hotkey(bad)


@pytest.mark.parametrize(
    "content",
    ['{"ja_register": "pirate"}', '{"hotkey_to_en": "nope"}', '{"x": 1}', "not json",
     '{"hotkey_to_en": "ctrl+alt+j"}', '{"hotkey_screen_to_en": "ctrl+alt+t"}', '{"hotkey_screen_to_ja": "bad"}',
     '{"hotkey_screen_to_en": "ctrl+alt+shift+j"}', '{"hotkey_screen": "ctrl+alt+s"}'],
)
def test_bad_config_raises(tmp_path, content):
    p = tmp_path / "c.json"
    p.write_text(content)
    with pytest.raises(config.ConfigError):
        config.load(p)
