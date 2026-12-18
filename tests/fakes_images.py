"""Generated images for the fake server (posters, stills, backdrops)."""

from __future__ import annotations

import zlib

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter


def fake_image(url: str) -> bytes:
    kind = "Backdrop" if "/Backdrop" in url else "Primary"
    seed = zlib.crc32(url.split("?")[0].encode())
    is_episode = "tag=ep" in url
    w, h = (480, 270) if kind == "Backdrop" or is_episode else (300, 450)
    img = QImage(w, h, QImage.Format.Format_RGB32)
    p = QPainter(img)
    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0, QColor.fromHsl(seed % 360, 120, 90))
    grad.setColorAt(1, QColor.fromHsl((seed // 7) % 360, 140, 30))
    p.fillRect(0, 0, w, h, grad)
    p.setPen(QColor(255, 255, 255, 60))
    for i in range(6):
        r = 40 + (seed >> i) % 120
        p.drawEllipse(QRectF((seed >> (i + 3)) % w, (seed >> (i + 5)) % h, r, r))
    p.setPen(QColor(255, 255, 255, 220))
    font = QFont()
    font.setPixelSize(22)
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(10, h - 60, w - 20, 50), int(Qt.AlignmentFlag.AlignLeft), kind.upper())
    p.end()
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG", 85)
    return bytes(data.data())
