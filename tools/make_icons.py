"""Draws ``app.svg`` in every size Windows uses, for the program and for project files.

    python tools/make_icons.py

The results are committed, so building the app does not need this. To change the icon, edit or replace
``src/cleanframe/ui/app.svg`` and run it again.
"""

import os
import struct
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).parents[1]
SVG, OUT = ROOT / "src/cleanframe/ui/app.svg", ROOT / "packaging/windows"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def picture(size: int, project: bool) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    area = QRectF(0, 0, size, size)
    if project:  # A sheet of paper with a folded corner, and the icon on it.
        u = size / 256
        page, fold = QPainterPath(), 60 * u
        left, right, top, bottom = 34 * u, 222 * u, 8 * u, 248 * u
        page.moveTo(left, top)
        for x, y in ((right - fold, top), (right, top + fold), (right, bottom), (left, bottom), (left, top)):
            page.lineTo(x, y)
        p.setPen(QPen(QColor("#9aa3af"), max(1.0, 6 * u)))
        p.setBrush(QColor("#f4f6f8"))
        p.drawPath(page)
        corner = QPainterPath()
        corner.moveTo(right - fold, top)
        corner.lineTo(right - fold, top + fold)
        corner.lineTo(right, top + fold)
        p.drawPath(corner)
        area = QRectF(58 * u, 92 * u, 140 * u, 140 * u)
    QSvgRenderer(str(SVG)).render(p, area)
    p.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def write(path: Path, project: bool) -> None:
    pictures = [picture(s, project) for s in SIZES]
    header, offset, entries = struct.pack("<HHH", 0, 1, len(SIZES)), 6 + 16 * len(SIZES), b""
    for size, data in zip(SIZES, pictures, strict=True):
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(pictures))
    print(path, path.stat().st_size)


if __name__ == "__main__":
    app = QGuiApplication([])
    OUT.mkdir(parents=True, exist_ok=True)
    write(OUT / "CleanFrame.ico", False)
    write(OUT / "Project.ico", True)
    (OUT / "Wizard.png").write_bytes(picture(256, False))
