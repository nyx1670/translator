from translator import reading

# Written with escapes so the file's encoding can't matter.
KINYOUBI = "金曜日"            # 金曜日
KINYOUBI_R = "きんようび"  # きんようび


def test_no_kanji_is_unchanged():
    assert reading.annotate("Hello world") == "Hello world"
    assert reading.annotate("タワーです") == "タワーです"
    assert not reading.has_kanji("ひらがな")


def test_kanji_word_gets_reading():
    out = reading.annotate(KINYOUBI + "まで")
    assert out == f"{KINYOUBI}({KINYOUBI_R})まで"


def test_okurigana_stays_outside_brackets():
    out = reading.annotate("食べる")  # 食べる
    assert out == "食(た)べる"


def test_mixed_text_and_newlines_keep_every_line():
    text = "Hello 会議\n来週の会議"  # Hello 会議 / 来週の会議
    out = reading.annotate(text).split("\n")
    assert len(out) == 2
    assert out[0] == "Hello 会議(かいぎ)"
    assert out[1].count("会議") == 1  # no duplicated words (pykakasi newline bug)
    assert "らいしゅう" in out[1]  # らいしゅう
