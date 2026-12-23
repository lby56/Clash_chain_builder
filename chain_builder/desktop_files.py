"""Local editor and encrypted named subscription list for the desktop client."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, Qt
from PySide6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)
import yaml

from . import local_store, mobile
from .output_files import save_output
from .desktop_style import Choice


def write_yaml(parent, path, text, *, confirm=True):
    if confirm and path.exists():
        result = QMessageBox.question(parent, "确认覆盖", f"已存在同名文件，是否覆盖？\n{path}",
                                      QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if result != QMessageBox.Yes:
            return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        target = QSaveFile(str(path))
        data = text.encode("utf-8")
        if not target.open(QIODevice.WriteOnly) or target.write(data) != len(data) or not target.commit():
            raise OSError
    except OSError:
        QMessageBox.warning(parent, "保存失败", "无法写入文件，请检查文件权限或更换目录。")
        return False
    return True


class Editor(QDialog):
    def __init__(self, parent, folder, path=None):
        super().__init__(parent)
        self.folder = folder
        self.path = None
        self.original = None
        self.saved = None
        self.setWindowTitle("编辑配置 · YAML / CONF")
        self.resize(850, 640)
        box = QVBoxLayout(self)
        self.filename = QLabel("可打开 YAML 或小火箭 CONF，也可直接输入内容后另存。")
        self.filename.setTextFormat(Qt.PlainText)
        self.filename.setWordWrap(True)
        box.addWidget(self.filename)
        self.text = QPlainTextEdit()
        self.text.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.text.setStyleSheet("background:white; border:1px solid #cdd9e4; padding:8px; border-radius:7px")
        box.addWidget(self.text)
        self.info = QLabel("文件可能包含凭据，编辑后请保存并重新导入对应客户端。")
        box.addWidget(self.info)
        tools = QHBoxLayout()
        box.addLayout(tools)
        for title, slot, shortcut in (
            ("打开", self.browse, "Ctrl+O"), ("检查语法", self.check, "Ctrl+Return"),
            ("另存为", lambda: self.save(True), "Ctrl+Shift+S"), ("保存", self.save, "Ctrl+S"),
            ("保存并导入 Verge", self.send, None),
        ):
            b = QPushButton(title)
            b.clicked.connect(slot)
            tools.addWidget(b)
            if slot == self.send:
                self.import_button = b
            if shortcut:
                b.setToolTip(shortcut)
                QShortcut(QKeySequence(shortcut), self).activated.connect(slot)
        if path:
            self.open(path)

    def discard(self):
        return not self.text.document().isModified() or QMessageBox.question(
            self, "未保存的修改", "放弃本次未保存的修改？", QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No) == QMessageBox.Yes

    def reject(self):
        if self.discard():
            super().reject()

    def is_conf(self):
        return self.path is not None and self.path.suffix.lower() == ".conf"

    def browse(self):
        if self.discard():
            path, _ = QFileDialog.getOpenFileName(self, "打开配置", str(self.folder), "配置 (*.yaml *.yml *.conf)")
            if path:
                self.open(Path(path))

    def open(self, path):
        try:
            raw = path.read_bytes()
            self.text.setPlainText(raw.decode("utf-8-sig"))
        except (OSError, UnicodeError):
            QMessageBox.warning(self, "打开失败", "请选择可读取的 UTF-8 配置文件。")
            return
        self.original = raw
        self.path = path
        self.import_button.setEnabled(not self.is_conf())
        self.info.setText(mobile.IOS_NOTE if self.is_conf() else "请勿公开包含凭据的文件。")
        self.filename.setText(str(path))
        self.text.document().setModified(False)

    def check(self):
        if self.is_conf():
            try:
                content = self.text.toPlainText()
                mobile.check_conf(content, generated=content.startswith("# Clash Chain Builder | Shadowrocket"))
            except mobile.MobileError as exc:
                self.info.setText(str(exc))
                return False
            self.info.setText("CONF 基础结构通过。请在小火箭中核对节点、代理通过和规则。")
            return True
        try:
            cfg = yaml.safe_load(self.text.toPlainText())
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            self.info.setText(f"YAML 格式错误，第 {mark.line+1} 行，第 {mark.column+1} 列" if mark else "YAML 格式错误")
            return False
        if not isinstance(cfg, dict) or not cfg:
            self.info.setText("配置为空，或顶层不是 YAML 映射。")
            return False
        self.info.setText("YAML 语法通过。具体协议和规则以客户端内核校验为准。")
        return True

    def save(self, save_as=False):
        if not self.check():
            return False
        path = self.path
        if save_as or path is None:
            name, _ = QFileDialog.getSaveFileName(
                self, "保存配置", str(path or self.folder / "chain.yaml"),
                "Shadowrocket (*.conf)" if self.is_conf() else "YAML (*.yaml *.yml)",
                options=QFileDialog.DontConfirmOverwrite)
            if not name:
                return False
            path = Path(name)
            allowed = {".conf"} if self.is_conf() else {".yaml", ".yml"}
            if path.suffix.lower() not in allowed:
                path = Path(name + (".conf" if self.is_conf() else ".yaml"))
        try:
            changed = path != self.path or not path.exists() or path.read_bytes() != self.original
        except OSError:
            changed = True
        if not save_as and not changed and not self.text.document().isModified():
            self.saved = path
            return True
        text = self.text.toPlainText()
        if save_as or self.path is None:
            try:
                path = save_output(path, text.encode("utf-8"))
            except OSError:
                QMessageBox.warning(self, "保存失败", "无法创建文件，请检查文件权限或更换目录。")
                return False
        elif not write_yaml(self, path, text, confirm=changed):
            return False
        self.path = self.saved = path
        self.original = text.encode()
        self.text.document().setModified(False)
        self.filename.setText(str(path))
        self.info.setText("已保存。")
        return True

    def send(self):
        if not self.is_conf() and self.save():
            self.accept()


class Bookmarks(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("我的订阅")
        self.setMinimumWidth(540)
        self.data = local_store.load()
        self.fields = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 20)
        box.setSpacing(13)
        box.addWidget(QLabel("仅在点击“保存”后写入本机系统加密存储。两个订阅可以分别管理。"))
        for key, title, value in (("airport", "机场订阅", parent.source.text()),
                                  ("exit", "IP 订阅或 SOCKS5 凭证", parent.hop2.text())):
            box.addWidget(QLabel(title))
            names = Choice()
            names.setMinimumWidth(145)
            names.addItem("当前输入")
            names.addItems(list(self.data[key]))
            edit = QLineEdit(value)
            edit.setEchoMode(QLineEdit.Password)
            edit.setPlaceholderText("粘贴链接或选择已保存的记录")
            self.fields[key] = (names, edit)
            line = QHBoxLayout()
            box.addLayout(line)
            line.addWidget(names)
            line.addWidget(edit, 1)
            save = QPushButton("保存")
            remove = QPushButton("删除")
            line.addWidget(save)
            line.addWidget(remove)
            names.currentIndexChanged.connect(
                lambda i, k=key, v=value, n=names, e=edit: e.setText(self.data[k][n.currentText()] if i > 0 else v))
            save.clicked.connect(lambda _, k=key: self.change(k, False))
            remove.clicked.connect(lambda _, k=key: self.change(k, True))
        apply = QPushButton("使用当前选择")
        apply.setObjectName("primary")
        apply.clicked.connect(self.accept)
        box.addWidget(apply)

    def change(self, key, delete):
        names, edit = self.fields[key]
        selected = names.currentText() if names.currentIndex() > 0 else ""
        if delete:
            name = selected
            if not name or QMessageBox.question(self, "删除记录", f"确定删除“{name}”？") != QMessageBox.Yes:
                return
        else:
            if not edit.text().strip():
                QMessageBox.warning(self, "无法保存", "请先输入链接或凭证。")
                return
            name, ok = QInputDialog.getText(self, "保存订阅", "为这条记录取名（不填账号密码）", text=selected)
            name = name.strip()
            if not ok or not name:
                return
            if name in self.data[key] and QMessageBox.question(self, "确认更新", f"更新“{name}”？") != QMessageBox.Yes:
                return
        try:
            data = local_store.load()
            if delete:
                data[key].pop(name, None)
            else:
                data[key][name] = edit.text().strip()
            local_store.save(data)
        except Exception:
            QMessageBox.warning(self, "保存失败", "系统加密存储不可用，没有写入明文文件。")
            return
        self.data = data
        names.blockSignals(True)
        names.clear()
        names.addItem("当前输入")
        names.addItems(list(data[key]))
        names.blockSignals(False)
        if delete:
            edit.clear()
        else:
            names.setCurrentIndex(list(data[key]).index(name) + 1)
