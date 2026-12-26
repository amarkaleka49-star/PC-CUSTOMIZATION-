"""Pixel-crisp macOS Big Sur / Sonoma vector menu bar and Now Playing icons."""

from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


def _make_canvas(w: int, h: int, dpr: float = 3.0) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(int(w * dpr), int(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return pm, p


def apple_pixmap(size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    """Authentic crisp macOS Apple logo silhouette."""
    pm, p = _make_canvas(size, size)
    s = size / 24.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))

    leaf = QPainterPath()
    leaf.moveTo(12.2, 6.2)
    leaf.cubicTo(12.0, 3.6, 14.1, 1.8, 16.3, 1.6)
    leaf.cubicTo(16.6, 4.1, 14.5, 6.1, 12.2, 6.2)
    leaf.closeSubpath()
    p.drawPath(leaf)

    body = QPainterPath()
    body.moveTo(12.0, 7.6)
    body.cubicTo(10.5, 7.6, 9.5, 6.8, 7.9, 6.8)
    body.cubicTo(5.2, 6.8, 3.2, 9.2, 3.2, 12.7)
    body.cubicTo(3.2, 16.9, 6.1, 21.8, 8.5, 21.8)
    body.cubicTo(9.8, 21.8, 10.4, 21.0, 12.1, 21.0)
    body.cubicTo(13.8, 21.0, 14.3, 21.8, 15.7, 21.8)
    body.cubicTo(17.9, 21.8, 19.7, 18.8, 20.4, 16.7)
    body.cubicTo(17.8, 15.5, 17.5, 11.7, 20.1, 10.2)
    body.cubicTo(19.0, 8.2, 17.0, 6.8, 15.1, 6.8)
    body.cubicTo(13.5, 6.8, 12.8, 7.6, 12.0, 7.6)
    body.closeSubpath()
    p.drawPath(body)

    p.end()
    return pm


def wifi_pixmap(signal: int = 100, connected: bool = True, size: int = 16, color: str = "#FFFFFF") -> QPixmap:
    """Clean classic macOS 3-arc Wi-Fi icon matching reference Image 1."""
    pm, p = _make_canvas(size, size)
    cx = size / 2.0
    cy = size * 0.79
    active_col = QColor(color)
    dim_col = QColor(255, 255, 255, 72)

    bars = 0
    if connected:
        if signal >= 65:
            bars = 3
        elif signal >= 35:
            bars = 2
        else:
            bars = 1

    radii = [size * 0.23, size * 0.41, size * 0.59]
    stroke = max(1.55, size * 0.105)
    for idx, r in enumerate(radii):
        pen = QPen(active_col if (connected and bars >= idx + 1) else dim_col, stroke)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), 44 * 16, 92 * 16)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(active_col if connected else dim_col)
    dot_r = max(1.25, size * 0.088)
    p.drawEllipse(QPointF(cx, cy), dot_r, dot_r)

    if not connected:
        slash_pen = QPen(QColor(255, 255, 255, 210), max(1.4, size * 0.095))
        slash_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(slash_pen)
        p.drawLine(QPointF(size * 0.20, size * 0.18), QPointF(size * 0.80, size * 0.80))

    p.end()
    return pm


def battery_pixmap(percent: int = 100, plugged: bool = False, width: int = 25, height: int = 13) -> QPixmap:
    """Authentic macOS menu bar battery capsule matching reference Image 1."""
    pm, p = _make_canvas(width, height)
    body_w = width - 3.6
    body_h = height - 2.0
    body_rect = QRectF(0.8, 1.0, body_w, body_h)

    pen = QPen(QColor(255, 255, 255, 215), 1.15)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(body_rect, 3.0, 3.0)

    # Right terminal nub
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 255, 255, 200))
    nub_h = body_h * 0.38
    p.drawRoundedRect(QRectF(body_w + 1.6, (height - nub_h) / 2.0, 1.5, nub_h), 0.75, 0.75)

    # Inner charge fill
    pad = 1.9
    max_fill_w = max(0.0, body_w - pad * 2)
    fill_w = max_fill_w * (max(0, min(100, percent)) / 100.0)
    if percent <= 20 and not plugged:
        fill_col = QColor("#FF453A")
    else:
        fill_col = QColor("#FFFFFF")

    if fill_w > 0.8:
        p.setBrush(fill_col)
        p.drawRoundedRect(QRectF(0.8 + pad, 1.0 + pad, fill_w, body_h - pad * 2), 1.4, 1.4)

    # Clean charging bolt overlay when plugged in
    if plugged:
        bolt = QPainterPath()
        cx = 0.8 + body_w * 0.5
        cy = height * 0.5
        bolt.moveTo(cx + 0.9, cy - 4.1)
        bolt.lineTo(cx - 2.3, cy + 0.4)
        bolt.lineTo(cx + 0.1, cy + 0.4)
        bolt.lineTo(cx - 0.9, cy + 4.1)
        bolt.lineTo(cx + 2.3, cy - 0.4)
        bolt.lineTo(cx - 0.1, cy - 0.4)
        bolt.closeSubpath()
        p.setPen(QPen(QColor(18, 22, 30, 210), 1.1))
        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(bolt)

    p.end()
    return pm


def volume_pixmap(level: int = 70, muted: bool = False, size: int = 16, color: str = "#FFFFFF") -> QPixmap:
    """Clean classic macOS speaker + 3 curved sound waves matching reference Image 1."""
    pm, p = _make_canvas(size, size)
    col = QColor(color)
    s = size / 16.0
    p.scale(s, s)

    spk = QPainterPath()
    spk.moveTo(1.8, 5.7)
    spk.lineTo(4.7, 5.7)
    spk.lineTo(8.1, 2.7)
    spk.lineTo(8.1, 13.3)
    spk.lineTo(4.7, 10.3)
    spk.lineTo(1.8, 10.3)
    spk.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawPath(spk)

    if muted or level <= 0:
        pen = QPen(QColor(255, 255, 255, 190), 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(10.4, 5.6), QPointF(14.2, 10.4))
        p.drawLine(QPointF(14.2, 5.6), QPointF(10.4, 10.4))
    else:
        waves = 3 if level >= 65 else (2 if level >= 30 else 1)
        for i, r in enumerate([2.35, 4.35, 6.35]):
            pen = QPen(col if (i + 1) <= waves else QColor(255, 255, 255, 65), 1.3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(QRectF(8.0 - r, 8.0 - r, r * 2, r * 2), -42 * 16, 84 * 16)

    p.end()
    return pm


def search_pixmap(size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    """Clean classic macOS Spotlight magnifying glass matching reference Image 1."""
    pm, p = _make_canvas(size, size)
    s = size / 16.0
    p.scale(s, s)
    pen = QPen(QColor(color), 1.55)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(6.7, 6.7), 4.3, 4.3)
    p.drawLine(QPointF(10.0, 10.0), QPointF(13.9, 13.9))
    p.end()
    return pm


def control_center_pixmap(size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    """Exact macOS Control Center icon from Image 1: hollow top pill (left dot) + solid bottom pill (cutout right dot)."""
    pm, p = _make_canvas(size, size)
    s = size / 16.0
    p.scale(s, s)
    col = QColor(color)

    # Top pill: clean hollow outline + solid knob on left
    p.setPen(QPen(col, 1.25))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(1.3, 1.9, 13.4, 5.2), 2.6, 2.6)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPointF(4.0, 4.5), 1.65, 1.65)

    # Bottom pill: solid filled capsule with transparent cutout knob on right (matches Image 1!)
    outer = QPainterPath()
    outer.addRoundedRect(QRectF(1.3, 8.9, 13.4, 5.2), 2.6, 2.6)
    cutout = QPainterPath()
    cutout.addEllipse(QPointF(12.0, 11.5), 1.75, 1.75)
    bottom_pill = outer.subtracted(cutout)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawPath(bottom_pill)

    p.end()
    return pm


def bluetooth_pixmap(
    size: int = 15,
    color: str = "#FFFFFF",
    enabled: bool = True,
    connected: bool = False,
) -> QPixmap:
    """Pure classic macOS Bluetooth rune matching reference Image 1 (no extra dots)."""
    pm, p = _make_canvas(size, size)
    s = size / 16.0
    p.scale(s, s)
    col = QColor(color) if enabled else QColor(255, 255, 255, 95)
    pen = QPen(col, 1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    path = QPainterPath()
    path.moveTo(4.6, 5.0)
    path.lineTo(11.3, 11.1)
    path.lineTo(8.0, 14.0)
    path.lineTo(8.0, 2.0)
    path.lineTo(11.3, 4.9)
    path.lineTo(4.6, 11.0)
    p.drawPath(path)

    if not enabled:
        slash = QPen(QColor(255, 255, 255, 160), 1.25)
        slash.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(slash)
        p.drawLine(QPointF(2.8, 2.8), QPointF(13.2, 13.2))

    p.end()
    return pm


def now_playing_pixmap(playing: bool = False, size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    """Exact macOS Now Playing menu bar icon from Image 2: clean circle with centered play triangle."""
    pm, p = _make_canvas(size, size)
    s = size / 16.0
    p.scale(s, s)
    col = QColor(color)

    p.setPen(QPen(col, 1.3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(8.0, 8.0), 6.1, 6.1)

    tri = QPainterPath()
    tri.moveTo(6.5, 5.1)
    tri.lineTo(11.4, 8.0)
    tri.lineTo(6.5, 10.9)
    tri.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawPath(tri)

    p.end()
    return pm


# Alias for backward compatibility
def music_pixmap(playing: bool = False, size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    return now_playing_pixmap(playing=playing, size=size, color=color)


def media_prev_pixmap(size: int = 22, color: str = "#FFFFFF") -> QPixmap:
    """Classic macOS double-triangle rewind icon matching Image 2."""
    pm, p = _make_canvas(size, size)
    s = size / 24.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))

    for dx in (0.0, 9.2):
        tri = QPainterPath()
        tri.moveTo(2.4 + dx, 12.0)
        tri.lineTo(11.6 + dx, 6.2)
        tri.lineTo(11.6 + dx, 17.8)
        tri.closeSubpath()
        p.drawPath(tri)
    p.end()
    return pm


def media_next_pixmap(size: int = 22, color: str = "#FFFFFF") -> QPixmap:
    """Classic macOS double-triangle fast-forward icon matching Image 2."""
    pm, p = _make_canvas(size, size)
    s = size / 24.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))

    for dx in (0.0, 9.2):
        tri = QPainterPath()
        tri.moveTo(12.4 + dx, 12.0)
        tri.lineTo(3.2 + dx, 6.2)
        tri.lineTo(3.2 + dx, 17.8)
        tri.closeSubpath()
        p.drawPath(tri)
    p.end()
    return pm


def media_pause_pixmap(size: int = 22, color: str = "#FFFFFF") -> QPixmap:
    """Classic macOS bold dual-bar pause icon matching Image 2."""
    pm, p = _make_canvas(size, size)
    s = size / 24.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(5.6, 4.4, 4.4, 15.2), 1.4, 1.4)
    p.drawRoundedRect(QRectF(14.0, 4.4, 4.4, 15.2), 1.4, 1.4)
    p.end()
    return pm


def media_play_pixmap(size: int = 22, color: str = "#FFFFFF") -> QPixmap:
    """Classic macOS bold play triangle matching Image 2."""
    pm, p = _make_canvas(size, size)
    s = size / 24.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    tri = QPainterPath()
    tri.moveTo(6.2, 4.4)
    tri.lineTo(19.6, 12.0)
    tri.lineTo(6.2, 19.6)
    tri.closeSubpath()
    p.drawPath(tri)
    p.end()
    return pm


def apple_music_art_placeholder(size: int = 52) -> QPixmap:
    """Exact rounded album art placeholder with Apple Music badge from reference Image 2."""
    pm, p = _make_canvas(size, size)
    p.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
    p.setBrush(QColor(255, 255, 255, 30))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1.0, size - 1.0), 8.0, 8.0)

    # Center coral-red Apple Music rounded square badge
    badge_sz = size * 0.44
    bx = (size - badge_sz) / 2.0
    by = (size - badge_sz) / 2.0
    grad = QLinearGradient(bx, by, bx, by + badge_sz)
    grad.setColorAt(0.0, QColor("#FF5E7E"))
    grad.setColorAt(1.0, QColor("#FA233B"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(bx, by, badge_sz, badge_sz), 5.5, 5.5)

    # Crisp white music note inside badge
    p.save()
    p.translate(bx + badge_sz * 0.20, by + badge_sz * 0.18)
    s = (badge_sz * 0.60) / 16.0
    p.scale(s, s)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(1.6, 10.8, 4.0, 3.0))
    p.drawEllipse(QRectF(9.6, 9.4, 4.0, 3.0))
    pen = QPen(QColor("#FFFFFF"), 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(5.2, 12.0), QPointF(5.2, 3.6))
    p.drawLine(QPointF(13.2, 10.6), QPointF(13.2, 2.2))
    beam = QPainterPath()
    beam.moveTo(4.6, 3.0)
    beam.lineTo(13.8, 1.5)
    beam.lineTo(13.8, 3.8)
    beam.lineTo(4.6, 5.3)
    beam.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(beam)
    p.restore()

    p.end()
    return pm


def spotify_pixmap(size: int = 16, color: str = "#1DB954") -> QPixmap:
    """Clean circular Spotify wave emblem."""
    pm, p = _make_canvas(size, size)
    s = size / 20.0
    p.scale(s, s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(1.0, 1.0, 18.0, 18.0))

    wave_pen = QPen(QColor("#0E1015"), 1.55)
    wave_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(wave_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(4.2, 5.4, 11.6, 6.2), 25 * 16, 130 * 16)
    p.drawArc(QRectF(5.2, 8.6, 9.6, 5.2), 25 * 16, 130 * 16)
    p.drawArc(QRectF(6.2, 11.6, 7.6, 4.2), 25 * 16, 130 * 16)
    p.end()
    return pm


def sun_pixmap(size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    pm, p = _make_canvas(size, size)
    cx = cy = size / 2.0
    col = QColor(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    p.drawEllipse(QPointF(cx, cy), size * 0.21, size * 0.21)

    pen = QPen(col, max(1.2, size * 0.09))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    r1 = size * 0.31
    r2 = size * 0.43
    for deg in range(0, 360, 45):
        rad = math.radians(deg)
        p.drawLine(
            QPointF(cx + math.cos(rad) * r1, cy + math.sin(rad) * r1),
            QPointF(cx + math.cos(rad) * r2, cy + math.sin(rad) * r2),
        )
    p.end()
    return pm


def moon_pixmap(size: int = 15, color: str = "#FFFFFF") -> QPixmap:
    pm, p = _make_canvas(size, size)
    s = size / 16.0
    p.scale(s, s)
    outer = QPainterPath()
    outer.addEllipse(QPointF(8.0, 8.0), 5.6, 5.6)
    cut = QPainterPath()
    cut.addEllipse(QPointF(10.6, 6.2), 4.8, 4.8)
    crescent = outer.subtracted(cut)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawPath(crescent)
    p.end()
    return pm


def app_tray_icon() -> QIcon:
    pm, p = _make_canvas(32, 32)
    p.setPen(QPen(QColor(255, 255, 255, 65), 1.2))
    p.setBrush(QColor(24, 24, 32, 235))
    p.drawRoundedRect(QRectF(2, 2, 28, 28), 8, 8)
    logo = apple_pixmap(18, "#FFFFFF")
    p.drawPixmap(7, 6, logo)
    p.end()
    return QIcon(pm)
