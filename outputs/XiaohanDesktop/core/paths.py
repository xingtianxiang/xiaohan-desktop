"""Where the program's own files live. In the PyInstaller bundle this is the _internal folder beside the exe.

Modules sit in packages below this folder, so their own __file__ is never the place to look for assets or saves.
"""
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]
ASSETS = APP_DIR/'assets'
CONTENT = APP_DIR/'content'
