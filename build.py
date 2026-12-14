"""Build the Windows desktop executable with the project's virtual environment."""

import os
from pathlib import Path
import struct
import subprocess
import sys

from PySide6.QtCore import QBuffer, QByteArray, QCoreApplication, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
ICONS = ROOT / "assets" / "icons"
APP_ICON = BUILD / "app.ico"


def make_icon() -> None:
    source = (ICONS / "send.svg").read_bytes().replace(b"currentColor", b"#FFFFFF")
    renderer = QSvgRenderer(QByteArray(source))
    if not renderer.isValid():
        raise ValueError("Invalid Lucide send.svg")

    image = QImage(1024, 1024, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0878BC"))
        painter.drawRoundedRect(QRectF(0, 0, 1024, 1024), 218, 218)
        renderer.render(painter, QRectF(160, 160, 704, 704))

    # A Windows ICO stores a directory followed by one PNG per display size.
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    directory = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    pixels = bytearray()
    for size in sizes:
        frame = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
        png = QBuffer()
        png.open(QIODevice.OpenModeFlag.WriteOnly)
        if not frame.save(png, "PNG"):
            raise OSError("Failed to encode app icon")
        data = bytes(png.data())
        offset = 6 + 16 * len(sizes) + len(pixels)
        dimension = size if size < 256 else 0
        directory.extend(struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32,
                                     len(data), offset))
        pixels.extend(data)
    APP_ICON.write_bytes(directory + pixels)


def main() -> None:
    app = QCoreApplication(sys.argv)
    BUILD.mkdir(exist_ok=True)
    make_icon()
    command = [
        sys.executable, "-m", "PyInstaller", "--onefile", "--windowed",
        "--name", "TelegTool", "--noconfirm", "--noupx",
        "--specpath", str(BUILD), "--workpath", str(BUILD / "work"),
        "--distpath", str(ROOT / "dist"), "--icon", str(APP_ICON),
        "--add-data", f"{APP_ICON}:assets",
        "--add-data", f"{ICONS / 'LICENSE'}:assets/icons",
        "--add-data", f"{ICONS / '*.svg'}:assets/icons",
        "--exclude-module", "tests", str(ROOT / "desktop.py"),
    ]
    env = os.environ.copy()
    env.update(PYINSTALLER_CONFIG_DIR=str(BUILD), TEMP=str(BUILD), TMP=str(BUILD),
               PYTHONDONTWRITEBYTECODE="1")
    subprocess.run(command, cwd=ROOT, env=env, check=True)


if __name__ == "__main__":
    main()
