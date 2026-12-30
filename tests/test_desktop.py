"""Exercise actual desktop widgets; optional on CLI-only installations."""
from __future__ import annotations

import os
import time

import pytest
import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMessageBox

from chain_builder import cli, desktop, local_store
from chain_builder.desktop_files import Bookmarks, Editor
from chain_builder.desktop_manager import FileManager


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    instance.setStyleSheet(desktop.STYLE)
    return instance


@pytest.fixture
def window(tmp_path, app):
    nodes = [dict(name=k, type="socks5", server="127.0.0.1", port=1080) for k in "ABC"]
    source = tmp_path / "source.yaml"
    source.write_text(yaml.safe_dump({"proxies": nodes}), encoding="utf-8")
    flags = ["gui", "--url", str(source), "--hop2", "exit.example.org:1080:user:secret",
             "--hop1-count", "2", "--strategy", "url-test", "--no-latency", "--no-verify",
             "--out", str(tmp_path / "export.yaml")]
    w = desktop.Window(cli.apply_mode_flags(cli.build_parser().parse_args(flags)))
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.show()
    app.processEvents()
    yield w
    wait(w)
    w.close()
    w.deleteLater()


def wait(w):
    end = time.monotonic() + 12
    while w.task and time.monotonic() < end:
        QApplication.processEvents()
        QTest.qWait(10)
    assert not w.task, w.status.text()


def test_gui_selection_and_export_match_cli(window, monkeypatch, tmp_path):
    w = window
    assert w.hop2.echoMode() == w.source.echoMode() == QLineEdit.Password
    assert w.strategy.currentData() == "url-test" and not w.verify.isChecked()
    w.load()
    wait(w)
    assert w.chosen == ["A", "B"], w.status.text()
    w.clear()
    for index in (2, 0):
        cell = w.table.visualItemRect(w.table.item(index, 1))
        QTest.mouseClick(w.table.viewport(), Qt.LeftButton, pos=cell.center())
    assert w.chosen == ["C", "A"]
    w.search.setText("B")
    assert w.table.rowCount() == 1
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    w.generate.click()
    wait(w)
    assert w.last_path and w.import_button.isEnabled(), w.status.text()
    assert "未验证" in w.status.text()
    target = tmp_path / "cli.yaml"
    monkeypatch.setattr(cli, "fetch_and_parse", lambda _: {"proxies": w.nodes})
    cli.main(["build", "--url", "stub", "--hop2", w.hop2.text(), "--hop1", "C",
              "--hop1", "A", "--strategy", "url-test", "--no-verify", "--out", str(target)])
    assert yaml.safe_load(w.last_path.read_bytes()) == yaml.safe_load(target.read_bytes())
    w.source.setText("https://example.org/sub")
    assert w.chosen == [] and not w.nodes


def test_timeout_offers_unverified_export(window, monkeypatch):
    w = window
    w.load()
    wait(w)
    w.verify.setChecked(True)
    w.ip.setText("192.0.2.42")
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    monkeypatch.setattr(cli, "verify_fixed_exit", lambda *a, **kw: (_ for _ in ()).throw(cli.ExitUnavailable()))

    def skip():
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            next(b for b in modal.buttons() if "跳过" in b.text()).click()
        elif w.task:
            QTimer.singleShot(10, skip)

    w.generate.click()
    QTimer.singleShot(10, skip)
    wait(w)
    assert w.last_path and w.last_path.exists() and not w.verify.isChecked(), w.status.text()
    assert "未验证" in w.status.text()


def test_editor_never_overwrites_invalid_yaml(window, tmp_path):
    path = tmp_path / "edit.yaml"
    path.write_bytes(b"mode: rule\n")
    editor = Editor(window, tmp_path, path)
    editor.text.setPlainText("rules: [")
    assert not editor.save() and path.read_bytes() == b"mode: rule\n"
    editor.text.setPlainText("mode: global\n")
    editor.text.document().setModified(True)
    assert editor.save()
    assert yaml.safe_load(path.read_bytes())["mode"] == "global"


def test_named_bookmarks(window, monkeypatch):
    data = {"airport": {}, "exit": {}}
    monkeypatch.setattr(local_store, "load", lambda: data)
    monkeypatch.setattr(local_store, "save", lambda updated: data.update(updated))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("primary", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    dialog = Bookmarks(window)
    for kind in data:
        dialog.change(kind, False)
    assert data["exit"]["primary"] == window.hop2.text()
    again = Bookmarks(window)
    names, edit = again.fields["airport"]
    names.setCurrentIndex(1)
    assert edit.text() == window.source.text()
    again.change("airport", True)
    assert not data["airport"] and data["exit"]["primary"]


def test_gui_never_replaces_generated_file(window, monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    w = window
    w.load()
    wait(w)
    w.generate.click()
    wait(w)
    first = w.last_path
    first.write_bytes(b"keep previous edits")
    w.generate.click()
    wait(w)
    assert w.last_path == tmp_path / "export (2).yaml"
    assert w.last_path.exists() and first.read_bytes() == b"keep previous edits"
    assert "保留同名原件" in w.status.text()


def test_file_manager_selection_and_conflicts(window, tmp_path, monkeypatch):
    source = tmp_path / "美国.yaml"
    source.write_bytes(b"mode: rule\n")
    (tmp_path / "other.yml").write_bytes(b"keep me")
    (tmp_path / "other.txt").write_bytes(b"ignore me")
    manager = FileManager(window, tmp_path, source)
    assert manager.selected() == source
    manager.search.setText("美国")
    assert manager.table.rowCount() == 1
    manager.duplicate()
    copy = manager.selected()
    assert copy.name == "美国 (2).yaml"
    assert copy.read_bytes() == source.read_bytes()
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("other.yml", True))
    manager.rename()
    assert "同名" in manager.note.text() and copy.exists()
    assert (tmp_path / "other.yml").read_bytes() == b"keep me"
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("工作", True))
    manager.rename()
    assert manager.selected() == tmp_path / "工作.yaml"
    assert not copy.exists() and source.exists()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    manager.trash()
    assert manager.selected().exists()
    manager.send()
    assert manager.current.name == "工作.yaml" and manager.result() == desktop.QDialog.DialogCode.Accepted


def test_editor_save_as_preserves_existing_file(window, tmp_path, monkeypatch):
    path = tmp_path / "notes.yaml"
    path.write_bytes(b"mode: rule\n")
    editor = Editor(window, tmp_path, path)
    editor.text.setPlainText("mode: global\n")
    monkeypatch.setattr(desktop.QFileDialog, "getSaveFileName", lambda *a, **kw: (str(path), ""))
    assert editor.save(True)
    assert path.read_bytes() == b"mode: rule\n"
    assert editor.saved.name == "notes (2).yaml"
    assert yaml.safe_load(editor.saved.read_bytes())["mode"] == "global"


def test_ipv6_toggle_filters_nodes_and_updates_export(window, monkeypatch):
    w = window
    assert w.disable_ipv6.isChecked()
    w.load()
    wait(w)
    w.all_nodes.append(dict(name="v6", server="2001:db8::8", type="socks5", port=1080))
    w.disable_ipv6.setChecked(False)
    assert w.visible_nodes[-1]["name"] == "v6"
    w.toggle(len(w.visible_nodes) - 1)
    assert "v6" in w.chosen
    w.disable_ipv6.setChecked(True)
    assert "v6" not in w.chosen and len(w.nodes) == 3
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    w.generate.click()
    wait(w)
    cfg = yaml.safe_load(w.last_path.read_bytes())
    assert cfg["ipv6"] is cfg["dns"]["ipv6"] is False
    assert "仅 IPv4" in w.status.text()


def test_mobile_export_and_editor(window, tmp_path, monkeypatch):
    w = window
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")
    w.load()
    wait(w)
    assert not w.android.isChecked() and not w.ios.isChecked()
    w.android.setChecked(True)
    w.ios.setChecked(True)
    assert "3 份" in w.generate.text()
    w.generate.click()
    wait(w)
    assert w.last_path == tmp_path / "export.yaml", w.status.text()
    assert w.import_button.isEnabled()
    assert (tmp_path / "export_android.yaml").is_file()
    path = tmp_path / "export_shadowrocket.conf"
    raw = path.read_text("utf-8")
    assert "CHAIN = url-test,HOP2-01,HOP2-02," in raw
    manager = FileManager(w, tmp_path, path)
    assert manager.selected() == path and not manager.actions[-1].isEnabled()
    editor = Editor(w, tmp_path, path)
    assert not editor.import_button.isEnabled() and editor.check()
    editor.text.setPlainText(raw.replace("chain=HOP1-01", "chain=HOP1-02"))
    assert not editor.save() and path.read_text("utf-8") == raw
    editor.text.setPlainText(raw + "# comment")
    editor.text.document().setModified(True)
    assert editor.save() and path.read_text("utf-8").endswith("# comment")
    w.android.setChecked(False)
    w.client.setCurrentIndex(w.client.findData("shadowrocket"))
    assert w.chosen == ["A", "B"] and w.ios.isHidden()
    assert w.generate.text() == "生成 CONF"
    w.generate.click()
    wait(w)
    assert w.last_path == tmp_path / "export.conf" and not w.import_button.isEnabled()
    assert w.last_path.read_text("utf-8") == raw
    w.client.setCurrentIndex(w.client.findData("android"))
    assert w.chosen == ["A", "B"] and w.android.isHidden()
    assert w.args.out == str(tmp_path / "export.yaml")


def test_platform_picker_drives_export_and_respects_other_presets(window, tmp_path, monkeypatch):
    w = window
    assert w.platform_button.isVisible() and f"{len(w.platform_ids)} / {len(w.platform_ids)}" in w.platform_button.text()
    w.load()
    wait(w)
    monkeypatch.setattr(cli, "validate_config_file", lambda *a, **kw: "ok")

    def select_categories():
        dialog = QApplication.activeModalWidget()
        dialog.choose(False)
        for key in ("messaging", "games", "microsoft"):
            dialog.checks[key].setChecked(True)
        dialog.accept()

    QTimer.singleShot(0, select_categories)
    w.platform_button.click()
    assert f"3 / {len(w.platform_ids)}" in w.platform_button.text()
    assert w.arguments().platforms == "messaging,microsoft,games"
    w.generate.click()
    wait(w)
    cfg = yaml.safe_load((tmp_path / "export.yaml").read_bytes())
    assert "DOMAIN-SUFFIX,discord.com,CHAIN" in cfg["rules"]
    assert "DOMAIN-SUFFIX,steamcontent.com,CHAIN" in cfg["rules"]
    assert "DOMAIN-SUFFIX,login.windows.net,CHAIN" in cfg["rules"]
    assert "DOMAIN-SUFFIX,netflix.com,CHAIN" not in cfg["rules"]
    w.preset.setCurrentIndex(w.preset.findData("full-chain"))
    assert not w.platform_button.isVisible() and w.arguments().platforms is None
    w.preset.setCurrentIndex(w.preset.findData("default"))
    assert w.arguments().platforms == "messaging,microsoft,games"
