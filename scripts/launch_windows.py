"""Use the installed interpreter. Install missing libraries only into this folder."""
from __future__ import annotations

import hashlib
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def prepare(gui: bool, desktop: bool) -> None:
    if not (3, 9) <= sys.version_info < (3, 15) or sys.maxsize < 2**32:
        raise SystemExit("Install 64-bit Python 3.9-3.14 (recommended: Python 3.12).")
    requires = ROOT / "scripts" / ("gui.txt" if gui else "cli.txt")
    modules = ["yaml", "requests", "rich"]
    if gui:
        modules.append("PySide6")
    digest = hashlib.sha256(requires.read_bytes()).hexdigest()[:12]
    base = ROOT / ".packages" / sys.implementation.cache_tag
    target = base / digest
    if not target.is_dir():
        if all(find_spec(name) for name in modules):
            return
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base) as temp:
            staging = Path(temp) / "packages"
            uv = shutil.which("uv")
            command = ([uv, "pip", "install", "--python", sys.executable, "--no-python-downloads"]
                       if uv else [sys.executable, "-I", "-m", "pip", "install", "--disable-pip-version-check"])
            command += ["--target", str(staging), "--only-binary", ":all:", "--require-hashes",
                        "-r", str(requires)]
            subprocess.run(command, check=True, creationflags=subprocess.CREATE_NEW_CONSOLE if desktop else 0)
            try:
                staging.rename(target)
            except FileExistsError:
                # Another instance completed the same installation first.
                if not target.is_dir():
                    raise
    sys.path.insert(0, str(target))


def run():
    desktop = sys.argv[1] == "desktop"
    args = sys.argv[2:]
    if desktop:
        args.insert(0, "gui")
    prepare("gui" in args or "--gui" in args, desktop)
    sys.path.insert(0, str(ROOT))
    from chain_builder.cli import main
    main(args)


if __name__ == "__main__":
    run()
