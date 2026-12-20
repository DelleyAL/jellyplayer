"""Draw the app icon: assets/jellyplayer.ico (PNG images, 16 to 256 px) and the web icons.

Run: .venv\\Scripts\\python scripts\\make_icon.py
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPolygonF

SIZES = (16, 24, 32, 48, 64, 128, 256)
OUT = Path(__file__).resolve().parent.parent / "assets" / "jellyplayer.ico"


def draw(size: int, *, full: bool = False) -> QImage:
    """`full`: opaque square without margin (iOS and Android round the corners)."""
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    margin = 0.0 if full else s * 0.04
    rect = QRectF(margin, margin, s - 2 * margin, s - 2 * margin)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#7b5cff"))  # violet -> blue, like a jellyfish glow
    grad.setColorAt(1.0, QColor("#00a4dc"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    if full:
        p.drawRect(rect)
    else:
        p.drawRoundedRect(rect, s * 0.22, s * 0.22)
    # play triangle, optically centred
    c = s / 2
    h = s * 0.42
    tri = QPolygonF([
        QPointF(c - h * 0.36, c - h / 2),
        QPointF(c - h * 0.36, c + h / 2),
        QPointF(c + h * 0.52, c),
    ])
    p.setBrush(QColor("white"))
    p.drawPolygon(tri)
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data.data())


def write_ico(images: list[tuple[int, bytes]], out: Path) -> None:
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        dim = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(header + entries + blobs)


def main() -> int:
    _app = QGuiApplication(sys.argv)
    write_ico([(n, png_bytes(draw(n))) for n in SIZES], OUT)
    draw(256).save(str(OUT.with_suffix(".png")))
    # Web app (iPhone / iPad Home Screen, Android TV WebView)
    web = OUT.parent.parent / "web" / "icons"
    web.mkdir(parents=True, exist_ok=True)
    draw(180, full=True).save(str(web / "apple-touch-icon.png"))
    draw(192).save(str(web / "icon-192.png"))
    draw(512, full=True).save(str(web / "icon-512.png"))
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
