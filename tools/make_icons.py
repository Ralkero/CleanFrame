"""Draws ``app.png`` in every size Windows uses, for the program and for project files.

    python tools/make_icons.py [NEW_PICTURE]

The results are committed, so building the app does not need this. To change the icon, give a large square picture with
a transparent background. Its empty border is trimmed and it becomes ``src/cleanframe/ui/app.png``.
"""

import os
import struct
import sys
from pathlib import Path

import cv2
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen

ROOT = Path(__file__).parents[1]
PICTURE, OUT = ROOT / "src/cleanframe/ui/app.png", ROOT / "packaging/windows"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SIDE, MARGIN = 512, 6  # Of ``app.png``.


def take(source: Path) -> None:
    """Trim the picture, and clean its edge of faint pixels and of the colour it had been cut out from."""
    image = cv2.imdecode(np.fromfile(source, np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None or image.ndim != 3 or image.shape[2] != 4:
        sys.exit("This needs a picture with a transparent background.")
    alpha = np.clip((image[..., 3].astype(np.float32) - 8) / 232, 0, 1)
    inside = cv2.erode((alpha >= 1).astype(np.uint8), np.ones((5, 5), np.uint8), borderValue=0)
    _, near = cv2.distanceTransformWithLabels(1 - inside, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    colours = np.zeros((near.max() + 1, 3), np.float32)
    colours[near[inside > 0]] = image[inside > 0][:, :3]
    colour = np.where((alpha >= 1)[..., None], image[..., :3], colours[near])
    ys, xs = np.where(alpha > 0.5)
    left, top, right, bottom = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    premultiplied = np.dstack([colour * alpha[..., None], alpha * 255])[top:bottom, left:right].astype(np.float32)
    scale = (SIDE - 2 * MARGIN) / max(right - left, bottom - top)
    size = round((right - left) * scale), round((bottom - top) * scale)
    small = cv2.resize(premultiplied, size, interpolation=cv2.INTER_AREA)
    result = np.zeros((SIDE, SIDE, 4), np.float32)
    x, y = (SIDE - size[0]) // 2, (SIDE - size[1]) // 2
    result[y : y + size[1], x : x + size[0]] = small
    result[..., :3] /= np.maximum(result[..., 3:], 1) / 255
    done = cv2.imencode(".png", np.clip(result.round(), 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])[1]
    PICTURE.write_bytes(done.tobytes())
    print(PICTURE, PICTURE.stat().st_size)


def picture(size: int, project: bool) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    area = QRect(0, 0, size, size)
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
        area = QRect(round(58 * u), round(92 * u), round(140 * u), round(140 * u))
    small = QImage(str(PICTURE)).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    p.drawImage(area.topLeft(), small.scaled(area.size(), mode=Qt.TransformationMode.SmoothTransformation))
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
    if len(sys.argv) > 1:
        take(Path(sys.argv[1]))
    OUT.mkdir(parents=True, exist_ok=True)
    write(OUT / "CleanFrame.ico", False)
    write(OUT / "Project.ico", True)
    (OUT / "Wizard.png").write_bytes(picture(256, False))
