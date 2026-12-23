"""Browse local YAML and CONF profiles without reading their credentials into a file index."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re

from PySide6.QtCore import QFile, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .desktop_files import Editor
from .desktop_style import icon
from .output_files import save_output


class FileManager(QDialog):
    def __init__(self, parent, folder: Path, current: Path | None):
        super().__init__(parent)
        self.folder = folder
        self.home = folder
        self.current = current
        self.setWindowTitle("文件管理")
        self.resize(864, 548)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 20)
        box.setSpacing(14)
        heading = QHBoxLayout()
        box.addLayout(heading)
        title = QLabel("配置文件")
        title.setObjectName("heading")
        heading.addWidget(title)
        self.count = QLabel()
        self.count.setObjectName("badge")
        heading.addWidget(self.count)
        heading.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名")
        self.search.setMinimumWidth(194)
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        heading.addWidget(self.search)
        self.add_action(heading, "刷新", self.refresh)
        self.add_action(heading, "打开目录", self.show_folder)
        folders = QHBoxLayout()
        box.addLayout(folders)
        self.location = QLabel()
        self.location.setObjectName("field")
        self.location.setTextFormat(Qt.PlainText)
        self.location.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.location.setWordWrap(True)
        folders.addWidget(self.location, 1)
        self.add_action(folders, "选择目录", self.choose_folder, "link")
        self.add_action(folders, "回到输出目录", lambda: self.change_folder(self.home), "link")

        table = self.table = QTableWidget(0, 3)
        table.setHorizontalHeaderLabels(["文件名", "修改时间", "大小"])
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(42)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.setColumnWidth(1, 185)
        table.setColumnWidth(2, 110)
        table.setShowGrid(False)
        table.setStyleSheet("QTableWidget::item:selected { background:#dff4ee; color:#006957; }")
        table.itemSelectionChanged.connect(self.update_actions)
        table.cellDoubleClicked.connect(self.edit)
        box.addWidget(table, 1)
        self.note = QLabel()
        self.note.setTextFormat(Qt.PlainText)
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        tools = QHBoxLayout()
        box.addLayout(tools)
        self.actions = [
            self.add_action(tools, "编辑文件", self.edit, "minor"),
            self.add_action(tools, "创建副本", self.duplicate),
            self.add_action(tools, "重命名", self.rename),
            self.add_action(tools, "移到回收站", self.trash),
        ]
        tools.addStretch()
        self.actions.append(self.add_action(tools, "导入 Clash Verge", self.send, "primary"))
        self.search.textChanged.connect(lambda: self.refresh())
        QShortcut(QKeySequence("F5"), self).activated.connect(self.refresh)
        QShortcut(QKeySequence("F2"), self).activated.connect(self.rename)
        self.refresh(current)

    @staticmethod
    def add_action(layout, text, slot, role=""):
        button = QPushButton(text)
        button.setObjectName(role)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: slot())
        layout.addWidget(button)
        return button

    def selected(self):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            return self.folder / self.table.item(rows[0].row(), 0).text()
        return None

    def update_actions(self):
        enabled = self.selected() is not None
        for button in self.actions:
            button.setEnabled(enabled)
        if enabled and self.selected().suffix.lower() == ".conf":
            self.actions[-1].setEnabled(False)

    def refresh(self, prefer=None):
        prefer = prefer or self.selected()
        self.location.setText(str(self.folder))
        query = self.search.text().strip().casefold()
        rows = []
        error = None
        try:
            if self.folder.exists():
                for path in self.folder.iterdir():
                    if path.suffix.lower() not in {".yml", ".yaml", ".conf"} or query not in path.name.casefold():
                        continue
                    if path.is_symlink() or not path.is_file():
                        continue
                    info = path.stat()
                    rows.append((info.st_mtime, path, info.st_size))
        except OSError:
            error = "部分文件无法读取，请检查权限后刷新。"
        rows.sort(key=lambda item: item[0], reverse=True)
        self.count.setText(f"{len(rows)} 个")
        self.table.blockSignals(True)
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        selected = 0
        for row, (stamp, path, size) in enumerate(rows):
            if path == prefer:
                selected = row
            size_text = f"{size} B" if size < 1024 else f"{size / 1024:.1f} KB"
            values = (path.name, datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S"), size_text)
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setIcon(icon("file", "#00796d"))
                    item.setToolTip(path.name)
                else:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        if rows:
            self.table.selectRow(selected)
            self.table.scrollToItem(self.table.item(selected, 0))
        self.update_actions()
        message = "双击可编辑。生成、复制或另存为时自动编号，原文件保留。"
        if not rows:
            message = "没有匹配的配置，请更换关键词。" if query else "此目录中暂无 YAML 或 CONF 配置。"
        self.note.setText(error or message)

    def change_folder(self, path):
        self.folder = Path(path)
        self.search.clear()
        self.refresh(self.current)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择配置目录", str(self.folder))
        if folder:
            self.change_folder(folder)

    def show_folder(self):
        try:
            self.folder.mkdir(exist_ok=True, parents=True)
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder))):
                return
        except OSError:
            pass
        self.note.setText("打开目录失败，请检查路径和权限。")

    def selected_file(self):
        path = self.selected()
        if path and path.is_file() and not path.is_symlink():
            return path
        self.refresh()
        self.note.setText("请选择存在的本地配置文件。")
        return None

    def edit(self):
        path = self.selected_file()
        if not path:
            return
        editor = Editor(self, self.folder, path)
        send = editor.exec()
        if editor.saved:
            self.current = editor.saved
            self.change_folder(editor.saved.parent)
            if send:
                self.accept()

    def duplicate(self):
        path = self.selected_file()
        if path:
            try:
                copy = save_output(path, path.read_bytes())
            except OSError:
                self.note.setText("无法复制，请检查文件和目录权限。")
                return
            self.search.clear()
            self.refresh(copy)
            self.note.setText(f"已创建副本  {copy.name}")

    def rename(self):
        path = self.selected_file()
        if not path:
            return
        name, ok = QInputDialog.getText(self, "重命名", "输入文件名", text=path.stem)
        if not ok:
            return
        name = name.strip()
        if not name or name in {".", ".."} or re.search(r'[\\/:*?"<>|\x00-\x1f]', name):
            self.note.setText("请输入有效文件名，不要包含路径。")
            return
        if not name.lower().endswith((".yaml", ".yml", ".conf")):
            name += path.suffix
        if (path.suffix.lower() == ".conf") != name.lower().endswith(".conf"):
            self.note.setText("重命名不能转换 YAML / CONF 格式，请在主界面选择对应客户端生成。")
            return
        target = path.with_name(name)
        if name == path.name:
            return
        if target.exists() or target.is_symlink():
            self.note.setText("已存在同名文件，请换一个名称。原文件保留。")
            return
        if not QFile(str(path)).rename(str(target)):
            self.note.setText("重命名失败，请检查名称和目录权限。")
            return
        if self.current == path:
            self.current = target
        self.search.clear()
        self.refresh(target)
        self.note.setText(f"已重命名为  {target.name}")

    def trash(self):
        path = self.selected_file()
        if not path or QMessageBox.question(
            self, "移到回收站", f"将以下本地文件移到回收站？\n{path}",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        if not QFile(str(path)).moveToTrash():
            self.note.setText("无法移到回收站，文件已保留。")
            return
        if self.current == path:
            self.current = None
        self.refresh()
        self.note.setText(f"已移到回收站  {path.name}")

    def send(self):
        path = self.selected_file()
        if path and path.suffix.lower() != ".conf":
            self.current = path
            self.accept()
