from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QPushButton


ASSETS = Path(__file__).resolve().parent / 'assets'
BLUE = '#0878bc'
INK = '#172f44'
SOFT = '#51697b'


@lru_cache(maxsize=160)
def icon(name: str, color: str = SOFT, size: int = 18) -> QIcon:
    source = (ASSETS / 'icons' / (name + '.svg')).read_bytes()
    svg = QSvgRenderer(source.replace(b'currentColor', color.encode()))
    pixels = QPixmap(size * 2, size * 2)
    pixels.fill(Qt.transparent)
    with QPainter(pixels) as painter:
        svg.render(painter)
    pixels.setDevicePixelRatio(2.0)
    return QIcon(pixels)


def label(text='', style=''):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    return widget


def button(text, symbol='', style='', tooltip=''):
    widget = QPushButton(text)
    widget.setObjectName(style)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    if symbol:
        color = {'primary': '#ffffff', 'link': BLUE}.get(style, SOFT)
        widget.setIcon(icon(symbol, color, 17))
        widget.setIconSize(QSize(17, 17))
    if tooltip:
        widget.setToolTip(tooltip)
        widget.setAccessibleName(tooltip)
    if not text:
        widget.setFixedSize(34, 34)
    return widget


def combo(options, title):
    widget = QComboBox()
    for text, key in options:
        widget.addItem(text, key)
    widget.setAccessibleName(title)
    widget.setToolTip(title)
    widget.setCursor(Qt.PointingHandCursor)
    return widget


class NavButton(QPushButton):
    def __init__(self, text, symbol):
        super().__init__()
        self.setAccessibleName(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName('nav')
        self.setFixedHeight(40)
        self.setCheckable(True)
        self.symbol = symbol
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(11)
        self.image = label()
        self.caption = label(text)
        self.number = label('', 'small')
        for child in (self.image, self.caption, self.number):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
            layout.addWidget(child, int(child == self.caption))
        self.toggled.connect(self._set_color)
        self._set_color(False)

    def _set_color(self, selected):
        color = '#0566a4' if selected else SOFT
        self.image.setPixmap(icon(self.symbol, color, 18).pixmap(18, 18))
        self.caption.setStyleSheet(f'color: {color if selected else INK}; font-weight: {600 if selected else 400}')
        self.number.setStyleSheet(f'color: {color}')


def setup_style(app: QApplication):
    app.setStyle('Fusion')
    app.setApplicationName('TelegTool')
    palette = app.style().standardPalette()
    for role, color in ((QPalette.Window, '#ffffff'), (QPalette.Base, '#ffffff'),
                        (QPalette.Text, INK), (QPalette.WindowText, INK), (QPalette.Button, '#ffffff'),
                        (QPalette.ButtonText, INK), (QPalette.Highlight, BLUE),
                        (QPalette.HighlightedText, '#ffffff'), (QPalette.PlaceholderText, '#607586')):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    font = QFont('Microsoft YaHei UI')
    font.setPixelSize(13)
    app.setFont(font)
    app.setWindowIcon(QIcon(str(ASSETS / 'app.ico')) if (ASSETS / 'app.ico').exists() else icon('send', BLUE, 32))
    arrow = (ASSETS / 'icons' / 'chevron-down.svg').as_posix()
    app.setStyleSheet(STYLE.replace('ARROW_PATH', arrow))


STYLE = '''
QMainWindow, QDialog, QMessageBox { background: white; }
QLabel { color: #172f44; background: transparent; }
QLabel#heading { font-size: 20px; font-weight: 600; }
QLabel#brand { font-size: 16px; font-weight: 600; }
QLabel#muted, QLabel#small { color: #51697b; font-size: 12px; }
QLabel#group { color: #536c80; font-size: 12px; padding: 10px 12px 5px; }
QLabel#failure { color: #ae3437; }
QLabel#demo { color: #8c520f; background: #fff1d8; padding: 3px 8px; border-radius: 4px; font-size: 12px; }
QWidget#sidebar { background: #f2f6fa; border-right: 1px solid #e0e8ee; }
QWidget#footer { background: #f8fafc; border-top: 1px solid #e2e9ee; }
QWidget#selection { background: #ebf6ff; border-top: 1px solid #cfe5f7; }
QPushButton { background: #ffffff; color: #213e54; border: 1px solid #cfdbe4;
  border-radius: 6px; padding: 0 13px; min-height: 32px; }
QPushButton:hover { background: #f0f7fc; border-color: #8dbad6; }
QPushButton:pressed { background: #dcecf8; }
QPushButton:disabled { color: #8b9ba8; background: #f6f8fa; border-color: #e0e7ed; }
QPushButton#primary { background: #0878bc; border-color: #0878bc; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #0669a7; }
QPushButton#primary:pressed { background: #075788; }
QPushButton#primary:disabled { background: #89adc4; border-color: #89adc4; }
QPushButton#nav, QPushButton#flat, QPushButton#link { background: transparent; border: 1px solid transparent; padding: 0 5px; }
QPushButton#nav:hover, QPushButton#flat:hover, QPushButton#link:hover { background: #e4edf5; }
QPushButton#nav:checked { background: #d8edfc; }
QPushButton#link { color: #076daa; }
QPushButton:focus, QPushButton#flat:focus, QPushButton#nav:focus, QPushButton#link:focus { border-color: #2888c0; }
QPushButton::menu-indicator { image: none; width: 0; }
QLineEdit, QComboBox { background: white; color: #172f44; border: 1px solid #cfdbe4;
  border-radius: 6px; min-height: 32px; padding: 0 10px; selection-background-color: #0878bc; }
QComboBox { padding-right: 24px; }
QComboBox::drop-down { border: none; width: 25px; }
QComboBox::down-arrow { image: url(ARROW_PATH); width: 14px; height: 14px; }
QLineEdit:hover, QComboBox:hover { border-color: #88afc8; }
QLineEdit:focus, QComboBox:focus { border-color: #0878bc; }
QLineEdit:disabled, QComboBox:disabled { background: #f4f7fa; color: #758897; }
QMenu, QComboBox QAbstractItemView { background: white; color: #172f44; padding: 4px;
  border: 1px solid #d6dfe7; selection-background-color: #e6f3fc; selection-color: #0a598c; }
QMenu::item { padding: 8px 22px 8px 12px; }
QMenu::item:selected { background: #e6f3fc; color: #0a598c; }
QMenu::item:disabled { color: #91a1ac; }
QMenu::separator { height: 1px; background: #e0e8ee; margin: 5px; }
QTableView, QListWidget { background: white; border: none; color: #172f44;
  selection-background-color: #e1f1fc; selection-color: #172f44; }
QTableView::item { padding: 0 6px; border-bottom: 1px solid #eaf0f4; }
QTableView::item:hover { background: #f3f8fc; }
QHeaderView { background: #f4f7fa; }
QHeaderView::section { color: #4d6275; font-size: 12px; background: #f4f7fa;
  padding: 0 6px; min-height: 36px; border: none; border-bottom: 1px solid #e0e8ee; }
QHeaderView::section:hover { background: #e9f0f6; }
QToolTip { background: #172f44; color: white; padding: 4px 6px; border: none; }
'''
