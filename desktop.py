"""Windows desktop entry point for TelegTool."""

import sqlite3
import sys
import tempfile
import time
from collections import Counter
from dataclasses import replace
from datetime import datetime
from functools import wraps
from pathlib import Path

import pywintypes
from PySide6.QtCore import QLockFile, QSignalBlocker, Qt, QTimer, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFileDialog, QHBoxLayout, QInputDialog, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from core import DAY, TOPICS, activity, matches, topic
from demo import examples
from history import Store
from history_view import HistoryDialog
from jobs import Job, telegram_work
from panels import DetailDialog, PreviewDialog, SetupDialog
from reports import export_report
from settings import Config, app_dir
from table_view import DialogTable
from telegram_api import ACTIONS, Problem, Scan, describe, eligible
from ui_kit import BLUE, NavButton, button, combo, icon, label, setup_style


NAV = {
    'all': ('全部会话', 'messages-square'), 'private': ('私聊', 'user-round'),
    'group': ('普通群组', 'users'), 'supergroup': ('超级群组', 'users-round'),
    'channel': ('频道', 'radio'), 'bot': ('机器人', 'bot'),
    'unread': ('有未读消息', 'mail'), 'archived': ('已归档', 'archive'),
    'idle': ('长期未活跃', 'clock-3'), 'unavailable': ('已失效', 'circle-alert'),
}
AGES = [('全部时间', 0), ('7 天内活跃', -7), ('超过 7 天', 7), ('超过 30 天', 30),
        ('超过 90 天', 90), ('超过 180 天', 180), ('时间未知', -1)]
STATES = [('全部状态', ''), ('有未读', 'unread'), ('已置顶', 'pinned'), ('已静音', 'muted'),
          ('已归档', 'archived'), ('公开群或频道', 'public'), ('私有群或频道', 'private')]
ACTION_ICONS = dict(archive='archive', restore='archive-restore', mute='bell-off', unmute='bell', unpin='pin-off')


def strip(parent, margins, spacing=10):
    layout = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def menu_action(menu, text, symbol, callback):
    action = menu.addAction(icon(symbol), text)
    action.triggered.connect(callback)
    return action


def with_history_errors(fn):
    @wraps(fn)
    def guarded(self):
        try:
            return fn(self)
        except (ValueError, sqlite3.Error) as exc:
            self.storage_warning(exc)
    return guarded


class MainWindow(QMainWindow):
    def __init__(self, folder: Path | None, demo=False):
        super().__init__()
        self.folder = folder
        self.real = Store(folder / 'history.sqlite') if folder else None
        self.store = self.real
        self.demo = False
        self.job = None
        self.operation = ''
        self.needs_login = False
        self.has_history = False
        self.logged_in = None
        self.closing = False
        self.snapshot = self.account = self.live_id = None
        self.rows, self.tags = [], {}
        self.stamp = int(time.time())
        self.view = 'all'
        self.setWindowTitle('TelegTool  ·  Telegram 会话管理器')
        self.setMinimumSize(880, 620)
        bounds = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1180, bounds.width() - 32), min(790, bounds.height() - 50))
        root = QWidget()
        self.setCentralWidget(root)
        split = strip(root, (0, 0, 0, 0), 0)
        split.addWidget(self._sidebar())
        body = QVBoxLayout()
        body.setSpacing(0)
        split.addLayout(body, 1)
        body.addLayout(self._header())
        body.addLayout(self._filters())
        self.stack = QStackedWidget()
        self.table = DialogTable()
        self.table.opened.connect(self.details)
        self.table.selection_updated.connect(self.selection_changed)
        self.stack.addWidget(self.table)
        self.stack.addWidget(self._empty_state())
        body.addWidget(self.stack, 1)
        self.selection_panel = self._actions()
        body.addWidget(self.selection_panel)
        body.addWidget(self._footer())
        self.cancel_button.hide()
        QShortcut(QKeySequence.Find, self, activated=self.search.setFocus)
        QShortcut(QKeySequence.Refresh, self, activated=self.scan)
        if demo:
            self.toggle_demo()
        else:
            self.restore_view()

    def _sidebar(self):
        panel = QWidget()
        panel.setObjectName('sidebar')
        panel.setFixedWidth(202)
        side = QVBoxLayout(panel)
        side.setContentsMargins(12, 0, 13, 12)
        side.setSpacing(2)
        logo = strip(None, (10, 21, 0, 19))
        mark = label()
        mark.setPixmap(icon('send', '#ffffff', 21).pixmap(21, 21))
        mark.setStyleSheet('background: #0878bc; border-radius: 8px;')
        mark.setAlignment(Qt.AlignCenter)
        mark.setFixedSize(34, 34)
        logo.addWidget(mark)
        logo.addWidget(label('TelegTool', 'brand'), 1)
        side.addLayout(logo)
        self.nav = {}
        self.group = QButtonGroup(self)
        for view, (text, symbol) in NAV.items():
            if view == 'unread':
                side.addWidget(label('快速筛选', 'group'))
            control = NavButton(text, symbol)
            if view == 'idle':
                control.setToolTip('超过 30 天没有新消息')
            control.clicked.connect(lambda _, key=view: self.navigate(key))
            self.group.addButton(control)
            side.addWidget(control)
            self.nav[view] = control
        side.addStretch()
        self.mode_button = button('离线示例', 'book-open', 'flat')
        self.mode_button.clicked.connect(self.toggle_demo)
        side.addWidget(self.mode_button)
        self.settings_button = button('账号与设置', 'settings-2', 'flat')
        self.account_menu = QMenu(self)
        menu_action(self.account_menu, '登录 Telegram', 'log-in', self.sign_in)
        menu_action(self.account_menu, 'API 设置', 'settings-2', self.configure)
        self.logout_item = menu_action(self.account_menu, '退出登录', 'log-out', self.sign_out)
        self.settings_button.setMenu(self.account_menu)
        side.addWidget(self.settings_button)
        return panel

    def _header(self):
        bar = strip(None, (24, 19, 22, 17))
        titles = QVBoxLayout()
        titles.setSpacing(4)
        headline = QHBoxLayout()
        self.title = label('全部会话', 'heading')
        headline.addWidget(self.title)
        self.badge = label('', 'demo')
        headline.addWidget(self.badge)
        headline.addStretch()
        titles.addLayout(headline)
        self.subtitle = label('', 'muted')
        self.subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        titles.addWidget(self.subtitle)
        bar.addLayout(titles, 1)
        self.history_button = button('历史', 'history', tooltip='查看和对比扫描记录')
        self.history_button.clicked.connect(self.history)
        self.export_button = button('导出', 'download')
        self.export_menu = QMenu(self)
        for ext, symbol in (('xlsx', 'file-spreadsheet'), ('csv', 'file-text'), ('json', 'file-json')):
            menu_action(self.export_menu, 'Excel (.xlsx)' if ext == 'xlsx' else ext.upper(), symbol,
                        lambda _, suffix=ext: self.export(suffix))
        self.export_button.setMenu(self.export_menu)
        self.scan_button = button('扫描会话', 'refresh-cw', 'primary')
        self.scan_button.clicked.connect(self.scan)
        for widget in (self.history_button, self.export_button, self.scan_button):
            bar.addWidget(widget)
        return bar

    def _filters(self):
        bar = strip(None, (22, 0, 22, 17), 8)
        self.search = QLineEdit()
        self.search.setAccessibleName('搜索会话')
        self.search.setPlaceholderText('名称、用户名或 ID')
        self.search.addAction(icon('search'), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_rows)
        bar.addWidget(self.search, 1)
        self.age = combo(AGES, '最后消息时间')
        self.state = combo(STATES, '状态与可见范围')
        self.tag = combo([('全部标签', '')], '标签')
        for widget, width in ((self.age, 124), (self.state, 128), (self.tag, 113)):
            widget.setFixedWidth(width)
            widget.currentIndexChanged.connect(self.filter_rows)
            bar.addWidget(widget)
        self.reset_button = button('', 'list-filter', 'flat', '重置全部筛选')
        self.reset_button.clicked.connect(self.reset_filters)
        bar.addWidget(self.reset_button)
        return bar

    def _empty_state(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(16)
        layout.addStretch(3)
        self.empty_image = label()
        self.empty_title = label('', 'heading')
        self.empty_text = label('', 'muted')
        for part in (self.empty_image, self.empty_title, self.empty_text):
            layout.addWidget(part, 0, Qt.AlignCenter)
        actions = QHBoxLayout()
        actions.addStretch()
        self.empty_primary = button('登录 Telegram', 'log-in', 'primary')
        self.empty_primary.clicked.connect(self.empty_action)
        self.empty_demo = button('查看示例', 'book-open')
        self.empty_demo.clicked.connect(self.toggle_demo)
        actions.addWidget(self.empty_primary)
        actions.addWidget(self.empty_demo)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch(4)
        return widget

    def _actions(self):
        panel = QWidget()
        panel.setObjectName('selection')
        layout = strip(panel, (14, 7, 15, 7), 6)
        clear = button('', 'x', 'flat', '取消选择')
        clear.clicked.connect(lambda: self.table.check_all(False))
        layout.addWidget(clear)
        self.count = label()
        layout.addWidget(self.count)
        layout.addStretch()
        self.edit_button = button('标签', 'tag')
        self.edit_button.clicked.connect(self.edit_tags)
        layout.addWidget(self.edit_button)
        self.batch_button = button('批量管理', 'list-checks', 'primary')
        self.batch_menu = QMenu(self)
        self.batch_options = {key: menu_action(self.batch_menu, text, ACTION_ICONS[key],
                                                lambda _, op=key: self.apply(op)) for key, text in ACTIONS.items()}
        self.batch_button.setMenu(self.batch_menu)
        layout.addWidget(self.batch_button)
        return panel

    def _footer(self):
        panel = QWidget()
        panel.setObjectName('footer')
        layout = strip(panel, (20, 0, 20, 0))
        panel.setFixedHeight(42)
        self.stats = label('', 'small')
        self.notice = label('', 'small')
        self.notice.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.notice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.stats)
        layout.addWidget(self.notice, 1)
        self.cancel_button = button('取消', 'x', 'link')
        self.cancel_button.clicked.connect(self.stop)
        layout.addWidget(self.cancel_button)
        return panel

    def warning(self, message):
        window = QMessageBox(QMessageBox.Warning, 'TelegTool', '', parent=self)
        window.setTextFormat(Qt.PlainText)
        window.setText(message)
        window.addButton('确定', QMessageBox.AcceptRole)
        window.exec()

    def storage_warning(self, error):
        self.warning(str(error) if isinstance(error, ValueError) else '无法保存或读取扫描记录，请检查本地数据目录。')

    def set_notice(self, text):
        self.notice.setToolTip(text)
        self.notice.setText(self.notice.fontMetrics().elidedText(text, Qt.ElideRight, max(self.notice.width(), 170)))

    def restore_view(self):
        snapshots = self.store.snapshots()
        self.has_history = bool(snapshots)
        if snapshots and (self.demo or (self.folder / 'telegram.session').exists()):
            self.load_snapshot(snapshots[0])
        else:
            self.snapshot = self.account = self.live_id = None
            self.rows, self.tags = [], {}
            self.reload(reset=True)

    def load_snapshot(self, snapshot, *, live=False):
        rows = self.store.load(snapshot.id)
        tags = self.store.tags(snapshot.account.id)
        reset = self.account != snapshot.account
        self.snapshot, self.account = snapshot, snapshot.account
        self.has_history = True
        self.rows, self.tags, self.stamp = rows, tags, snapshot.timestamp
        self.live_id = snapshot.id if live else None
        self.reload(reset=reset)

    @with_history_errors
    def toggle_demo(self):
        if self.job or (self.demo and not self.real):
            return
        self.set_notice('')
        self.live_id = None
        if self.demo:
            self.store.close()
            self.store = self.real
            self.demo = False
            self.account = self.snapshot = None
            self.rows, self.tags = [], {}
            self.has_history = False
            self.reload(reset=True)
            self.restore_view()
        else:
            self.demo = True
            self.store = Store(':memory:')
            now = int(time.time())
            account, before, current = examples(now)
            self.store.save(account, before, timestamp=now - 7 * DAY)
            self.load_snapshot(self.store.save(account, current, timestamp=now), live=True)

    def reload(self, reset=False):
        self.set_notice('')
        self.mode_button.setText('退出示例' if self.demo else '离线示例')
        self.mode_button.setVisible(self.real is not None and (self.demo or self.account is not None))
        self.mode_button.setIcon(icon('arrow-left-right' if self.demo else 'book-open'))
        self.settings_button.setVisible(not self.demo)
        self.history_button.setEnabled(self.has_history and not self.job)
        self.logout_item.setEnabled(bool(self.logged_in or (self.folder and (self.folder / 'telegram.session').exists())))
        self.scan_button.setVisible(self.account is not None)
        self.scan_button.setText('刷新示例' if self.demo else '扫描会话')
        badge = '离线示例' if self.demo else ''
        if self.account and self.live_id is None:
            badge = ('示例历史' if self.demo else '历史记录') if self.snapshot else '部分结果'
        self.badge.setText(badge)
        self.badge.setVisible(bool(badge))
        if self.account:
            name = self.account.name
            stamp = datetime.fromtimestamp(self.stamp).strftime('%Y-%m-%d %H:%M')
            self.subtitle.setText(f'{name[:10]}    ·    扫描于 {stamp}')
        elif self.logged_in:
            self.subtitle.setText(f'{self.logged_in.name[:18]}    ·    已登录')
        else:
            self.subtitle.setText('Telegram 会话管理器')
        counts = Counter(d.kind for d in self.rows)
        counts.update({'all': len(self.rows), 'idle': sum(activity(d, self.stamp) == 'idle' for d in self.rows),
                       'archived': sum(d.archived for d in self.rows), 'unread': sum(d.unread > 0 for d in self.rows),
                       'unavailable': sum(d.unavailable for d in self.rows)})
        for key, control in self.nav.items():
            control.number.setText(f'{counts[key]:,}')
        previous = self.tag.currentData()
        self.resolved = {d.id: self.tags.get(d.id) or topic(d) for d in self.rows}
        with QSignalBlocker(self.tag):
            self.tag.clear()
            self.tag.addItem('全部标签', '')
            for value in sorted(set(self.resolved.values())):
                self.tag.addItem(value, value)
            self.tag.setCurrentIndex(max(0, self.tag.findData(previous)))
        if reset:
            self.reset_filters()
        else:
            self.filter_rows()

    def navigate(self, key):
        self.view = key
        self.nav[key].setChecked(True)
        self.title.setText(NAV[key][0])
        self.filter_rows()

    def reset_filters(self):
        for control in (self.tag, self.state, self.age, self.search):
            with QSignalBlocker(control):
                control.clear() if control is self.search else control.setCurrentIndex(0)
        self.navigate('all')

    def filter_rows(self):
        query, days, state, tag = self.search.text(), self.age.currentData(), self.state.currentData(), self.tag.currentData()
        filtered = [d for d in self.rows if matches(d, self.stamp, self.view, query, days, state, tag, self.resolved[d.id])]
        self.table.set_rows(filtered, self.resolved, int(time.time()))
        self.stack.setCurrentIndex(0 if filtered else 1)
        if not filtered:
            has_session = self.folder and (self.folder / 'telegram.session').exists()
            if self.rows:
                title, text, caption, symbol = '没有匹配的会话', '当前筛选结果为 0', '重置筛选', 'list-filter'
            elif not self.needs_login and (self.account or self.logged_in or has_session):
                title, text, caption, symbol = '暂无会话', '尚未获取会话记录', '扫描会话', 'refresh-cw'
            else:
                title, text, caption, symbol = '连接 Telegram', '当前账号尚未登录', '登录 Telegram', 'log-in'
            self.empty_image.setPixmap(icon('search' if self.rows else 'messages-square', BLUE, 48).pixmap(48, 48))
            self.empty_title.setText(title)
            self.empty_text.setText(text)
            self.empty_primary.setText(caption)
            self.empty_primary.setIcon(icon(symbol, '#ffffff', 17))
            self.empty_demo.setVisible(not self.demo and not self.account)
        total = len(filtered)
        unread = sum(row.unread for row in filtered)
        groups = sum(d.kind in ('group', 'supergroup') for d in filtered)
        channels = sum(d.kind == 'channel' for d in filtered)
        self.stats.setText(f'会话 {total:,}    ·    群组 {groups:,}    ·    频道 {channels:,}    ·    未读 {unread:,}')
        self.selection_changed()

    def selection_changed(self):
        checked = self.table.checked_rows()
        self.selection_panel.setVisible(bool(checked))
        self.count.setText(f'已选 {len(checked)} 个会话')
        for op, action in self.batch_options.items():
            action.setEnabled(any(eligible(row, op) for row in checked))
        self.batch_button.setEnabled(bool(self.live_id and not self.job))
        self.batch_button.setToolTip('' if self.live_id else '请先重新扫描当前账号')
        self.edit_button.setEnabled(bool(self.snapshot and not self.job))
        self.export_button.setEnabled(not self.job and self.table.model().rowCount() > 0)
        self.export_button.setToolTip('导出选中的会话' if checked else '导出当前筛选结果')

    def empty_action(self):
        if self.rows:
            self.reset_filters()
        else:
            self.scan()

    def details(self, row):
        dialog = DetailDialog(row, self.resolved[row.id], self)
        dialog.exec()
        dialog.deleteLater()

    @with_history_errors
    def history(self):
        dialog = HistoryDialog(self.store, self.snapshot.id if self.snapshot else None, self)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted and dialog.chosen is not None:
            selected = next(s for s in self.store.snapshots() if s.id == dialog.chosen)
            self.load_snapshot(selected, live=self.live_id == selected.id)

    @with_history_errors
    def edit_tags(self):
        rows = self.table.checked_rows()
        if not self.snapshot or not rows:
            return
        dialog = QInputDialog(self)
        dialog.setWindowTitle('本地标签')
        dialog.setLabelText(f'为 {len(rows)} 个会话设置标签，留空恢复自动分类')
        dialog.setComboBoxItems([''] + sorted(set(TOPICS) | set(self.tags.values()) | {'未分类'}))
        dialog.setComboBoxEditable(True)
        dialog.setTextValue(self.tags.get(rows[0].id, '') if len(rows) == 1 else '')
        dialog.setOkButtonText('保存')
        dialog.setCancelButtonText('取消')
        dialog.setMinimumWidth(375)
        accepted = dialog.exec()
        dialog.deleteLater()
        if accepted:
            text = dialog.textValue().strip()
            if len(text) > 24:
                self.warning('标签最多可输入 24 个字符。')
                return
            self.store.set_tags(self.account.id, [row.id for row in rows], text)
            self.tags = self.store.tags(self.account.id)
            self.reload()
            self.set_notice(f'已更新 {len(rows)} 个本地标签')

    def export(self, suffix):
        rows = self.table.checked_rows() or self.table.ordered_rows()
        if self.job or not self.account or not rows:
            return
        stamp = datetime.fromtimestamp(self.stamp).strftime('%Y%m%d-%H%M%S')
        filename = f'{"示例" if self.demo else "Telegram"}-会话-{stamp}.{suffix}'
        path, _ = QFileDialog.getSaveFileName(self, '导出会话', filename, f'{suffix.upper()} (*.{suffix})')
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() != '.' + suffix:
            self.warning(f'请选择扩展名为 .{suffix} 的文件。')
            return
        account, tags, timestamp = self.account, self.tags.copy(), self.stamp

        async def work(job):
            export_report(target, account, rows, tags, timestamp)
            return len(rows)

        self.start_job('export', work, lambda n: self.set_notice(f'已导出 {n} 个会话到 {target.name}'))

    def apply(self, action):
        if self.job or not self.live_id or not self.snapshot or self.live_id != self.snapshot.id:
            return
        rows = [row for row in self.table.checked_rows() if eligible(row, action)]
        if not rows:
            return
        preview = PreviewDialog(action, self.account, rows, self.demo, self)
        accepted = preview.exec()
        preview.deleteLater()
        if not accepted:
            return
        if self.demo:
            changes = {'archive': dict(archived=True), 'restore': dict(archived=False),
                       'mute': dict(muted=True), 'unmute': dict(muted=False), 'unpin': dict(pinned=False)}
            ids = {row.id for row in rows}
            updated = [replace(row, **changes[action]) if row.id in ids else row for row in self.rows]
            self.load_snapshot(self.store.save(self.account, updated), live=True)
            self.set_notice(f'示例已更新 {len(rows)} 个会话')
            return
        config = self.read_config()
        if config:
            work = telegram_work(config, self.folder, 'batch', account_id=self.account.id, action=action, rows=rows)
            self.start_job('batch', work, lambda result: self.batch_done(result, len(rows)))

    def batch_done(self, result, total):
        self.live_id = None
        self.reload()
        summary = f'已确认 {len(result.done)} / {total} 个会话'
        if result.stopped or result.failures:
            details = [summary, result.stopped, *result.failures[:8]]
            if len(result.failures) > 8:
                details.append(f'另有 {len(result.failures) - 8} 个会话失败。')
            self.warning('\n'.join(line for line in details if line))
        if not result.stopped:
            self.scan()
        else:
            self.set_notice(summary + '，请重新扫描')

    def read_config(self):
        try:
            return Config.load(self.folder)
        except ValueError as exc:
            self.warning(str(exc))

    def configure(self, checked=False, *, login=False):
        if self.job or self.demo:
            return
        dialog = SetupDialog(self.read_config(), self, login=login)
        accepted = dialog.exec()
        dialog.api_hash.clear()
        dialog.deleteLater()
        if not accepted:
            return
        try:
            dialog.config.save(self.folder)
        except (OSError, pywintypes.error):
            self.warning('无法保存 API 配置，请检查本地目录和 Windows 用户权限。')
            return
        if login:
            work = telegram_work(dialog.config, self.folder, 'login', phone=dialog.phone)
            self.start_job('login', work, self.scanned)
        else:
            self.set_notice('API 配置已保存')

    def sign_in(self):
        self.configure(login=True)

    def sign_out(self):
        if self.job or self.demo:
            return
        confirm = QMessageBox(QMessageBox.Question, '退出登录', '退出当前登录？本地扫描记录会保留。', parent=self)
        confirm.addButton('退出登录', QMessageBox.AcceptRole)
        cancel = confirm.addButton('取消', QMessageBox.RejectRole)
        confirm.setDefaultButton(cancel)
        confirm.exec()
        if confirm.clickedButton() is not cancel and confirm.clickedButton() is not None:
            config = self.read_config()
            if config:
                self.start_job('logout', telegram_work(config, self.folder, 'logout'), self.logged_out)

    def logged_out(self, _):
        self.logged_in = None
        self.needs_login = True
        self.account = self.snapshot = self.live_id = None
        self.rows, self.tags = [], {}
        self.reload(reset=True)
        self.set_notice('已退出登录')

    def scan(self):
        if self.job:
            return
        if self.demo:
            latest = self.store.snapshots()[0]
            self.load_snapshot(self.store.save(latest.account, self.store.load(latest.id)), live=True)
            return
        if self.needs_login or not (self.folder / 'telegram.session').exists():
            self.sign_in()
            return
        config = self.read_config()
        if not config:
            self.configure(login=True)
            return
        self.start_job('scan', telegram_work(config, self.folder, 'scan'), self.scanned)

    def scanned(self, data: Scan):
        self.needs_login = False
        self.logged_in = data.account
        self.live_id = None
        if not data.complete:
            self.snapshot = None
            self.account, self.rows, self.stamp = data.account, data.rows, data.timestamp
            self.tags = self.store.tags(data.account.id)
            self.reload(reset=True)
            self.warning(f'仅获取 {len(data.rows)} / {data.expected} 个会话，已保留原有历史。请稍后重新扫描。')
            return
        snapshot = self.store.save(data.account, data.rows, timestamp=data.timestamp)
        self.load_snapshot(snapshot, live=True)
        self.set_notice(f'扫描完成，共 {snapshot.total} 个会话')

    def start_job(self, op, work, callback):
        if self.job:
            return
        if op in ('login', 'scan', 'logout', 'batch'):
            self.live_id = None
            if self.snapshot:
                self.badge.setText('历史记录')
                self.badge.show()
        self.operation = op
        self.job = Job(work, self, interruptible=op in ('login', 'scan'))
        self.on_result = callback
        self.job.progress.connect(self.set_notice)
        self.job.question.connect(self.challenge)
        self.job.finished.connect(self.completed)
        self.busy(True)
        self.set_notice({'scan': '正在连接 Telegram', 'login': '正在登录', 'logout': '正在退出登录',
                         'batch': '正在提交操作', 'export': '正在导出'}[op])
        self.job.start()

    @Slot(str, object)
    def challenge(self, title, answer):
        if answer.done():
            return
        dialog = QInputDialog(self)
        dialog.setWindowTitle('登录 Telegram')
        dialog.setLabelText(title)
        dialog.setTextEchoMode(QLineEdit.Password)
        dialog.setMinimumWidth(345)
        dialog.setOkButtonText('继续')
        dialog.setCancelButtonText('取消')
        accepted = dialog.exec()
        if not answer.done():
            answer.set_result(dialog.textValue() if accepted else None)
        dialog.setTextValue('')
        dialog.deleteLater()

    def busy(self, running):
        for control in (self.mode_button, self.settings_button, self.scan_button, self.empty_primary, self.empty_demo):
            control.setEnabled(not running)
        self.history_button.setEnabled(not running and self.has_history)
        self.cancel_button.setEnabled(True)
        self.cancel_button.setVisible(running and self.operation in ('login', 'scan', 'batch'))
        self.selection_changed()

    def stop(self):
        if self.job:
            self.job.stop()
            self.cancel_button.setEnabled(False)
            self.set_notice('正在停止')

    @Slot()
    def completed(self):
        job, self.job = self.job, None
        callback, self.on_result = self.on_result, None
        job.deleteLater()
        if self.closing:
            self.close()
            return
        self.busy(False)
        self.set_notice('')
        try:
            if job.logged_in:
                self.logged_in = job.logged_in
                self.needs_login = False
                if self.account != self.logged_in:
                    self.account = self.snapshot = None
                    self.rows, self.tags = [], {}
                self.reload(reset=True)
            if job.interruptible and job.stopping.is_set():
                self.set_notice('扫描已取消' if job.logged_in else '操作已取消')
                return
            if job.error:
                if self.operation == 'batch':
                    self.live_id = None
                    self.reload()
                if job.stopping.is_set() or (isinstance(job.error, Problem) and '取消' in str(job.error)):
                    self.set_notice('操作已取消')
                elif self.operation == 'export':
                    self.warning('导出失败，请检查目标文件是否被占用或目录是否可写。')
                else:
                    if self.operation in ('login', 'scan') and '登录' in describe(job.error):
                        self.needs_login = True
                        self.logged_in = None
                        self.reload()
                    self.warning(describe(job.error))
            else:
                callback(job.result)
        except (ValueError, sqlite3.Error) as exc:
            self.storage_warning(exc)

    def closeEvent(self, event):
        if self.job:
            self.closing = True
            self.stop()
            event.ignore()
            return
        if self.demo:
            self.store.close()
        if self.real:
            self.real.close()
        super().closeEvent(event)


def self_test(window):
    try:
        if window.table.model().rowCount() != 26 or window.grab().isNull():
            raise RuntimeError('Rendering failed')
        window.navigate('channel')
        rows = window.table.ordered_rows()
        if not rows or any(d.kind != 'channel' for d in rows):
            raise RuntimeError('Filter failed')
        with tempfile.TemporaryDirectory() as folder:
            for ext in ('json', 'csv', 'xlsx'):
                path = Path(folder) / ('sample.' + ext)
                export_report(path, window.account, rows, window.tags, window.stamp)
                if not path.stat().st_size:
                    raise RuntimeError('Export failed')
        code = 0
    except Exception:
        code = 1
    window.close()
    QApplication.exit(code)


def main():
    app = QApplication([sys.argv[0]])
    setup_style(app)
    smoke = '--self-test' in sys.argv
    try:
        if smoke:
            window = MainWindow(None, demo=True)
            window.setAttribute(Qt.WA_DontShowOnScreen)
        else:
            folder = app_dir()
            lock = QLockFile(str(folder / 'desktop.lock'))
            lock.setStaleLockTime(0)
            if not lock.tryLock(100):
                QMessageBox.information(None, 'TelegTool', '窗口已打开，或当前用户无权写入数据目录。')
                return 1
            window = MainWindow(folder, demo='--demo' in sys.argv)
    except (sqlite3.Error, OSError, ValueError) as exc:
        if not smoke:
            QMessageBox.critical(None, 'TelegTool', f'无法读取本地数据（{type(exc).__name__}），请检查数据目录。')
        return 1
    window.show()
    if smoke:
        QTimer.singleShot(180, lambda: self_test(window))
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
