import re
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QGridLayout, QHBoxLayout, QLineEdit,
    QListWidget, QListWidgetItem, QVBoxLayout,
)

from core import Account, Dialog, KIND_LABELS
from settings import Config
from telegram_api import ACTIONS
from ui_kit import button, icon, label


def _body(dialog, title):
    dialog.setWindowTitle(title)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(12)
    layout.addWidget(label(title, 'heading'))
    return layout


def _value(text, width):
    text = str(text)
    widget = label()
    widget.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    widget.setText(widget.fontMetrics().elidedText(' '.join(text.splitlines()), Qt.ElideRight, width))
    widget.setToolTip(f'<qt>{escape(text)}</qt>')
    return widget


def _copy(text, title):
    control = button('', 'copy', 'flat', '复制' + title)
    original = control.icon()
    timer = QTimer(control)
    timer.setSingleShot(True)
    timer.timeout.connect(lambda: control.setIcon(original))

    def copy_text():
        QApplication.clipboard().setText(text)
        control.setIcon(icon('check', '#06744f'))
        timer.start(1200)

    control.clicked.connect(copy_text)
    return control


def _actions(dialog, layout, primary):
    actions = QHBoxLayout()
    actions.addStretch()
    cancel = button('取消')
    cancel.clicked.connect(dialog.reject)
    actions.addWidget(cancel)
    actions.addWidget(primary)
    layout.addLayout(actions)
    return cancel


class SetupDialog(QDialog):
    def __init__(self, config: Config | None, parent=None, *, login: bool = False):
        super().__init__(parent)
        self.config = config
        self.phone = ''
        self.setFixedWidth(428)
        body = _body(self, '登录 Telegram' if login else 'API 设置')

        def field(title, initial=''):
            line = QLineEdit(initial)
            line.setAccessibleName(title)
            group = QVBoxLayout()
            group.setSpacing(4)
            group.addWidget(label(title, 'muted'))
            group.addWidget(line)
            body.addLayout(group)
            return line

        self.api_id = field('API ID', str(config.api_id) if config else '')
        self.api_hash = field('API Hash', config.api_hash if config else '')
        self.api_hash.setEchoMode(QLineEdit.Password)
        self.phone_input = field('手机号（含国家或地区代码）') if login else None
        if login:
            self.phone_input.setPlaceholderText('+86 138 0000 0000')
        if config and login:
            self.phone_input.setFocus()
        address = 'my.telegram.org/apps'
        link = QHBoxLayout()
        link.addWidget(_value(address, 270))
        link.addWidget(_copy(address, 'API 申请地址'))
        link.addStretch()
        body.addLayout(link)
        self.error = label('', 'failure')
        self.error.setWordWrap(True)
        self.error.hide()
        body.addWidget(self.error)
        submit = button('发送验证码' if login else '保存', 'send' if login else 'check', 'primary')
        submit.setDefault(True)
        submit.clicked.connect(self.accept)
        _actions(self, body, submit)

    def accept(self):
        try:
            config = Config.parse(self.api_id.text(), self.api_hash.text())
            if self.phone_input is not None:
                phone = re.sub(r'[\s()-]', '', self.phone_input.text())
                if not re.fullmatch(r'\+[1-9][0-9]{5,14}', phone):
                    self.phone_input.setFocus()
                    raise ValueError('手机号需以 + 和国家或地区代码开头。')
                self.phone = phone
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.config = config
        super().accept()


class DetailDialog(QDialog):
    def __init__(self, row: Dialog, tag: str, parent=None):
        super().__init__(parent)
        self.setFixedWidth(480)
        body = _body(self, '会话详情')
        grid = QGridLayout()
        grid.setVerticalSpacing(7)
        grid.setHorizontalSpacing(14)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)

        def field(title, value, copy=False):
            line = grid.rowCount()
            grid.addWidget(label(title, 'muted'), line, 0)
            grid.addWidget(_value(value, 278), line, 1)
            if copy:
                grid.addWidget(_copy(value, title), line, 2)

        field('名称', row.name, True)
        field('会话 ID', str(row.id), True)
        field('用户名', '@' + row.username if row.username else '无', bool(row.username))
        field('类型', KIND_LABELS.get(row.kind, '其他'))
        field('标签', tag or '未分类')
        if row.kind in ('group', 'supergroup', 'channel'):
            field('可见性', '公开' if row.username else '私有')
            field('订阅数' if row.kind == 'channel' else '成员数',
                  f'{row.members:,}' if row.members is not None else '未知')
        field('未读消息', f'{row.unread:,}')
        field('最后消息', datetime.fromtimestamp(row.last_ts).strftime('%Y-%m-%d %H:%M:%S')
              if row.last_ts is not None else '未知')
        field('状态', '不可用' if row.unavailable else '可用')
        field('通知', {None: '跟随默认', True: '静音', False: '开启'}[row.muted])
        field('归档', '是' if row.archived else '否')
        field('置顶', '是' if row.pinned else '否')
        close_button = button('关闭')
        close_button.clicked.connect(self.accept)
        close_button.setDefault(True)
        body.addWidget(close_button, alignment=Qt.AlignRight)


class PreviewDialog(QDialog):
    def __init__(self, action: str, account: Account, rows: list[Dialog], demo: bool, parent=None):
        super().__init__(parent)
        verb = ACTIONS[action]
        self.resize(508, 430)
        self.setMinimumSize(460, 340)
        body = _body(self, f'{verb} {len(rows)} 个会话')
        account_info = QHBoxLayout()
        account_info.addWidget(label('离线预览' if demo else 'Telegram 账号', 'demo' if demo else 'muted'))
        account_info.addWidget(_value(account.name, 166))
        account_info.addStretch()
        account_info.addWidget(label(f'ID {account.id}', 'muted'))
        body.addLayout(account_info)
        scope = '仅更新本地示例数据。' if demo else '将修改此账号下列会话的设置，并同步到 Telegram。'
        body.addWidget(label(scope, 'muted'))
        self.targets = QListWidget()
        self.targets.setSelectionMode(QAbstractItemView.NoSelection)
        self.targets.setUniformItemSizes(True)
        self.targets.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.targets.setTextElideMode(Qt.ElideRight)
        self.targets.setSpacing(3)
        for row in rows:
            kind = KIND_LABELS.get(row.kind, '其他')
            text = f'{kind}    {row.name}    ID {row.id}'
            item = QListWidgetItem(' '.join(text.splitlines()), self.targets)
            item.setToolTip(f'<qt>{escape(text)}</qt>')
        body.addWidget(self.targets, 1)
        confirm = button('确认' + verb, 'check', 'primary')
        confirm.setEnabled(bool(rows))
        confirm.clicked.connect(self.accept)
        cancel = _actions(self, body, confirm)
        cancel.setDefault(True)
        cancel.setFocus()
