"""PyInstaller entry point (the package's __main__ uses relative imports)."""
import sys

from translator.__main__ import run

if __name__ == "__main__":
    sys.exit(run())
