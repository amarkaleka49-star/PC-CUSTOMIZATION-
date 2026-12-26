"""Reusable macOS frosted dark glass UI components (popups, menus, pill sliders, tiles)."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.win32_utils import apply_acrylic_glass


MENU_STYLESHEET = """
QMenu {
    background-color: rgba(20, 22, 30, 108);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 42);
    border-radius: 10px;
    padding: 5px 5px;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 12px;
}
QMenu::item {
    background-color: transparent;
    padding: 4px 22px 4px 11px;
    border-radius: 6px;
    margin: 1px 0px;
}
QMenu::item:selected {
    background-color: rgba(10, 132, 255, 215);
    color: #FFFFFF;
}
QMenu::item:disabled {
    color: rgba(255, 255, 255, 95);
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 34);
    margin: 4px 10px;
}
QMenu::right-arrow {
    width: 10px;
    height: 10px;
}
"""


class FrostedMenu(QMenu):
    """macOS frosted dark glass dropdown menu with Windows 11 Acrylic + rounded corners."""

    def __init__(self, title: str = "", parent: Optional[QWidget] = None, glass_tint: str = "#121218", glass_opacity: float = 0.78, acrylic: bool = True) -> None:
        super().__init__(title, parent)
        self._glass_tint = glass_tint
        self._glass_opacity = glass_opacity
        self._acrylic = acrylic
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(MENU_STYLESHEET)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            apply_acrylic_glass(
                int(self.winId()),
                tint_hex=self._glass_tint,
                opacity=self._glass_opacity,
                enabled=self._acrylic,
                rounded=True,
            )
        except Exception:
            pass


class MenuBarButton(QPushButton):
    """Sleek translucent macOS menu bar item button with hover signals for glass cards."""

    hovered_in = pyqtSignal(object)
    hovered_out = pyqtSignal(object)

    def __init__(self, text: str = "", bold: bool = False, icon_only: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        weight = "600" if bold else "400"
        pad = "1px 5px" if icon_only else "1px 7px"
        self._base_style = f"""
            QPushButton {{
                background: transparent;
                color: rgba(248, 248, 250, 242);
                border: none;
                border-radius: 4px;
                padding: {pad};
                font-family: "Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", sans-serif;
                font-size: 11.5px;
                font-weight: {weight};
            }}
            QPushButton:hover {{
                background: rgba(255, 255, 255, 42);
            }}
            QPushButton:pressed, QPushButton[active="true"] {{
                background: rgba(255, 255, 255, 68);
            }}
        """
        self.setStyleSheet(self._base_style)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.hovered_in.emit(self)

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.hovered_out.emit(self)

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)


TECH_FONT_STYLES: dict[str, tuple[str, int, bool]] = {
    "macOS Normal": ("Segoe UI Variable Text", 500, False),
    "Minimal Sans": ("Segoe UI Variable Display", 600, False),
    "Tech Silver": ("Bahnschrift", 700, False),
    "Cyber Mono": ("Consolas", 600, False),
    "Aesthetic Script": ("Segoe Script", 600, False),
}


class SilverTechBrandButton(QPushButton):
    """Center menu bar brand label (defaults to clean normal black macOS text, customizable in Settings)."""

    def __init__(self, text: str = "KALEKA", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self._brand_text = text
        self._font_style = "macOS Normal"
        self._font_size = 11
        self._letter_spacing = 0.6
        self._text_color = "#000000"
        self._hovered = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFlat(True)

    def configure(
        self,
        text: str,
        font_style: str = "macOS Normal",
        size: int = 11,
        letter_spacing: float = 0.6,
        text_color: str = "#000000",
    ) -> None:
        self._brand_text = text or "KALEKA"
        self._font_style = font_style if font_style in TECH_FONT_STYLES else "macOS Normal"
        self._font_size = max(8, min(18, int(size)))
        self._letter_spacing = max(0.0, min(12.0, float(letter_spacing)))
        self._text_color = text_color or "#000000"
        self.setText(self._brand_text)
        self.updateGeometry()
        self.update()

    def _build_font(self) -> QFont:
        family, weight, italic = TECH_FONT_STYLES.get(self._font_style, ("Segoe UI Variable Text", 500, False))
        f = QFont(family)
        f.setPointSize(self._font_size)
        if weight >= 700:
            f.setWeight(QFont.Weight.Bold)
        elif weight >= 600:
            f.setWeight(QFont.Weight.DemiBold)
        else:
            f.setWeight(QFont.Weight.Medium)
        f.setItalic(italic)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, self._letter_spacing)
        return f

    def sizeHint(self):
        fm = QFontMetrics(self._build_font())
        w = fm.horizontalAdvance(self._brand_text) + 18
        h = max(18, fm.height() + 4)
        from PyQt6.QtCore import QSize

        return QSize(max(44, w), h)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        if self._hovered:
            rect = QRectF(0.5, 1.0, self.width() - 1.0, self.height() - 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 38))
            p.drawRoundedRect(rect, 4.0, 4.0)

        font = self._build_font()
        p.setFont(font)

        if self._font_style == "Tech Silver" and self._text_color.lower() in ("silver", "#silver", "#d8dee9"):
            fm = QFontMetrics(font)
            text_w = fm.horizontalAdvance(self._brand_text)
            x = (self.width() - text_w) / 2.0
            y = (self.height() + fm.ascent() - fm.descent()) / 2.0
            path = QPainterPath()
            path.addText(x, y, font, self._brand_text)
            silver_grad = QLinearGradient(0.0, y - fm.ascent(), 0.0, y + fm.descent())
            silver_grad.setColorAt(0.0, QColor("#FFFFFF"))
            silver_grad.setColorAt(0.5, QColor("#A5B0C2"))
            silver_grad.setColorAt(1.0, QColor("#E8EEF7"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(silver_grad)
            p.drawPath(path)
        else:
            # Crisp normal text (defaults to pure clean black #000000)
            col = QColor(self._text_color)
            if not col.isValid():
                col = QColor("#000000")
            p.setPen(col)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._brand_text)
        p.end()


class FrostedGlassPopup(QWidget):
    """Base frameless dark frosted Acrylic glass popup with subtle inner highlight border."""

    closed_signal = pyqtSignal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        radius: int = 14,
        glass_tint: str = "#121218",
        glass_opacity: float = 0.78,
        acrylic: bool = True,
        close_on_deactivate: bool = True,
    ) -> None:
        super().__init__(parent)
        self._radius = radius
        self._glass_tint = glass_tint
        self._glass_opacity = glass_opacity
        self._acrylic = acrylic
        self._close_on_deactivate = close_on_deactivate

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def update_glass_style(self, tint_hex: str, opacity: float, acrylic: bool) -> None:
        self._glass_tint = tint_hex
        self._glass_opacity = opacity
        self._acrylic = acrylic
        if self.isVisible():
            self._apply_backdrop()
        self.update()

    def _apply_backdrop(self) -> None:
        try:
            apply_acrylic_glass(
                int(self.winId()),
                tint_hex=self._glass_tint,
                opacity=self._glass_opacity,
                enabled=self._acrylic,
                rounded=True,
            )
        except Exception:
            pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._apply_backdrop()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.closed_signal.emit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if self._close_on_deactivate and event.type() == QEvent.Type.ActivationChange:
            if not self.isActiveWindow() and self.isVisible():
                self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, self._radius, self._radius)

        # Classic airy macOS translucent glass overlay so live desktop Acrylic blur shines through
        grad = QLinearGradient(0, 0, 0, self.height())
        if self._acrylic:
            a_top = int(max(24, min(125, self._glass_opacity * 155)))
            a_bot = int(max(36, min(155, self._glass_opacity * 195)))
            grad.setColorAt(0.0, QColor(30, 34, 46, a_top))
            grad.setColorAt(1.0, QColor(16, 18, 26, a_bot))
        else:
            grad.setColorAt(0.0, QColor(24, 26, 34, 224))
            grad.setColorAt(1.0, QColor(14, 16, 22, 234))

        p.fillPath(path, grad)

        # Delicate classic macOS glass border
        p.setPen(QPen(QColor(255, 255, 255, 48), 1.0))
        p.drawPath(path)
        p.end()


class MacMediaTimeline(QWidget):
    """Exact thin macOS Now Playing timeline bar with vertical tick playhead from Image 2."""

    seekRequested = pyqtSignal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._ratio = 0.0
        self._dragging = False
        self.setFixedHeight(14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def setRatio(self, ratio: float) -> None:
        clamped = max(0.0, min(1.0, float(ratio)))
        if abs(clamped - self._ratio) > 0.001:
            self._ratio = clamped
            self.update()

    def _emit_from_x(self, x: float) -> None:
        w = max(1.0, float(self.width() - 4))
        ratio = max(0.0, min(1.0, (x - 2.0) / w))
        self._ratio = ratio
        self.update()
        self.seekRequested.emit(ratio)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._emit_from_x(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._emit_from_x(event.position().x())

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        cy = self.height() / 2.0
        bar_h = 2.6

        # Muted full track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 62))
        p.drawRoundedRect(QRectF(1.0, cy - bar_h / 2.0, w - 2.0, bar_h), 1.3, 1.3)

        # Elapsed progress fill
        fill_x = 1.0 + (w - 2.0) * self._ratio
        if fill_x > 2.0:
            p.setBrush(QColor(255, 255, 255, 232))
            p.drawRoundedRect(QRectF(1.0, cy - bar_h / 2.0, fill_x - 1.0, bar_h), 1.3, 1.3)

        # Classic macOS thin vertical tick playhead (matches Image 2!)
        tick_x = max(2.0, min(w - 3.0, fill_x))
        p.setBrush(QColor(255, 255, 255, 245))
        p.drawRoundedRect(QRectF(tick_x - 1.1, cy - 5.0, 2.2, 10.0), 1.0, 1.0)
        p.end()


class GlassCard(QFrame):
    """Inner translucent rounded card used inside Control Center & Notification Center."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            """
            GlassCard {
                background-color: rgba(255, 255, 255, 16);
                border: 1px solid rgba(255, 255, 255, 32);
                border-radius: 13px;
            }
            """
        )


class MacPillSlider(QWidget):
    """Authentic macOS Control Center pill slider with embedded icon & white capsule fill."""

    valueChanged = pyqtSignal(int)

    def __init__(
        self,
        value: int = 50,
        icon_pixmap: Optional[QPixmap] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._value = max(0, min(100, int(value)))
        self._icon = icon_pixmap
        self._dragging = False
        self.setFixedHeight(26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def value(self) -> int:
        return self._value

    def setValue(self, val: int, emit: bool = False) -> None:
        clamped = max(0, min(100, int(val)))
        if clamped != self._value:
            self._value = clamped
            self.update()
            if emit:
                self.valueChanged.emit(self._value)

    def setIcon(self, pm: QPixmap) -> None:
        self._icon = pm
        self.update()

    def _update_from_x(self, x: float) -> None:
        pad = 12.0
        usable = max(1.0, self.width() - pad * 2)
        ratio = max(0.0, min(1.0, (x - pad) / usable))
        self.setValue(int(round(ratio * 100)), emit=True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._update_from_x(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            self._update_from_x(event.position().x())

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = 4 if event.angleDelta().y() > 0 else -4
        self.setValue(self._value + delta, emit=True)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        r = h / 2.0

        # Track
        track = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
        p.setBrush(QColor(255, 255, 255, 28))
        p.drawRoundedRect(track, r, r)

        # Fill capsule
        min_fill = h
        fill_w = min_fill + (w - min_fill) * (self._value / 100.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(245, 245, 247, 238))
        p.drawRoundedRect(QRectF(1.0, 1.0, fill_w - 2.0, h - 2.0), r - 1.0, r - 1.0)

        # Subtle thumb shadow ring on right edge of fill
        thumb_cx = fill_w - r
        p.setBrush(QColor(255, 255, 255, 255))
        p.setPen(QPen(QColor(0, 0, 0, 45), 0.8))
        p.drawEllipse(QRectF(thumb_cx - (r - 2.0), 2.0, h - 4.0, h - 4.0))

        # Left icon inside track
        if self._icon is not None:
            icon_sz = 13
            ix = 7
            iy = int((h - icon_sz) / 2)
            p.drawPixmap(ix, iy, icon_sz, icon_sz, self._icon)

        p.end()


class ControlToggleRow(QPushButton):
    """Circular macOS icon badge + title + status subtitle row (used in Control Center)."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon_pixmap: Optional[QPixmap] = None,
        active: bool = False,
        accent: str = "#0A84FF",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._active = active
        self._accent = accent
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedHeight(44)
        self.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 9px;
                text-align: left;
                padding: 2px 4px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 20);
            }
            """
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(10)

        self.badge = QLabel()
        self.badge.setFixedSize(30, 30)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if icon_pixmap is not None:
            self.badge.setPixmap(icon_pixmap)
        layout.addWidget(self.badge)

        text_box = QVBoxLayout()
        text_box.setContentsMargins(0, 0, 0, 0)
        text_box.setSpacing(1)
        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet(
            'color: #F5F5F7; font-size: 12.5px; font-weight: 600; font-family: "Segoe UI Variable", "Segoe UI", sans-serif;'
        )
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setStyleSheet(
            'color: rgba(245, 245, 247, 155); font-size: 10.5px; font-family: "Segoe UI Variable", "Segoe UI", sans-serif;'
        )
        text_box.addWidget(self.title_lbl)
        text_box.addWidget(self.sub_lbl)
        layout.addLayout(text_box, 1)

        self.set_active(active)

    def set_active(self, active: bool) -> None:
        self._active = active
        bg = self._accent if active else "rgba(255, 255, 255, 32)"
        self.badge.setStyleSheet(f"background: {bg}; border-radius: 15px;")

    def set_subtitle(self, text: str) -> None:
        self.sub_lbl.setText(text)

    def set_icon(self, pm: QPixmap) -> None:
        self.badge.setPixmap(pm)
