from collections import Counter
from datetime import datetime
from html import escape
from sqlite3 import Error as DatabaseError

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QSizePolicy, QTableView, QVBoxLayout,
)

from core import Dialog, KIND_LABELS, compare
from history import Snapshot, Store


class _HistoryRows(QAbstractTableModel):
    colors = {'新增': '#06744f', '变更': '#1764ac', '移除': '#a73834'}

    def __init__(self, parent):
        super().__init__(parent)
        self.rows: list[tuple[str, Dialog, str]] = []
        self.single = False

    def replace(self, rows, single=False):
        self.beginResetModel()
        self.rows = rows
        self.single = single
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 4

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if self.single:
                return ('未读数', '会话名称', '类型', '最后消息')[section]
            return ('状态', '会话名称', '类型', '变更字段')[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        status, row, detail = self.rows[index.row()]
        col = index.column()
        if role == Qt.ForegroundRole and col == 0 and not self.single:
            return QColor(self.colors[status])
        if role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        if col == 0:
            text = str(row.unread) if self.single else status
        elif col == 1:
            text = row.name
            if role == Qt.ToolTipRole:
                text += f'  @{row.username}' if row.username else f'  ID {row.id}'
        elif col == 2:
            text = KIND_LABELS[row.kind]
        elif self.single:
            text = datetime.fromtimestamp(row.last_ts).strftime('%Y-%m-%d %H:%M') if row.last_ts is not None else '未知'
        else:
            text = detail if status == '变更' else '全部字段'
        return f'<qt>{escape(text)}</qt>' if role == Qt.ToolTipRole else text


class HistoryDialog(QDialog):
    def __init__(self, store: Store, current_id: int | None, parent=None):
        super().__init__(parent)
        self.store = store
        self.chosen: int | None = None
        self.setWindowTitle('扫描历史')
        self.setMinimumSize(650, 450)
        self.resize(790, 530)
        self.setStyleSheet('HistoryDialog { background: white; }')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        top = QHBoxLayout()
        title = QLabel('扫描历史')
        title.setObjectName('heading')
        top.addWidget(title)
        top.addStretch()
        top.addWidget(QLabel('账号'))
        self.account = QComboBox()
        self.account.setAccessibleName('账号')
        self.account.setFixedWidth(225)
        top.addWidget(self.account)
        layout.addLayout(top)

        controls = QHBoxLayout()
        controls.setSpacing(16)
        self.before, self.target = QComboBox(), QComboBox()
        for text, combo in [('基准记录', self.before), ('目标记录', self.target)]:
            group = QVBoxLayout()
            group.setSpacing(5)
            label = QLabel(text)
            label.setObjectName('muted')
            group.addWidget(label)
            combo.setAccessibleName(text)
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            group.addWidget(combo)
            controls.addLayout(group, 1)
        layout.addLayout(controls)

        self.summary = QLabel()
        self.summary.setObjectName('muted')
        layout.addWidget(self.summary)
        self.table = QTableView()
        self.model = _HistoryRows(self.table)
        self.table.setModel(self.model)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 86)
        self.table.setColumnWidth(2, 110)
        layout.addWidget(self.table, 1)

        footer = QHBoxLayout()
        footer.addStretch()
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.open_button = QPushButton('查看记录')
        self.open_button.setObjectName('primary')
        self.open_button.setDefault(True)
        self.open_button.clicked.connect(self._open)
        footer.addWidget(self.open_button)
        layout.addLayout(footer)

        self.scans: dict[int, list[Snapshot]] = {}
        selected = None
        for snap in store.snapshots():
            account = snap.account
            if account.id not in self.scans:
                self.scans[account.id] = []
                name = f'{account.name}  @{account.username}' if account.username else f'{account.name}  {account.id}'
                self.account.addItem(name, account.id)
            self.scans[account.id].append(snap)
            if snap.id == current_id:
                selected = account.id
        if selected is not None:
            self.account.setCurrentIndex(self.account.findData(selected))
        self.account.currentIndexChanged.connect(self._account_changed)
        self.target.currentIndexChanged.connect(self._target_changed)
        self.before.currentIndexChanged.connect(self._refresh)
        self._account_changed()

    @staticmethod
    def _scan_label(snap: Snapshot) -> str:
        date = datetime.fromtimestamp(snap.timestamp).strftime('%Y-%m-%d %H:%M:%S')
        return f'{date}    {snap.total} 个会话    #{snap.id}'

    def _account_changed(self):
        self.account.setToolTip(f'<qt>{escape(self.account.currentText())}</qt>')
        with QSignalBlocker(self.target):
            self.target.clear()
            for snap in self.scans.get(self.account.currentData(), []):
                self.target.addItem(self._scan_label(snap), snap.id)
        self._target_changed()

    def _target_changed(self):
        # Limit the baseline to scans preceding the target, including same-second scans.
        scans = self.scans.get(self.account.currentData(), [])
        older = scans[self.target.currentIndex() + 1:]
        with QSignalBlocker(self.before):
            self.before.clear()
            for snap in older:
                self.before.addItem(self._scan_label(snap), snap.id)
            if not older:
                self.before.addItem('暂无更早记录')
            self.before.setEnabled(bool(older))
        self._refresh()

    def _refresh(self):
        target = self.target.currentData()
        self.open_button.setEnabled(False)
        if target is None:
            self.model.replace([])
            self.summary.setText('暂无扫描记录')
            return
        baseline = self.before.currentData()
        try:
            rows = self.store.load(target)
            if baseline is None:
                self.model.replace([('', row, '') for row in rows], single=True)
                self.summary.setText(f'共 {len(rows)} 个会话')
            else:
                changes = compare(self.store.load(baseline), rows)
                counts = Counter(status for status, _, _ in changes)
                self.model.replace(changes)
                self.summary.setText('    '.join(f'{key} {counts[key]}' for key in self.model.colors)
                                     if changes else '两次扫描的会话没有变化')
        except (ValueError, DatabaseError):
            self.model.replace([])
            self.summary.setText('记录读取失败，请选择其他记录。')
            return
        self.open_button.setEnabled(True)

    def _open(self):
        self.chosen = self.target.currentData()
        self.accept()
