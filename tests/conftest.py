import pytest


@pytest.fixture(scope="session")
def tk_root():
    """One Tk interpreter for the whole run. Creating and destroying several Tk()
    instances in one process makes Tk fail to find its scripts on this install."""
    import tkinter as tk

    from translator import popup

    popup.init_dpi()
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()
