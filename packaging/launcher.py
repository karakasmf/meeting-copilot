"""Paketli sürümün giriş noktası (PyInstaller bunu MeetingCopilot.exe yapar)."""

import sys

from app.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
