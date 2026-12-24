"""Windowless entry point for NoSynth (runs via pythonw.exe with no console)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure the project root is importable regardless of launch working directory
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ensure Windows taskbar groups this app under its own icon rather than pythonw
if sys.platform == "win32":
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NoSynth.GUI.Wrapper")
    except Exception:
        pass

from nosynth.ui import main

if __name__ == "__main__":
    raise SystemExit(main())
