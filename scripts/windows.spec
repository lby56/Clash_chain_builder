# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH).parent
entries = ["desktop_entry", "console_entry"]
a = Analysis(
    [str(root / "scripts" / (name + ".py")) for name in entries],
    pathex=[str(root)], excludes=["PySide6.QtTest", "pytest", "tkinter"],
)
pyz = PYZ(a.pure)
# Each launcher needs the same PyInstaller runtime hooks, but only its own entry.
hooks = [item for item in a.scripts if item[0] not in entries]


def launcher(entry, name, console):
    scripts = [item for item in a.scripts if item[0] == entry]
    assert len(scripts) == 1, a.scripts
    return EXE(pyz, hooks + scripts, [], exclude_binaries=True, name=name,
               console=console, upx=False, strip=False)


gui = launcher("desktop_entry", "ClashChainBuilder", False)
cli = launcher("console_entry", "chain-builder", True)
bundle = COLLECT(gui, cli, a.binaries, a.datas, strip=False, upx=False, name="ClashChainBuilder")
