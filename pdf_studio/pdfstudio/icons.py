"""Icone dei documenti: PDF normale e file firmato digitalmente (.p7m).

Le stesse immagini servono dentro il programma (schede, file recenti) e, salvate in
``assets/*.ico`` da ``tools/make_icons.py``, come icone dei file in Esplora risorse.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

PDF_RED = QColor("#c62828")
SIGNED_BLUE = QColor("#1f4e9c")
SEAL_GREEN = QColor("#2e7d32")


def _page(p: QPainter, s: float) -> QRectF:
    """Foglio bianco con l'angolo piegato; ritorna il rettangolo del foglio."""
    r = QRectF(s * 0.16, s * 0.04, s * 0.68, s * 0.92)
    fold = s * 0.2
    path = QPainterPath()
    path.moveTo(r.left(), r.top())
    path.lineTo(r.right() - fold, r.top())
    path.lineTo(r.right(), r.top() + fold)
    path.lineTo(r.right(), r.bottom())
    path.lineTo(r.left(), r.bottom())
    path.closeSubpath()
    p.setPen(QPen(QColor("#9aa0a6"), max(1.0, s / 64)))
    p.setBrush(QColor("white"))
    p.drawPath(path)
    corner = QPolygonF([QPointF(r.right() - fold, r.top()), QPointF(r.right() - fold, r.top() + fold),
                        QPointF(r.right(), r.top() + fold)])
    p.setBrush(QColor("#dfe3e8"))
    p.drawPolygon(corner)
    # Righe di testo stilizzate
    if s >= 32:
        p.setPen(QPen(QColor("#c4c9cf"), max(1.0, s / 48)))
        for k in range(3):
            y = r.top() + s * (0.30 + 0.09 * k)
            p.drawLine(QPointF(r.left() + s * 0.08, y), QPointF(r.right() - s * (0.08 if k else 0.22), y))
    return r


def _band(p: QPainter, s: float, r: QRectF, text: str, color: QColor) -> None:
    band = QRectF(r.left() - s * 0.06, s * 0.58, r.width() + s * 0.12, s * 0.22)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(band, s * 0.03, s * 0.03)
    if s < 24:
        return  # nelle icone piccolissime la scritta sarebbe illeggibile: basta il colore
    font = QFont("Arial")
    font.setBold(True)
    font.setPixelSize(max(6, int(s * (0.16 if len(text) <= 3 else 0.13))))
    p.setFont(font)
    p.setPen(QColor("white"))
    p.drawText(band, Qt.AlignCenter, text)


def _seal(p: QPainter, s: float) -> None:
    """Sigillo verde con segno di spunta: firma digitale."""
    small = s < 24
    c = QPointF(s * 0.70, s * 0.36) if small else QPointF(s * 0.74, s * 0.30)
    rad = s * (0.30 if small else 0.24)
    p.setPen(QPen(QColor("white"), max(1.0, s / 32)))
    p.setBrush(SEAL_GREEN)
    # Rosetta a 12 punte
    pts = []
    for k in range(24):
        a = math.pi * k / 12
        rr = rad if k % 2 == 0 else rad * 0.84
        pts.append(QPointF(c.x() + rr * math.cos(a), c.y() + rr * math.sin(a)))
    p.drawPolygon(QPolygonF(pts))
    pen = QPen(QColor("white"), max(1.5, s * 0.06), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    check = QPainterPath(QPointF(c.x() - rad * 0.42, c.y() + rad * 0.02))
    check.lineTo(c.x() - rad * 0.10, c.y() + rad * 0.34)
    check.lineTo(c.x() + rad * 0.45, c.y() - rad * 0.30)
    p.drawPath(check)


def document_image(kind: str, size: int = 256) -> QImage:
    """``kind``: "pdf" oppure "p7m"."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    r = _page(p, size)
    if kind == "p7m":
        _band(p, size, r, "P7M", SIGNED_BLUE)
        _seal(p, size)
    else:
        _band(p, size, r, "PDF", PDF_RED)
    p.end()
    return img


_CACHE: dict[str, QIcon] = {}


def document_icon(kind: str) -> QIcon:
    if kind not in _CACHE:
        icon = QIcon()
        for size in (16, 24, 32, 48, 64, 128):
            icon.addPixmap(QPixmap.fromImage(document_image(kind, size)))
        _CACHE[kind] = icon
    return _CACHE[kind]


def kind_for_path(path: str) -> str:
    return "p7m" if path.lower().endswith((".p7m", ".p7s")) else "pdf"
