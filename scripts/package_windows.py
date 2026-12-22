"""Package a clean PyInstaller output tree and tracked resources, never the workspace.

Run inside the dedicated Windows build environment after scripts/windows.spec.
"""
from __future__ import annotations

from hashlib import sha256
from importlib import metadata
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chain_builder import __version__


def make_zip(stage: Path):
    version = "v" + __version__
    name = f"ClashChainBuilder-{version}-windows-x64"
    out = ROOT / "dist" / (name + ".zip")
    out.parent.mkdir(exist_ok=True)
    if not (stage / "_internal").is_dir():
        raise ValueError("Pass a fresh PyInstaller output directory containing _internal")
    files = {p.relative_to(stage).as_posix(): p for p in (stage / "_internal").rglob("*") if p.is_file()}
    for exe in ("ClashChainBuilder.exe", "chain-builder.exe"):
        files[exe] = stage / exe
    resources = subprocess.check_output(
        ["git", "ls-files", "-z", "--", "config", "README.md", "LICENSE", "img/desktop.png", "img/file-manager.png"],
        cwd=ROOT,
    ).decode().strip("\0").split("\0")
    for relative in resources:
        if Path(relative).suffix in (".yaml", ".yml", ".md", ".png") or relative == "LICENSE":
            files[relative] = ROOT / relative
    files["licenses/Python.txt"] = Path(sys.base_prefix) / "LICENSE.txt"
    for dist in metadata.distributions():
        for entry in dist.files or []:
            if len(entry.parts) >= 2 and entry.parts[0].endswith(".dist-info") and (
                entry.parts[1] == "licenses" or entry.name.lower().startswith(("license", "copying"))
            ):
                files[f"licenses/{dist.name}/{entry.name}"] = Path(dist.locate_file(entry))
    for label in ["lgpl-3.0", "gpl-3.0"]:
        license_file = ROOT / ".cache" / (label + ".txt")
        if not license_file.exists():
            url = f"https://raw.githubusercontent.com/qt/qtbase/dev/LICENSES/{label.upper()}-only.txt"
            r = requests.get(url, timeout=25)
            r.raise_for_status()
            license_file.parent.mkdir(exist_ok=True)
            license_file.write_bytes(r.content)
        if b"GENERAL PUBLIC LICENSE" not in license_file.read_bytes()[:200]:
            raise ValueError("Unexpected license data")
        files["licenses/" + license_file.name] = license_file

    qt = metadata.version("PySide6-Essentials")
    notice = f"""Clash Chain Builder {version}  |  Windows x64
完整解压后双击 ClashChainBuilder.exe，保留 _internal 和 config 目录。
命令行示例  .\\chain-builder.exe gui --hop1-count 3
生成配置默认仅 IPv4。导入 Clash Verge 后使用规则模式，检查最终 DNS、IPv6 和 TUN 设置。
本程序不会修改网卡。未进入 Clash 的系统流量不受配置保护。
需另装 Clash Verge / Mihomo 或 Clash Premium 才能测速、验证。请勿分享生成的 YAML。
https://github.com/lby56/Clash_chain_builder/releases/tag/{version}

Python, Qt / PySide6 and other runtime components retain their respective licenses.
Qt, Shiboken6 and PySide6 {qt} are dynamically linked under LGPLv3. See licenses/.
The shared libraries under _internal can be replaced with compatible modified versions.
Qt sources and build information https://download.qt.io/archive/qt/{qt.rsplit('.',1)[0]}/{qt}/
Qt for Python sources https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-{qt}-src/
"""
    with ZipFile(out, "w", compression=ZIP_DEFLATED, compresslevel=7) as z:
        z.writestr(name + "/使用说明.txt", notice.encode("utf-8-sig"))
        for relative, path in sorted(files.items()):
            if (not path.is_file() or path.is_symlink() or ".." in Path(relative).parts
                    or (path.suffix.lower() in (".yaml", ".yml") and not relative.startswith("config/"))
                    or path.name.lower() == "subscriptions.bin"):
                raise ValueError(f"Unexpected content: {relative}")
            z.write(path, name + "/" + relative)
    with ZipFile(out) as z:
        assert z.testzip() is None
    digest = sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".zip.sha256").write_text(f"{digest}  {out.name}\n", encoding="ascii")
    print(out, out.stat().st_size, digest)


if __name__ == "__main__":
    make_zip(Path(sys.argv[1]).resolve())
