import ctypes

import pytest

from translator import capture


def test_input_struct_size():
    assert ctypes.sizeof(capture.INPUT) == (40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)


class FakeApi:
    def __init__(self, copies=True, text="hello", mods_down_for=0, someone_copies_after=False,
                 text_after_reads=0):
        self.n_seq, self.copies, self.text = 1, copies, text
        self.mods_left = mods_down_for
        self.someone = someone_copies_after
        self.restored = None
        self.sent = False
        self.blocked = False
        self.reads_left = text_after_reads  # reads that see an empty clipboard first (Acrobat)

    def sleep(self, s):
        if self.someone and self.sent:
            self.n_seq += 1  # another app copies during our restore window

    def modifiers_down(self):
        if self.mods_left > 0:
            self.mods_left -= 1
            return True
        return False

    def snapshot(self):
        return [(13, b"old")]

    def seq(self):
        return self.n_seq

    def send_copy(self):
        if self.blocked:
            raise OSError("blocked")
        self.sent = True
        if self.copies:
            self.n_seq += 1

    def read_text(self):
        if self.reads_left > 0:
            self.reads_left -= 1
            return None
        return self.text

    def restore(self, snap):
        self.restored = snap


def test_returns_text_and_restores():
    api = FakeApi()
    assert capture.capture_selection(api) == "hello"
    assert api.restored == [(13, b"old")]


def test_nothing_selected_returns_none_and_leaves_clipboard():
    api = FakeApi(copies=False)
    assert capture.capture_selection(api) is None
    assert api.restored is None


def test_waits_for_modifiers():
    assert capture.capture_selection(FakeApi(mods_down_for=5)) == "hello"


def test_modifiers_never_released():
    api = FakeApi(mods_down_for=10**6)
    with pytest.raises(capture.CaptureError):
        capture.capture_selection(api, release_timeout=0.1)
    assert not api.sent


def test_blank_selection_is_none():
    assert capture.capture_selection(FakeApi(text="  \n")) is None


def test_blocked_sendinput():
    api = FakeApi()
    api.blocked = True
    with pytest.raises(capture.CaptureError):
        capture.capture_selection(api)


def test_no_restore_if_someone_else_copied():
    api = FakeApi(someone_copies_after=True)
    assert capture.capture_selection(api) == "hello"
    assert api.restored is None


def test_text_that_arrives_after_the_sequence_number_changes():
    """Acrobat bumps the clipboard sequence number first and sets the text later."""
    api = FakeApi(text_after_reads=5)
    assert capture.capture_selection(api) == "hello"
    assert api.restored == [(13, b"old")]


def test_text_that_never_arrives_gives_none():
    api = FakeApi(text_after_reads=10**6)
    assert capture.capture_selection(api, text_timeout=0.1) is None
