from datetime import datetime
from html import escape
from zlib import crc32

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHeaderView, QStyle, QStyledItemDelegate,
    QStyleOptionButton, QTableView,
)

from core import Dialog, KIND_LABELS, topic
from ui_kit import icon


_LABELS = ('', '会话名称', '类型', '标签', '未读', '最后消息')
_COLORS = {
    '工作': ('#e5f2ff', '#1164a5'), '学习': ('#ddf5ea', '#08714e'),
    '资讯': ('#ffefda', '#975000'), '娱乐': ('#ffe7ee', '#aa335d'),
    '资源': ('#eee9ff', '#6842a5'), '未分类': ('#edf1f5', '#51697b'),
}
_AVATARS = tuple(_COLORS.values())[:-1] + (('#dff3f7', '#16677b'),)
_STATUS = (('pinned', 'pin', '置顶'), ('muted', 'bell-off', '静音'),
           ('archived', 'archive', '已归档'), ('unavailable', 'circle-alert', '已失效'))


def _subtitle(row):
    if row.username:
        return '@' + row.username
    if row.kind in ('group', 'supergroup', 'channel'):
        scope = '私有频道' if row.kind == 'channel' else '私有群组'
        if row.members is not None:
            unit = '订阅' if row.kind == 'channel' else '成员'
            return f'{row.members:,} {unit} · {scope}'
        return scope
    return ''


class _Rows(QAbstractTableModel):
    checked_changed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []
        self.checked = set()
        self.tags = {}
        self.sorting = (5, Qt.DescendingOrder)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(_LABELS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                return _LABELS[section]
            if role == Qt.TextAlignmentRole and section == 1:
                return Qt.AlignLeft | Qt.AlignVCenter

    def flags(self, index):
        flags = super().flags(index)
        return flags | Qt.ItemIsUserCheckable if index.column() == 0 else flags

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = self.rows[index.row()], index.column()
        if role == Qt.CheckStateRole and col == 0:
            return Qt.Checked if row.id in self.checked else Qt.Unchecked
        if role not in (Qt.DisplayRole, Qt.ToolTipRole, Qt.AccessibleTextRole):
            return None
        if col == 0:
            text = '选择 ' + row.name if role == Qt.AccessibleTextRole else ''
        elif col == 1:
            text = row.name
            if role == Qt.ToolTipRole:
                details = [row.name, _subtitle(row), f'ID {row.id}']
                details.extend(label for field, _, label in _STATUS if getattr(row, field))
                text = '  '.join(filter(None, details))
        elif col == 2:
            text = KIND_LABELS.get(row.kind, '其他')
        elif col == 3:
            text = self.tags[row.id]
        elif col == 4:
            text = str(row.unread)
        elif row.last_ts is None:
            text = '未知'
        else:
            when = datetime.fromtimestamp(row.last_ts)
            age = (self.today - when.date()).days
            pattern = {0: '今天 %H:%M', 1: '昨天 %H:%M'}.get(age, '%Y-%m-%d')
            text = when.strftime('%Y-%m-%d %H:%M' if role == Qt.ToolTipRole else pattern)
        return f'<qt>{escape(text)}</qt>' if text and role == Qt.ToolTipRole else text

    def setData(self, index, value, role=Qt.EditRole):
        if not index.isValid() or index.column() != 0 or role != Qt.CheckStateRole:
            return False
        key = self.rows[index.row()].id
        on = value in (Qt.Checked, Qt.Checked.value)
        if on == (key in self.checked):
            return False
        (self.checked.add if on else self.checked.discard)(key)
        self.dataChanged.emit(index, self.index(index.row(), 5))
        self.checked_changed.emit()
        return True

    def sort(self, column, order=Qt.AscendingOrder):
        if column < 1:
            return
        self.beginResetModel()
        self.sorting = column, order
        self._sort_rows()
        self.endResetModel()

    def _sort_rows(self):
        column, order = self.sorting
        descending = order == Qt.DescendingOrder
        key = (None, lambda d: d.name.casefold(), lambda d: KIND_LABELS.get(d.kind, '其他'),
               lambda d: self.tags[d.id].casefold(), lambda d: d.unread,
               lambda d: (d.last_ts is not None if descending else d.last_ts is None, d.last_ts))
        self.rows.sort(key=key[column], reverse=descending)

    def replace(self, rows, tags, now):
        changed = bool(self.checked)
        self.beginResetModel()
        self.checked.clear()
        self.today = datetime.fromtimestamp(now).date()
        self.tags = {d.id: tags.get(d.id) or topic(d) for d in rows}
        self.rows = list(rows)
        self._sort_rows()
        self.endResetModel()
        if changed:
            self.checked_changed.emit()


class _Delegate(QStyledItemDelegate):
    def __init__(self, table):
        super().__init__(table)
        self.small = QFont(table.font())
        self.small.setPixelSize(12)
        self.bold = QFont(table.font())
        self.bold.setWeight(QFont.DemiBold)
        self.icons = {field: icon(name, '#ac4141' if field == 'unavailable' else '#62798b', 14)
                      for field, name, _ in _STATUS}

    def editorEvent(self, event, model, option, index):
        # The entire checkbox column is a target, handled by the table's clicked signal.
        return False

    def paint(self, painter, option, index):
        model, col, rect = index.model(), index.column(), option.rect
        row = model.rows[index.row()]
        checked = row.id in model.checked
        selected = option.state & QStyle.State_Selected
        hover = option.state & QStyle.State_MouseOver
        painter.save()
        painter.setClipRect(rect)
        painter.fillRect(rect, QColor('#e5f3ff' if checked or selected else '#f5f9fd' if hover else '#ffffff'))
        painter.setFont(option.font)
        painter.setPen(QColor('#51697b'))
        if col == 0:
            check = QStyleOptionButton()
            check.rect = QRect(0, 0, 16, 16)
            check.rect.moveCenter(rect.center())
            check.state = QStyle.State_Enabled | (QStyle.State_On if checked else QStyle.State_Off)
            option.widget.style().drawPrimitive(QStyle.PE_IndicatorCheckBox, check, painter, option.widget)
        elif col == 1:
            self._identity(painter, rect, row)
        elif col == 3:
            tag = model.tags[row.id]
            bg, fg = _COLORS.get(tag, ('#e4f3f5', '#186475'))
            painter.setFont(self.small)
            text = painter.fontMetrics().elidedText(tag, Qt.ElideRight, rect.width() - 22)
            box = QRect(0, 0, painter.fontMetrics().horizontalAdvance(text) + 16, 22)
            box.moveCenter(rect.center())
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor(bg))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(box, 5, 5)
            painter.setPen(QColor(fg))
            painter.drawText(box, Qt.AlignCenter, text)
        else:
            if col == 4 and row.unread:
                painter.setFont(self.bold)
                painter.setPen(QColor('#0878bc'))
            text = painter.fontMetrics().elidedText(index.data(), Qt.ElideRight, rect.width() - 4)
            painter.drawText(rect, Qt.AlignCenter, text)
        painter.fillRect(rect.left(), rect.bottom(), rect.width(), 1, QColor('#eaf0f4'))
        painter.restore()

    def _identity(self, painter, rect, row):
        bg, fg = _AVATARS[crc32(str(row.id).encode()) % len(_AVATARS)]
        avatar = QRect(rect.left() + 2, rect.center().y() - 16, 34, 34)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawEllipse(avatar)
        painter.setPen(QColor(fg))
        painter.setFont(self.bold)
        initial = next((c for c in row.name if c.isalnum()), '?')
        painter.drawText(avatar, Qt.AlignCenter, initial.upper()[:1])

        subtitle = _subtitle(row)
        marks = [image for field, image in self.icons.items() if getattr(row, field)]
        x, y = avatar.right() + 11, rect.top() + (5 if subtitle else 15)
        width = max(0, rect.right() - x - 8)
        title = painter.fontMetrics().elidedText(row.name, Qt.ElideRight, max(0, width - len(marks) * 18))
        painter.setPen(QColor('#172f44'))
        painter.drawText(QRect(x, y, width, 21), Qt.AlignLeft | Qt.AlignVCenter, title)
        pos = x + painter.fontMetrics().horizontalAdvance(title) + 5
        for image in marks:
            image.paint(painter, QRect(pos, y + 4, 14, 14))
            pos += 18
        if subtitle:
            painter.setPen(QColor('#51697b'))
            painter.setFont(self.small)
            detail = painter.fontMetrics().elidedText(subtitle, Qt.ElideRight, width)
            painter.drawText(QRect(x, y + 20, width, 19), Qt.AlignLeft | Qt.AlignVCenter, detail)


class _SelectAll(QCheckBox):
    def hitButton(self, pos):
        return self.rect().contains(pos)


class DialogTable(QTableView):
    selection_updated = Signal()
    opened = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAccessibleName('会话列表')
        font = QFont('Microsoft YaHei UI')
        font.setPixelSize(13)
        self.setFont(font)
        self._data = _Rows(self)
        self.setModel(self._data)
        self.setItemDelegate(_Delegate(self))
        self.setShowGrid(False)
        self.setMouseTracking(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(52)
        header = self.horizontalHeader()
        header.setFixedHeight(38)
        header.setMinimumSectionSize(36)
        header.setSectionResizeMode(QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setHighlightSections(False)
        header.setSortIndicator(5, Qt.DescendingOrder)
        self.setSortingEnabled(True)
        self._all = _SelectAll(header.viewport())
        self._all.setFixedSize(44, 38)
        self._all.setStyleSheet('QCheckBox { padding-left: 15px; } '
                                'QCheckBox::indicator:unchecked { background: white; '
                                'border: 1px solid #879dad; border-radius: 2px; }')
        self._all.setAccessibleName('全选会话')
        self._all.setToolTip('全选 / 取消全选')
        self._all.setEnabled(False)
        self._all.clicked.connect(lambda: self.check_all(len(self._data.checked) != len(self._data.rows)))
        self.clicked.connect(lambda i: self._toggle(i) if i.column() == 0 else None)
        self.doubleClicked.connect(lambda i: self.opened.emit(self._data.rows[i.row()]) if i.column() else None)
        self._data.checked_changed.connect(self._sync_check)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = self.viewport().width()
        for col, portion, low, high in ((0, 0, 44, 44), (2, .14, 84, 144), (3, .14, 80, 140),
                                        (4, .105, 68, 110), (5, .185, 118, 182)):
            self.setColumnWidth(col, min(high, max(low, round(width * portion))))

    def keyPressEvent(self, event):
        index = self.currentIndex()
        if index.isValid() and event.key() == Qt.Key_Space:
            self._toggle(index.siblingAtColumn(0))
        elif index.isValid() and event.key() in (Qt.Key_Enter, Qt.Key_Return):
            self.opened.emit(self._data.rows[index.row()])
        else:
            super().keyPressEvent(event)

    def _toggle(self, index):
        state = Qt.Unchecked if index.data(Qt.CheckStateRole) == Qt.Checked else Qt.Checked
        self._data.setData(index, state, Qt.CheckStateRole)

    def _sync_check(self):
        count, total = len(self._data.checked), len(self._data.rows)
        self._all.setEnabled(bool(total))
        self._all.setCheckState(Qt.Unchecked if not count else Qt.Checked if count == total else Qt.PartiallyChecked)
        self.selection_updated.emit()

    def set_rows(self, rows: list[Dialog], tags: dict[int, str], now: int):
        self._data.replace(rows, tags, now)
        self._all.setEnabled(bool(rows))

    def ordered_rows(self) -> list[Dialog]:
        return list(self._data.rows)

    def checked_rows(self) -> list[Dialog]:
        return [d for d in self._data.rows if d.id in self._data.checked]

    def check_all(self, on: bool):
        model = self._data
        selected = {d.id for d in model.rows} if on else set()
        if model.checked != selected:
            model.checked = selected
            model.dataChanged.emit(model.index(0, 0), model.index(len(model.rows) - 1, 5))
            self._sync_check()
