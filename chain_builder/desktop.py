"""Optional PySide6 desktop entry point. All network and core work stays off the UI thread."""
from __future__ import annotations

from argparse import Namespace
from copy import copy
from pathlib import Path
import sys

from PySide6.QtCore import QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox, QInputDialog, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import __version__, cli, mobile, ruleset
from . import desktop_jobs as jobs
from .desktop_files import Bookmarks, Editor
from .desktop_manager import FileManager
from .ipv4_only import ipv4_candidates
from .output_files import save_output
from .subscriptions import fetch_exits
from .verge_import import InvalidProfile, deliver
from .desktop_style import Amount, Choice, Route, STYLE, icon
from .tui import filter_proxies


def label(text, role="field"):
    w = QLabel()
    w.setObjectName(role)
    w.setTextFormat(Qt.PlainText)
    w.setText(text)
    return w


def button(text, action, role="", glyph=None):
    w = QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.PointingHandCursor)
    if glyph:
        w.setIcon(icon(glyph, "white" if role == "primary" else "#426277"))
        w.setIconSize(QSize(17, 17))
    w.clicked.connect(action)
    return w


def entry(value, hint, secret=False):
    w = QLineEdit(value or "")
    w.setPlaceholderText(hint)
    w.setMinimumWidth(60)
    if secret:
        w.setEchoMode(QLineEdit.Password)
        toggle = w.addAction(icon("eye"), QLineEdit.TrailingPosition)
        toggle.setToolTip("显示或隐藏内容")

        def reveal():
            masked = w.echoMode() == QLineEdit.Password
            w.setEchoMode(QLineEdit.Normal if masked else QLineEdit.Password)
            toggle.setIcon(icon("hidden" if masked else "eye"))
        toggle.triggered.connect(reveal)
    return w


def combo(options, current):
    w = Choice()
    for key, text in options.items():
        w.addItem(text, key)
    w.setCurrentIndex(max(0, w.findData(current)))
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return w


def number(value, limit=2_147_483_647):
    w = Amount()
    w.setRange(1, limit)
    w.setValue(value)
    return w


def row(*widgets, gap=9):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


def panel(name, horizontal=False):
    widget = QFrame()
    widget.setObjectName(name)
    layout = QHBoxLayout(widget) if horizontal else QVBoxLayout(widget)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    return widget, layout


def field(layout, title, widget):
    block = QVBoxLayout()
    block.setSpacing(6)
    block.addWidget(label(title))
    if isinstance(widget, QWidget):
        widget.setAccessibleName(title)
        block.addWidget(widget)
    else:
        block.addLayout(widget)
    layout.addLayout(block)


class PlatformDialog(QDialog):
    """Choose optional second-hop categories while retaining the base rules."""
    def __init__(self, parent, selected):
        super().__init__(parent)
        self.setWindowTitle("平台分流 · 固定第二跳")
        self.resize(705, min(825, self.screen().availableGeometry().height() - 80))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(label("选择经固定落地访问的平台", "heading"))
        hint = label("下载和更新也会消耗落地流量。同一服务命中多个类别时，只需勾选其中一个。", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body, items = panel("card")
        self.checks = {}
        packs = ruleset.load_all_packs()
        for key in ruleset.platform_ids():
            pack = packs["platform-" + key]
            check = QCheckBox(pack.name)
            check.setChecked(key in selected)
            self.checks[key] = check
            items.addWidget(check)
            desc = label(pack.description, "muted")
            desc.setWordWrap(True)
            desc.setIndent(23)
            items.addWidget(desc)
        items.setSpacing(6)
        items.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        layout.addLayout(row(button("全选", lambda: self.choose(True), "minor"),
                             button("恢复原分流", lambda: self.choose(False), "minor"), None,
                             button("取消", self.reject), button("应用", self.accept, "primary")))

    def choose(self, checked):
        for box in self.checks.values():
            box.setChecked(checked)

    def selection(self):
        return [key for key, box in self.checks.items() if box.isChecked()]


class Options(QDialog):
    """Edit a copy. Cancel leaves the command-line defaults untouched."""
    def __init__(self, parent, args):
        super().__init__(parent)
        self.setWindowTitle("高级设置")
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(label("健康检查与输出", "heading"))
        form = QFormLayout()
        form.setSpacing(11)
        layout.addLayout(form)
        self.interval = number(args.check_interval)
        self.timeout = number(args.check_timeout)
        self.interval.setSuffix(" 秒")
        self.timeout.setSuffix(" 毫秒")
        self.timeout.setEnabled(args.target != "cfw")
        form.addRow("探测间隔 / 超时", row(self.interval, self.timeout))
        self.verify = QCheckBox("逐条验证公网出口，检查第二跳断开时的行为")
        self.verify.setChecked(not args.no_verify)
        self.latency = QCheckBox("加载订阅后自动测速")
        self.latency.setChecked(not args.no_latency)
        form.addRow("出口验证", self.verify)
        form.addRow("节点测速", self.latency)
        self.packs = entry(args.packs, "可选，逗号分隔，优先于主窗口的预设")
        self.match = combo({None: "使用预设", "hop1": "HOP1", "hop2": "CHAIN", "direct": "DIRECT",
                            "reject": "REJECT"}, "hop2" if args.match_default == "chain" else args.match_default)
        form.addRow("自定义规则包", self.packs)
        form.addRow("默认策略", self.match)
        self.rules = entry(args.rules_file, "可选，每行一条带策略的规则")
        form.addRow("附加规则", row(self.rules, button("选择", self.select_rules)))
        if args.target == "cfw":
            self.core = entry(args.cfw_core, "自动定位 Clash Premium")
            self.port = number(args.cfw_dns_port, 65535)
            self.port.setMinimum(1024)
            form.addRow("CFW 内核", row(self.core, button("选择", self.select_core)))
            form.addRow("CFW DNS 端口", self.port)
        self.directory = entry(str(Path(args.out).absolute().parent) if args.out else args.out_dir,
                               str(cli.DEFAULT_OUT_DIR))
        self.filename = entry(Path(args.out).name if args.out else args.name, "留空以出口和属地自动命名")
        form.addRow("保存目录", row(self.directory, button("浏览", self.select_dir)))
        form.addRow("文件名", self.filename)
        layout.addWidget(label("配置含节点和落地凭据。请保存在私人目录中。", "muted"))
        layout.addLayout(row(None, button("取消", self.reject), button("应用设置", self.accept, "primary")))

    def select_dir(self):
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", self.directory.text())
        if path:
            self.directory.setText(path)

    def select_rules(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择附加规则")
        if path:
            self.rules.setText(path)

    def select_core(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 Clash Premium 内核")
        if path:
            self.core.setText(path)

    def apply(self, args):
        args.check_interval = self.interval.value()
        args.check_timeout = self.timeout.value()
        args.no_verify = not self.verify.isChecked()
        args.no_latency = not self.latency.isChecked()
        args.packs = self.packs.text().strip() or None
        args.match_default = self.match.currentData()
        args.rules_file = self.rules.text().strip() or None
        if args.target == "cfw":
            args.cfw_core = self.core.text().strip() or None
            args.cfw_dns_port = self.port.value()
        args.out_dir = self.directory.text().strip() or None
        name = self.filename.text().strip()
        args.out = None
        args.name = None
        if name:
            if not name.lower().endswith((".yml", ".yaml", ".conf")):
                name += mobile.extension(args.target)
            args.out = str(Path(args.out_dir or cli.DEFAULT_OUT_DIR) / Path(name).name)


class Task(QThread):
    progress = Signal(str)

    def __init__(self, operation, parent):
        super().__init__(parent)
        self.operation = operation
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.operation(self.progress.emit)
        except cli.ExitUnavailable:
            self.error = "unreachable"
        except jobs.InputError as exc:
            self.error = str(exc)
        except (Exception, SystemExit):
            self.error = "操作失败，请检查输入、文件权限和内核设置。"


PRESETS = {
    "default": "默认分流", "ai-strict": "AI 严格分流", "ai-minimal": "AI 最小分流",
    "full-chain": "全链代理", "full-chain-auto": "全链 · 自动第一跳",
}
CLIENTS = {"mihomo": "Clash Verge / mihomo", "cfw": "Clash for Windows",
           "android": "Android · Clash Meta", "shadowrocket": "iOS · Shadowrocket"}
STRATEGIES = {"fallback": "主备切换", "url-test": "延迟择优"}


class Window(QMainWindow):
    def __init__(self, args: Namespace):
        super().__init__()
        self.args = args
        self.all_nodes = []
        self.nodes = []
        self.delays = {}
        self.chosen = []
        self.visible_nodes = []
        self.task = None
        self.last_path = None
        self.resolved = None
        self.by_count = False
        self.platform_ids = ruleset.platform_ids()
        self.selected_platforms = ruleset.select_platforms(args.platforms, self.platform_ids)
        self.setWindowTitle("Clash Chain Builder  ·  链式代理配置")
        self.setWindowIcon(icon("link", "white", 48, True))
        self.setMinimumSize(928, 610)
        screen = self.screen().availableGeometry()
        self.resize(min(1150, screen.width() - 30), min(850, screen.height() - 65))
        base = QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        root = QVBoxLayout(base)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.bar, top = panel("bar", True)
        top.setContentsMargins(26, 13, 26, 13)
        mark = QLabel()
        mark.setPixmap(icon("link", "white", 38, True).pixmap(38, 38))
        top.addWidget(mark)
        top.addWidget(label("Clash Chain Builder", "brand"))
        top.addWidget(label("v" + __version__, "muted"))
        top.addStretch()
        self.client = combo(CLIENTS, args.target)
        self.client.setAccessibleName("客户端")
        self.client.setFixedWidth(210)
        top.addWidget(button("我的订阅", self.bookmarks, glyph="link"))
        top.addWidget(button("编辑文件", self.edit, glyph="file"))
        top.addWidget(self.client)
        top.addWidget(button("高级设置", self.settings, glyph="gear"))
        root.addWidget(self.bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        self.body.setObjectName("base")
        scroll.setWidget(self.body)
        root.addWidget(scroll, 1)
        center = QVBoxLayout(self.body)
        center.setContentsMargins(24, 19, 24, 19)
        center.setSpacing(17)
        self.route = Route()
        center.addWidget(self.route)
        columns = QHBoxLayout()
        columns.setSpacing(18)
        center.addLayout(columns, 1)
        columns.addWidget(self.inputs(), 4)
        columns.addWidget(self.node_list(), 6)

        self.progress = QProgressBar()
        self.progress.setFixedHeight(3)
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        root.addWidget(self.progress)
        footer, bottom = panel("footer", True)
        bottom.setContentsMargins(25, 14, 25, 14)
        self.status = label("加载订阅后，按主备顺序勾选中转节点。", "status")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bottom.addWidget(self.status, 1)
        self.files = button("文件管理", self.manage, glyph="folder")
        self.import_button = button("导入 Clash Verge", self.send_verge, "minor")
        self.import_button.setEnabled(False)
        self.generate = button("生成 YAML", self.build, "primary", "export")
        self.generate.setMinimumSize(146, 44)
        self.cancel = button("取消任务", self.discard)
        self.cancel.hide()
        bottom.addWidget(self.files)
        bottom.addWidget(self.import_button)
        bottom.addWidget(self.cancel)
        bottom.addWidget(self.generate)
        root.addWidget(footer)
        self.source.textChanged.connect(self.reset_nodes)
        self.shortcut = QShortcut(QKeySequence("Ctrl+O"), self)
        self.shortcut.activated.connect(self.edit)
        self.client.currentIndexChanged.connect(self.target_changed)
        self.preset.currentIndexChanged.connect(self.sync)
        self.strategy.currentIndexChanged.connect(self.sync)
        self.ip.textChanged.connect(self.sync)
        self.hop2.textChanged.connect(self.reset_exit)
        self.sync()

    def inputs(self):
        args = self.args
        card, box = panel("card")
        card.setMinimumWidth(342)
        box.setSpacing(11)
        box.addLayout(row(label("连接配置", "heading"), None, button("导入本地 YAML", self.local, "link", "file")))
        self.source = entry(args.url, "粘贴 Clash 订阅链接", True)
        self.source.setAccessibleName("订阅地址")
        self.source.returnPressed.connect(self.load)
        field(box, "订阅地址", row(self.source, button("加载", self.load, "minor")))
        self.hop2 = entry(args.hop2_url or args.hop2, "IP 订阅链接或 地址:端口:账号:密码", True)
        self.hop2.setAccessibleName("第二跳凭证或 IP 订阅")
        self.fetch_exit = button("获取", self.get_exit, "minor")
        self.fetch_exit.setToolTip("读取 IP 订阅并选择固定的 SOCKS5 落地")
        field(box, "第二跳  ·  SOCKS5 凭证或 IP 订阅", row(self.hop2, self.fetch_exit))
        self.ip = entry(args.exit_ip, "留空使用第一条线路实测的公网 IP")
        field(box, "指定出口 IPv4  ·  可选", self.ip)
        choices = dict(PRESETS)
        if args.preset:
            choices.setdefault(args.preset, args.preset)
        self.preset = combo(choices, args.preset)
        self.strategy = combo(STRATEGIES, args.strategy)
        pair = QHBoxLayout()
        pair.setSpacing(12)
        field(pair, "规则预设", self.preset)
        field(pair, "多线路策略", self.strategy)
        box.addLayout(pair)
        self.summary = label("", "muted")
        self.summary.setWordWrap(True)
        self.summary.setMinimumHeight(38)
        box.addWidget(self.summary)
        self.platform_button = button("平台分流", self.platform_settings, "minor")
        self.platform_button.setToolTip("选择经固定第二跳访问的平台类别，取消全部可恢复原有分流。")
        box.addWidget(self.platform_button)
        box.addStretch()
        self.verify = QCheckBox("生成前验证出口 IP")
        self.verify.setToolTip("无法获取 IP 时也可选择跳过验证并继续生成。")
        self.verify.setChecked(not args.no_verify)
        self.verify.toggled.connect(self.verification_changed)
        box.addWidget(self.verify)
        self.disable_ipv6 = QCheckBox("全局禁用 IPv6（仅 IPv4）")
        self.disable_ipv6.setChecked(args.disable_ipv6)
        self.disable_ipv6.setToolTip("适用于新生成的配置、测速和验证。请使用规则模式。无法拦截绕过 Clash 的流量。")
        self.disable_ipv6.toggled.connect(self.family_changed)
        box.addWidget(self.disable_ipv6)
        self.android = QCheckBox("Android")
        self.android.setChecked(args.also_android)
        self.android.setToolTip("附加 Clash Meta for Android 配置（.yaml）")
        self.ios = QCheckBox("iOS 小火箭")
        self.ios.setChecked(args.also_ios)
        self.ios.setToolTip("附加 Shadowrocket 配置（.conf）。导入后请确认每条落地的代理通过。")
        self.android.toggled.connect(self.sync)
        self.ios.toggled.connect(self.sync)
        box.addLayout(row(label("同时导出"), self.android, self.ios, None, gap=14))
        return card

    def node_list(self):
        card, box = panel("card")
        self.count = label("已选 0", "badge")
        self.retest = button("重新测速", self.measure, glyph="speed")
        box.addLayout(row(label("中转节点", "heading"), self.count, None,
                          button("清空选择", self.clear, "link"), self.retest))
        self.search = entry(self.args.filter, "搜索名称、协议或服务器")
        self.search.setAccessibleName("筛选中转节点")
        self.search.addAction(icon("search"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.populate)
        self.limit = number(self.args.hop1_count if self.args.hop1_count is not None else 3)
        self.limit.setFixedWidth(82)
        self.limit.setAccessibleName("自动选择的数量")
        self.pick = button("选取前 N 个", self.pick_first, "minor")
        self.pick.setToolTip("测速后优先选低延迟节点，未测速时按订阅顺序选择。")
        self.limit.valueChanged.connect(self.update_pick)
        self.update_pick()
        box.addLayout(row(self.search, self.limit, self.pick))
        self.stack = QStackedWidget()
        self.stack.setMinimumHeight(212)
        empty = QWidget()
        layout = QVBoxLayout(empty)
        layout.addStretch()
        glyph = QLabel()
        glyph.setPixmap(icon("nodes", "#598697", 48).pixmap(48, 48))
        layout.addWidget(glyph, 0, Qt.AlignCenter)
        self.empty_title = label("等待加载订阅", "heading")
        self.empty_note = label("填写左侧订阅地址并点击加载，或导入本地 YAML", "muted")
        for widget in (self.empty_title, self.empty_note):
            layout.addWidget(widget, 0, Qt.AlignCenter)
        layout.addStretch()
        self.stack.addWidget(empty)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["顺序", "节点名称", "协议", "延迟"])
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setTextElideMode(Qt.ElideRight)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 66)
        self.table.setColumnWidth(2, 96)
        self.table.setColumnWidth(3, 89)
        self.table.cellClicked.connect(self.toggle)
        self.space = QShortcut(QKeySequence("Space"), self.table)
        self.space.setContext(Qt.WidgetShortcut)
        self.space.activated.connect(lambda: self.toggle(self.table.currentRow()))
        self.stack.addWidget(self.table)
        box.addWidget(self.stack, 1)
        self.hint = label("按点击顺序分配优先级，第一条为主线路。", "muted")
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        return card

    def status_text(self, text, error=False):
        self.status.setText(text)
        self.status.setToolTip(text)
        self.status.setStyleSheet("color:#ad431b" if error else "color:#315e69")

    def run(self, operation, done):
        if self.task:
            return
        self.bar.setEnabled(False)
        self.files.setEnabled(False)
        self.shortcut.setEnabled(False)
        self.body.setEnabled(False)
        self.generate.hide()
        self.cancel.setEnabled(True)
        self.cancel.show()
        self.import_button.setEnabled(False)
        self.progress.show()
        self.task = Task(operation, self)
        self.callback = done
        self.task.progress.connect(self.status_text)
        self.task.finished.connect(self.completed)
        self.task.start()

    def discard(self):
        if self.task:
            self.task.requestInterruption()
            self.cancel.setEnabled(False)
            self.status_text("等待当前操作结束，结果会被丢弃。")

    def completed(self):
        task = self.task
        callback, self.callback = self.callback, None
        self.task = None
        task.deleteLater()
        self.progress.hide()
        self.bar.setEnabled(True)
        self.files.setEnabled(True)
        self.shortcut.setEnabled(True)
        self.body.setEnabled(True)
        self.generate.show()
        self.cancel.hide()
        self.update_import()
        self.sync()
        if task.isInterruptionRequested() or not self.cancel.isEnabled():
            self.status_text("任务已取消。")
        elif task.error == "unreachable":
            self.unavailable()
        elif task.error:
            self.status_text(task.error, True)
        else:
            callback(task.result)

    def closeEvent(self, event):
        if self.task:
            self.discard()
            event.ignore()
        else:
            event.accept()

    def settings(self):
        self.args.target = self.client.currentData()
        dialog = Options(self, self.args)
        if dialog.exec():
            dialog.apply(self.args)
            self.verify.setChecked(not self.args.no_verify)
            self.sync()
            self.status_text("设置已应用。本次启动有效。")

    def platform_settings(self):
        dialog = PlatformDialog(self, self.selected_platforms)
        if dialog.exec():
            self.selected_platforms = dialog.selection()
            self.sync()
            self.status_text("平台选择已应用。生成配置后导入客户端即可生效。")

    def target_changed(self):
        old = self.args.target
        target = self.args.target = self.client.currentData()
        if self.args.out and (target == mobile.IOS) != (old == mobile.IOS):
            self.args.out = str(Path(self.args.out).with_suffix(mobile.extension(target)))
        if "cfw" in (old, target):
            self.reset_nodes()
        else:
            self.sync()
            self.status_text(mobile.IOS_NOTE if target == mobile.IOS else "已切换输出格式，所选节点已保留。")

    def verification_changed(self):
        self.args.no_verify = not self.verify.isChecked()
        self.sync()

    def sync(self):
        target = self.client.currentData()
        self.android.setVisible(target != mobile.ANDROID)
        self.ios.setVisible(target != mobile.IOS)
        count = 1 + int(target != mobile.ANDROID and self.android.isChecked()) + int(
            target != mobile.IOS and self.ios.isChecked())
        self.generate.setText(f"生成 {count} 份配置" if count > 1 else
                              ("生成 CONF" if target == mobile.IOS else "生成 YAML"))
        n = len(self.chosen)
        auto = self.preset.currentData() == "full-chain-auto" and n < 2 and not self.by_count
        self.preset.setEnabled(not self.args.packs)
        self.ip.setEnabled(self.verify.isChecked())
        self.fetch_exit.setEnabled(self.is_link())
        self.count.setText(f"已选 {n} / {len(self.nodes)}")
        self.retest.setEnabled(bool(self.nodes))
        self.pick.setEnabled(bool(self.visible_nodes))
        if auto:
            first = f"自动测速 · {len(self.visible_nodes)} 个候选"
        else:
            first = f"{n} 条线路 · {self.strategy.currentText()}" if n > 1 else ("单条线路" if n else "待选择节点")
        if not self.verify.isChecked():
            end = "跳过出口验证"
        elif self.ip.text().strip():
            end = self.ip.text().strip()
        elif self.resolved:
            end = self.resolved.server
        else:
            end = "自动获取出口 IP" if self.hop2.text() else "待填写落地"
        self.route.steps = [
            ("客户端  /  CLIENT", {"mihomo": "Clash Verge", "cfw": "Clash for Windows",
                                   "android": "Clash Meta", "shadowrocket": "Shadowrocket"}[target]),
            ("第一跳  /  HOP 1", first), ("第二跳  /  HOP 2", end),
        ]
        self.route.update()
        preset = self.preset.currentData()
        self.platform_button.setVisible(preset == "default" and not self.args.packs and not self.args.strict_full_chain)
        total = len(self.platform_ids)
        self.platform_button.setText(f"平台分流    {len(self.selected_platforms)} / {total} 类经第二跳")
        if self.args.packs:
            desc = "使用自定义规则包，可在高级设置中修改。"
        elif auto:
            desc = "自动第一跳使用全部筛选结果。选中一个节点仅指定验证线路，多选可限定切换范围。"
        elif preset.startswith("full-chain"):
            desc = "规则模式下全部流量经第二跳，按需开启 TUN。"
        elif preset == "default":
            desc = ("AI、Google、Ping0 和所选平台走第二跳。" if self.selected_platforms
                    else "AI、Google 和 Ping0 走第二跳。")
            desc += "\n国内直连，其他境外流量走第一跳。"
        else:
            desc = "AI 核心域名和 Ping0 经第二跳。" + ("含登录与共享资源。" if preset == "ai-strict" else "不加载共享资源包。")
        if self.args.strict_full_chain or self.args.match_default:
            desc = "已启用自定义默认策略，请以生成文件中的 rules 为准。"
        self.summary.setText(desc if self.verify.isChecked() else "将保留固定落地设置，但不检查实际公网 IP 和故障闭锁。")
        self.summary.setStyleSheet("" if self.verify.isChecked() else "color:#af5118")
        self.hint.setText("点击节点可依次加入或移除。"
                          + ("主备切换按序号优先。" if self.strategy.currentData() == "fallback"
                             else "运行时按两跳总延迟择优。"))

    def family_changed(self):
        self.args.disable_ipv6 = self.disable_ipv6.isChecked()
        self.delays = {}
        self.nodes = ipv4_candidates(self.all_nodes) if self.args.disable_ipv6 else self.all_nodes
        valid = {node["name"] for node in self.nodes}
        self.chosen = [name for name in self.chosen if name in valid]
        if not self.chosen:
            self.by_count = False
        self.populate()
        if self.args.disable_ipv6:
            hidden = len(self.all_nodes) - len(self.nodes)
            self.status_text(f"仅 IPv4 · 已排除 {hidden} 个 IPv6 地址节点。请使用规则模式，已有配置需重新生成。")
        else:
            self.status_text("允许使用 IPv6。网络协议已切换，可以重新测速。")

    def reset_nodes(self):
        self.all_nodes = []
        self.nodes, self.delays, self.chosen = [], {}, []
        self.by_count = False
        self.populate()
        self.status_text("请加载订阅或导入本地 YAML。")

    def reset_exit(self):
        self.resolved = None
        self.sync()

    def bookmarks(self):
        try:
            dialog = Bookmarks(self)
        except Exception:
            QMessageBox.warning(self, "无法打开订阅", "当前用户的系统加密存储不可用。未读取或保存明文备份。")
            return
        if dialog.exec():
            self.source.setText(dialog.fields["airport"][1].text())
            self.hop2.setText(dialog.fields["exit"][1].text())
            self.status_text("已填入所选内容。点击加载读取节点，IP 订阅可点击获取。")

    def is_link(self):
        return self.hop2.text().strip().lower().startswith(("http://", "https://"))

    def get_exit(self, then_build=False):
        link = self.hop2.text().strip()

        def retrieve(report):
            report("正在读取 IP 订阅…")
            try:
                return fetch_exits(link)
            except ValueError as exc:
                raise jobs.InputError(str(exc)) from None

        def choose(items):
            index = self.args.hop2_index if link == self.args.hop2_url else None
            if index is not None and not 1 <= index <= len(items):
                self.status_text(f"IP 订阅仅有 {len(items)} 个落地，请调整 --hop2-index。", True)
                return
            if len(items) > 1 and (not index or not then_build):
                labels = [f"{i}.  {item.server}:{item.port}  {item.exit_ip_hint or ''}"
                          for i, item in enumerate(items, 1)]
                name, ok = QInputDialog.getItem(self, "固定第二跳", "选择一个 SOCKS5 落地",
                                                labels, (index or 1)-1, False)
                if not ok:
                    self.status_text("已取消选择落地。")
                    return
                index = labels.index(name) + 1
            self.resolved = items[(index or 1) - 1]
            self.sync()
            self.status_text(f"已选择固定落地 {self.resolved.server}:{self.resolved.port}。再次点击获取可刷新。")
            if then_build:
                self.build()

        self.run(retrieve, choose)

    def local(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入本地节点", "", "Clash YAML (*.yaml *.yml)")
        if path:
            self.source.setText(path)
            self.load()

    def load(self):
        source = self.source.text().strip()
        if not source:
            self.status_text("请先填写机场订阅地址或选择本地文件。", True)
            self.source.setFocus()
            return
        self.reset_nodes()
        target = self.client.currentData()
        self.status_text("正在读取节点列表…")

        def loaded(nodes):
            self.all_nodes = nodes
            self.family_changed()
            if not self.nodes:
                self.status_text("IPv6 已禁用，订阅中没有可用的 IPv4 中转节点。", True)
                return
            if self.args.no_latency:
                self.initial_selection()
            else:
                self.measure(initial=True)

        self.run(lambda _: jobs.load_nodes(source, target), loaded)

    def measure(self, checked=False, *, initial=False):
        options = self.arguments()
        nodes = self.nodes

        def measured(delays):
            self.delays = delays
            self.populate()
            if initial:
                self.initial_selection()
            else:
                self.status_text(f"测速完成，{sum(bool(d) for d in delays.values())} / {len(nodes)} 个节点响应。")

        self.run(lambda report: jobs.measure(options, nodes, report), measured)

    def initial_selection(self):
        if self.args.hop1:
            names = self.args.hop1
            known = {n["name"] for n in self.visible_nodes}
            if set(names) - known or len(set(names)) != len(names):
                self.status_text("启动参数中的节点重复或不在筛选结果里，请手动选择。", True)
                return
            self.chosen = list(names)
            self.populate()
        elif self.args.hop1_count is not None:
            self.pick_first()
            return
        excluded = len(self.all_nodes) - len(self.nodes)
        detail = f"，已排除 {excluded} 个 IPv6 地址节点" if excluded else ""
        self.status_text(f"已加载 {len(self.nodes)} 个节点{detail}，可按优先级多选。")

    def update_pick(self):
        self.pick.setText(f"选取前 {self.limit.value()} 个")

    def pick_first(self):
        try:
            self.chosen = jobs.first_n(self.visible_nodes, self.delays, self.limit.value())
        except jobs.InputError as exc:
            if not self.delays or len(self.visible_nodes) < self.limit.value():
                self.status_text(str(exc), True)
                return
            if QMessageBox.question(self, "可用节点不足", "部分节点测速超时，仍按列表顺序选取？",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            self.chosen = jobs.first_n(self.visible_nodes, {}, self.limit.value())
            self.by_count = True
            self.populate()
            self.status_text("已包含测速超时的节点，请注意验证结果。", True)
            return
        self.by_count = True
        self.populate()
        self.status_text("已按延迟选取可用节点。" if self.delays else "未测速，按订阅顺序选取节点。")

    def clear(self):
        self.chosen = []
        self.by_count = False
        self.populate()

    def toggle(self, index, column=0):
        if index < 0:
            return
        name = self.visible_nodes[index]["name"]
        self.by_count = False
        if name in self.chosen:
            self.chosen.remove(name)
        else:
            self.chosen.append(name)
        self.populate()

    def populate(self):
        self.visible_nodes = jobs.ranked(filter_proxies(self.nodes, self.search.text()), self.delays)
        self.stack.setCurrentIndex(1 if self.visible_nodes else 0)
        self.empty_title.setText("没有匹配的节点" if self.nodes else "等待加载订阅")
        self.empty_note.setText("更换关键词或清空搜索条件" if self.nodes else "填写左侧订阅地址并点击加载，或导入本地 YAML")
        table = self.table
        table.setUpdatesEnabled(False)
        table.setRowCount(len(self.visible_nodes))
        indices = {name: i for i, name in enumerate(self.chosen, 1)}
        for i, node in enumerate(self.visible_nodes):
            name = node["name"]
            pos = indices.get(name)
            delay = self.delays.get(name)
            ms = f"{delay} ms" if delay else ("超时" if self.delays else "—")
            for col, value in enumerate((str(pos) if pos else "＋", name, node["type"].upper(), ms)):
                item = QTableWidgetItem(value)
                if col != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                else:
                    item.setToolTip(name)
                if pos:
                    item.setData(Qt.UserRole, True)
                    item.setBackground(QColor("#e5f7f2"))
                    if col == 0:
                        item.setText(f"✓ {pos}")
                if col == 0:
                    item.setForeground(QColor("#00796c" if pos else "#778ea1"))
                if col == 3 and self.delays:
                    item.setForeground(QColor("#007866" if delay and delay < 300 else "#a5552a"))
                table.setItem(i, col, item)
        table.setUpdatesEnabled(True)
        self.sync()

    def arguments(self):
        args = copy(self.args)
        args.target = self.client.currentData()
        args.also_android = self.android.isChecked()
        args.also_ios = self.ios.isChecked()
        args.preset = self.preset.currentData()
        args.platforms = None
        if args.preset == "default" and not args.packs and self.selected_platforms != self.platform_ids:
            args.platforms = ",".join(self.selected_platforms) or "none"
        args.strategy = self.strategy.currentData()
        args.no_verify = not self.verify.isChecked()
        args.disable_ipv6 = self.disable_ipv6.isChecked()
        args.hop2 = self.hop2.text().strip()
        args.exit_ip = (self.ip.text().strip() or None) if not args.no_verify else None
        args.hop1 = list(self.chosen) or None
        args.hop1_count = None
        if self.by_count:
            args.hop1_count = len(self.chosen)
            args.hop1 = None
        if args.target == "cfw":
            args.check_timeout = 5000
        if len(self.chosen) < 2 and not self.by_count:
            args.strategy, args.check_interval, args.check_timeout = "fallback", 30, 5000
        return args

    def build(self):
        if not self.nodes:
            self.status_text("请先加载节点列表。", True)
            return
        if not self.chosen and self.preset.currentData() != "full-chain-auto":
            self.status_text("请在节点表中点击要使用的中转节点。", True)
            return
        if self.is_link() and self.resolved is None:
            self.get_exit(True)
            return
        args = self.arguments()
        choices = {n["name"]: n for n in self.nodes}
        nodes = [choices[k] for k in self.chosen]
        if args.preset == "full-chain-auto" and not self.by_count and len(nodes) < 2:
            nodes = list(self.visible_nodes)
            if not nodes or (self.chosen and choices[self.chosen[0]] not in nodes):
                self.status_text("请调整筛选条件，确保验证线路在候选列表中。", True)
                return
        hop2 = self.resolved
        self.run(lambda report: jobs.build_export(args, nodes, report, hop2), self.finish_export)

    def unavailable(self):
        self.status_text("出口 IP 检测超时，尚未写入文件。", True)
        dlg = QMessageBox(self)
        dlg.setWindowTitle("未能获取公网 IP")
        dlg.setText("检测站无响应或链路不可达。可以重试，也可以保留所选节点并跳过验证。")
        dlg.setInformativeText("跳过时无法确认实际出口和连通性，仍会检查配置文件格式。")
        retry = dlg.addButton("重试", QMessageBox.AcceptRole)
        skip = dlg.addButton("跳过验证并生成", QMessageBox.ActionRole)
        dlg.addButton("返回修改", QMessageBox.RejectRole)
        dlg.exec()
        if dlg.clickedButton() == retry:
            self.build()
        elif dlg.clickedButton() == skip:
            self.verify.setChecked(False)
            self.build()

    def finish_export(self, export):
        saved = []
        files = {export.path: export.content, **export.extra_files}
        try:
            for path, content in files.items():
                saved.append(save_output(path, content.encode("utf-8")))
        except OSError:
            self.status_text(f"已保存 {len(saved)} 份，写入 {path.name} 失败，请检查目录和文件名。", True)
            return
        self.last_path = saved[0]
        self.update_import()
        result = f"出口 {export.exit_ip}" if export.verified else "未验证公网出口"
        result += " · 仅 IPv4" if self.disable_ipv6.isChecked() else " · 双栈"
        if not export.checked:
            result += " · 未找到内核，未做内核校验"
        if saved != list(files):
            result += " · 已保留同名原件"
        title = f"已生成 {len(saved)} 份配置" if len(saved) > 1 else f"已生成 {export.rule_count} 条规则"
        detail = str(self.last_path) if len(saved) == 1 else "请在「文件管理」中查看。"
        if any(p.suffix.lower() == ".conf" for p in saved):
            detail = mobile.IOS_NOTE
        self.status_text(f"{title} · {result}\n{detail}", not (export.checked and export.verified))
        self.status.setToolTip("\n".join(map(str, saved)))

    def update_import(self):
        self.import_button.setEnabled(bool(self.last_path and self.last_path.suffix.lower() != ".conf"))

    def folder(self):
        if self.args.out:
            return Path(self.args.out).absolute().parent
        return Path(self.args.out_dir or cli.DEFAULT_OUT_DIR).absolute()

    def manage(self):
        dialog = FileManager(self, self.folder(), self.last_path)
        send = dialog.exec()
        if dialog.current != self.last_path:
            self.last_path = dialog.current
            self.update_import()
            self.status_text(f"当前配置  {self.last_path}" if self.last_path else "请选择或生成配置。")
        if send:
            self.send_verge()

    def edit(self):
        dialog = Editor(self, self.folder(), self.last_path)
        if not self.last_path:
            dialog.browse()
        send = dialog.exec()
        if dialog.saved:
            self.last_path = dialog.saved
            self.update_import()
            self.status_text(f"已保存 {dialog.saved}")
            if send:
                self.send_verge()

    def send_verge(self):
        path = self.last_path
        if not path or not path.is_file():
            self.status_text("请先生成配置或在编辑器中保存文件。", True)
            return
        if path.suffix.lower() == ".conf":
            self.status_text("请将 .conf 文件传到 iPhone 或 iPad，在小火箭的配置页导入。", True)
            return
        require_ipv4 = self.disable_ipv6.isChecked()
        self.status_text("正在等待 Clash Verge 读取本机配置，最多 60 秒…")

        def send(report):
            task = QThread.currentThread()

            def handoff(uri):
                if sys.platform == "win32":
                    import os
                    os.startfile(uri)
                    return True
                return QDesktopServices.openUrl(QUrl.fromEncoded(uri.encode()))

            try:
                return deliver(path, handoff, task.isInterruptionRequested, require_ipv4=require_ipv4)
            except InvalidProfile as exc:
                raise jobs.InputError(str(exc)) from None
            except OSError:
                return False

        def sent(ok):
            if ok:
                self.status_text("配置已由本机客户端读取。请在 Clash Verge 的订阅页确认并选用，修改后需重新导入。")
            else:
                self.status_text("未收到客户端读取请求，请检查 Clash Verge 协议注册或从文件管理打开目录手动导入。", True)
        self.run(send, sent)


def launch(args):
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("Clash Chain Builder")
    if hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    app.setPalette(app.style().standardPalette())
    if sys.platform == "win32":
        app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(STYLE)
    window = Window(args)
    window.show()
    app.exec()
