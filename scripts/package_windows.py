"""Build a Windows x64 ZIP without a Python interpreter or vendored packages.

Run from a clean Windows checkout with an installed Python, uv, Git and the
.NET Framework 4 compiler: python scripts/package_windows.py
"""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from chain_builder import __version__


def prepare_launchers(stage: Path) -> None:
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    (stage / "scripts").mkdir()
    for gui, exe in ((True, "ClashChainBuilder.exe"), (False, "chain-builder.exe")):
        subprocess.run([
            str(csc), "/nologo", "/platform:x64", "/optimize+", "/codepage:65001",
            "/target:winexe" if gui else "/target:exe", "/define:DESKTOP" if gui else "/define:CLI",
            "/reference:System.Windows.Forms.dll", f"/out:{stage / exe}", str(ROOT / "scripts/windows_launcher.cs"),
        ], cwd=ROOT, check=True)
        # Keep the lockfile hashes for pip and uv, without bundling wheels or Python.
        requirements = stage / "scripts" / ("gui.txt" if gui else "cli.txt")
        subprocess.run([
            "uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-python-downloads",
            "--no-header", "--no-annotate", "--output-file", str(requirements),
            *(["--extra", "gui", "--prune", "keyring"] if gui else []),
        ], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)


def package():
    name = f"ClashChainBuilder-v{__version__}-windows-x64"
    out = ROOT / "dist" / (name + ".zip")
    out.parent.mkdir(exist_ok=True)
    paths = subprocess.check_output([
        "git", "ls-files", "-z", "--", "chain_builder/*.py", "config/*.yaml", "config/*.md",
        "README.md", "LICENSE", "img/desktop.png", "img/file-manager.png", "img/platforms.png",
    ], cwd=ROOT).decode().rstrip("\0").split("\0")
    paths.append("scripts/launch_windows.py")
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)
        prepare_launchers(stage)
        note = f"""Clash Chain Builder v{__version__}  |  Windows x64 轻量版
完整解压到可写目录。此包不含 Python 解释器，建议使用本机 64 位 Python 3.12。
双击 ClashChainBuilder.exe 打开桌面界面。请保留 chain_builder、config 和 scripts。
首次运行时，如果缺少依赖，会用 uv 或 pip 将依赖安装到当前目录的 .packages。
命令行示例  .\\chain-builder.exe gui --hop1-count 3
默认分流中有十类海外平台走固定落地。微软服务包括商店、Windows 和 Office 更新，下载将消耗落地流量。
点「平台分流」调整类别。保留旧版分流可使用  .\\chain-builder.exe gui --platforms none
开启手机导出  .\\chain-builder.exe gui --also-android --also-ios
也可在窗口左下方勾选 Android 或 iOS 小火箭，或在右上方选择单独生成手机配置。
手机文件含明文凭据。小火箭请用配置模式，逐条核对落地的「代理通过」，详见 README.md。
需要另装 Clash Verge / Mihomo 或 Clash Premium 才能测速、验证。
原便携版用户请解压到新目录，无需复制旧版的 _internal 目录。
https://github.com/lby56/Clash_chain_builder/releases/tag/v{__version__}
"""
        files = {item: ROOT / item for item in paths}
        for item in ["ClashChainBuilder.exe", "chain-builder.exe", "scripts/cli.txt", "scripts/gui.txt"]:
            files[item] = stage / item
        archive = stage / out.name
        with ZipFile(archive, "w", compression=ZIP_DEFLATED, compresslevel=9) as z:
            z.writestr(name + "/使用说明.txt", note.encode("utf-8-sig"))
            for rel, path in sorted(files.items()):
                if (not path.is_file() or path.is_symlink() or ".." in Path(rel).parts
                        or (path.suffix == ".yaml" and not rel.startswith("config/"))):
                    raise ValueError("Unexpected content: " + rel)
                z.write(path, name + "/" + rel)
        with ZipFile(archive) as z:
            assert z.testzip() is None
            assert name + "/chain_builder/plugins/builtin/full_chain.py" in z.namelist()
            assert name + "/config/presets/default.yaml" in z.namelist()
            assert name + "/chain_builder/mobile.py" in z.namelist()
            assert name + "/img/platforms.png" in z.namelist()
            assert all(name + "/config/packs/" + f.name in z.namelist()
                       for f in (ROOT / "config/packs").glob("platform-*.yaml"))
            assert not any(p.lower().endswith((".pyd", ".dll", ".whl", ".pyc", "/python.exe", "/pythonw.exe"))
                           or "/_internal/" in p for p in z.namelist())
        digest = sha256(archive.read_bytes()).hexdigest()
        archive.replace(out)
        out.with_suffix(".zip.sha256").write_text(f"{digest}  {out.name}\n", encoding="ascii")
        print(out, out.stat().st_size, digest)


if __name__ == "__main__":
    package()
