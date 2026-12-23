"""Clash/Mihomo two-hop chain proxy builder."""

from pathlib import Path
import sys

PROJECT_ROOT = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parent.parent)

__version__ = "0.1.0-dev.2"
