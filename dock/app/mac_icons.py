"""Natural dark-themed Windows icon tile renderer for KalekaDock."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)


def _canvas(size: int = 128) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return pm, p


def dark_theme_icon_tile(native_pm: QPixmap, size: int = 128) -> QPixmap:
    """Wrap a natural Windows app icon in a sleek dark obsidian glass rounded tile."""
    pm, p = _canvas(size)
    s = size / 128.0
    p.scale(s, s)

    # Sleek dark frosted obsidian tile
    tile_rect = QRectF(6.0, 6.0, 116.0, 116.0)
    tile_path = QPainterPath()
    tile_path.addRoundedRect(tile_rect, 26.0, 26.0)

    bg = QLinearGradient(0, 6, 0, 122)
    bg.setColorAt(0.0, QColor(34, 37, 46, 232))
    bg.setColorAt(0.5, QColor(22, 24, 31, 240))
    bg.setColorAt(1.0, QColor(14, 16, 22, 246))
    p.fillPath(tile_path, bg)

    # Subtle ambient dark top gloss
    p.save()
    p.setClipPath(tile_path)
    top_glow = QLinearGradient(0, 6, 0, 56)
    top_glow.setColorAt(0.0, QColor(255, 255, 255, 24))
    top_glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(tile_rect, top_glow)

    # Gentle dark vignette behind the native icon for depth
    rad = QRadialGradient(64, 68, 46)
    rad.setColorAt(0.0, QColor(0, 0, 0, 68))
    rad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.fillRect(tile_rect, rad)

    # Natural high-res Windows icon centered cleanly with comfortable breathing room
    if not native_pm.isNull():
        scaled = native_pm.scaled(
            78,
            78,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        ix = (128 - scaled.width()) / 2.0
        iy = (128 - scaled.height()) / 2.0
        p.drawPixmap(int(ix), int(iy), scaled)
    p.restore()

    # Crisp dark-theme rim highlight
    p.setPen(QPen(QColor(255, 255, 255, 34), 1.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(tile_path)

    p.end()
    return pm


def fallback_app_pixmap(letter: str = "A", size: int = 128) -> QPixmap:
    pm, p = _canvas(size)
    s = size / 128.0
    p.scale(s, s)
    grad = QLinearGradient(6, 6, 122, 122)
    grad.setColorAt(0.0, QColor("#252834"))
    grad.setColorAt(1.0, QColor("#12141B"))
    p.setPen(QPen(QColor(255, 255, 255, 42), 1.5))
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(6, 6, 116, 116), 26, 26)
    p.setPen(QColor("#E5E9F0"))
    f = p.font()
    f.setFamily("Segoe UI Variable Display")
    f.setPointSize(44)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRectF(6, 6, 116, 116), Qt.AlignmentFlag.AlignCenter, (letter or "A")[0].upper())
    p.end()
    return pm


def dock_tray_icon() -> QIcon:
    pm, p = _canvas(32)
    p.setPen(QPen(QColor(255, 255, 255, 85), 1.2))
    p.setBrush(QColor(20, 22, 28, 240))
    p.drawRoundedRect(QRectF(2, 8, 28, 16), 6, 6)
    for cx in (9, 16, 23):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(225, 230, 240, 220))
        p.drawRoundedRect(QRectF(cx - 2.3, 13.7, 4.6, 4.6), 1.3, 1.3)
    p.end()
    return QIcon(pm)
