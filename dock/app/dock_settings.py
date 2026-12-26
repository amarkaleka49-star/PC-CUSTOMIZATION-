"""Clean frosted macOS Dock Settings dialog (zero corner artifacts)."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.config import DockConfigManager
from app.win32_dock import launch_app


STYLE = """
QSpinBox, QDoubleSpinBox {
    background: rgba(0, 0, 0, 85);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 36);
    border-radius: 7px;
    padding: 4px 8px;
    font-family: "Segoe UI Variable Text", sans-serif;
    font-size: 12px;
}
QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #0A84FF; }
QCheckBox {
    color: #F5F5F7;
    spacing: 8px;
    font-family: "Segoe UI Variable Text", sans-serif;
    font-size: 12px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 75);
    background: rgba(0, 0, 0, 75);
}
QCheckBox::indicator:checked {
    background: #0A84FF;
    border: 1px solid #0A84FF;
}
"""


class DockSettingsDialog(QWidget):
    visibility_changed = pyqtSignal(bool)

    def __init__(self, config: DockConfigManager) -> None:
        super().__init__()
        self._config = config
        self._drag_pos: Optional[QPoint] = None
        self.setFixedWidth(400)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(STYLE)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 16)
        outer.setSpacing(10)

        # Native dark Windows-style title bar (no macOS traffic lights)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        title = QLabel("Dock Settings")
        title.setStyleSheet('color: #FFFFFF; font-size: 13px; font-weight: 600;')
        bar.addWidget(title)
        bar.addStretch()
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 24)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Close")
        close_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #E5E9F0; border: none; border-radius: 6px; font-size: 12px; }"
            "QPushButton:hover { background: #C42B1C; color: #FFFFFF; }"
        )
        close_btn.clicked.connect(self.hide)
        bar.addWidget(close_btn)
        outer.addLayout(bar)

        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,26); border-radius: 11px; }"
        )
        form = QFormLayout(card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(8)

        def _l(t: str) -> QLabel:
            lb = QLabel(t)
            lb.setStyleSheet('color: rgba(245,245,247,215); font-size: 12px; border: none; background: transparent;')
            return lb

        self.sp_icon = QSpinBox()
        self.sp_icon.setRange(28, 64)
        self.sp_icon.setSuffix(" px")
        form.addRow(_l("Icon Size"), self.sp_icon)

        self.sp_lift = QSpinBox()
        self.sp_lift.setRange(0, 28)
        self.sp_lift.setSuffix(" px")
        form.addRow(_l("Hover Float Rise"), self.sp_lift)

        self.sp_mag = QDoubleSpinBox()
        self.sp_mag.setRange(1.0, 1.75)
        self.sp_mag.setSingleStep(0.05)
        self.sp_mag.setSuffix("×")
        form.addRow(_l("Hover Magnification"), self.sp_mag)

        self.sp_curve = QSpinBox()
        self.sp_curve.setRange(6, 26)
        self.sp_curve.setSuffix(" px")
        form.addRow(_l("Corner Curve Radius"), self.sp_curve)

        self.sp_gap = QSpinBox()
        self.sp_gap.setRange(0, 18)
        self.sp_gap.setSuffix(" px")
        form.addRow(_l("Bottom Edge Gap (0 = touching)"), self.sp_gap)

        self.sp_opacity = QDoubleSpinBox()
        self.sp_opacity.setRange(0.20, 0.92)
        self.sp_opacity.setSingleStep(0.05)
        form.addRow(_l("Glass Opacity"), self.sp_opacity)

        self.sp_show = QSpinBox()
        self.sp_show.setRange(20, 500)
        self.sp_show.setSuffix(" ms")
        form.addRow(_l("Auto-Show Speed"), self.sp_show)

        self.sp_hide = QSpinBox()
        self.sp_hide.setRange(20, 500)
        self.sp_hide.setSuffix(" ms")
        form.addRow(_l("Auto-Hide Speed"), self.sp_hide)
        outer.addWidget(card)

        t_card = QFrame()
        t_card.setStyleSheet(
            "QFrame { background: rgba(255,255,255,14); border: 1px solid rgba(255,255,255,26); border-radius: 11px; }"
        )
        tl = QVBoxLayout(t_card)
        tl.setContentsMargins(14, 10, 14, 10)
        tl.setSpacing(6)
        self.chk_autohide = QCheckBox("Auto-Hide Dock (show at bottom edge)")
        self.chk_hide_tb = QCheckBox("Automatically Hide Windows Taskbar")
        self.chk_mag = QCheckBox("Magnify & Rise Icons on Hover")
        self.chk_running = QCheckBox("Show Open Unpinned Apps")
        self.chk_tray = QCheckBox("Show System Tray Icon")
        self.chk_autostart = QCheckBox("Start Automatically with Windows")
        for cb in (
            self.chk_autohide,
            self.chk_hide_tb,
            self.chk_mag,
            self.chk_running,
            self.chk_tray,
            self.chk_autostart,
        ):
            tl.addWidget(cb)
        outer.addWidget(t_card)

        row = QHBoxLayout()
        sec_qss = (
            "QPushButton { background: rgba(255,255,255,22); color: #F5F5F7; border: 1px solid rgba(255,255,255,30); "
            "border-radius: 7px; padding: 6px 12px; font-size: 12px; }"
            "QPushButton:hover { background: rgba(255,255,255,38); }"
        )
        pri_qss = (
            "QPushButton { background: #0A84FF; color: #FFFFFF; border: none; "
            "border-radius: 7px; padding: 6px 16px; font-size: 12px; font-weight: 600; }"
            "QPushButton:hover { background: #3399FF; }"
        )
        json_b = QPushButton("Open JSON")
        json_b.setCursor(Qt.CursorShape.PointingHandCursor)
        json_b.setStyleSheet(sec_qss)
        json_b.clicked.connect(lambda: launch_app(str(self._config.path)))

        def_b = QPushButton("Defaults")
        def_b.setCursor(Qt.CursorShape.PointingHandCursor)
        def_b.setStyleSheet(sec_qss)
        def_b.clicked.connect(self._reset)

        save_b = QPushButton("Save & Apply")
        save_b.setCursor(Qt.CursorShape.PointingHandCursor)
        save_b.setStyleSheet(pri_qss)
        save_b.clicked.connect(self._save)

        row.addWidget(json_b)
        row.addWidget(def_b)
        row.addStretch()
        row.addWidget(save_b)
        outer.addLayout(row)

    def _populate(self) -> None:
        c = self._config.all()
        self.sp_icon.setValue(int(c.get("icon_size", 40)))
        self.sp_lift.setValue(int(c.get("hover_lift_px", 14)))
        self.sp_mag.setValue(float(c.get("magnification_scale", 1.38)))
        self.sp_curve.setValue(int(c.get("corner_radius", 16)))
        self.sp_gap.setValue(int(c.get("bottom_margin", 0)))
        self.sp_opacity.setValue(float(c.get("dock_opacity", 0.78)))
        self.sp_show.setValue(int(c.get("show_duration_ms", 95)))
        self.sp_hide.setValue(int(c.get("hide_duration_ms", 65)))
        self.chk_autohide.setChecked(bool(c.get("auto_hide", True)))
        self.chk_hide_tb.setChecked(bool(c.get("hide_windows_taskbar", True)))
        self.chk_mag.setChecked(bool(c.get("magnification", True)))
        self.chk_running.setChecked(bool(c.get("show_running_unpinned", True)))
        self.chk_tray.setChecked(bool(c.get("show_tray_icon", True)))
        self.chk_autostart.setChecked(bool(c.get("auto_start_windows", True)))

    def open_dialog(self) -> None:
        self._populate()
        self.adjustSize()
        scr = QGuiApplication.primaryScreen()
        if scr:
            geo = scr.geometry()
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + (geo.height() - self.height()) // 2)
        self.show()
        self.raise_()
        self.activateWindow()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.visibility_changed.emit(True)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)

    def _reset(self) -> None:
        self._config.reset_defaults()
        self._populate()

    def _save(self) -> None:
        self._config.update(
            {
                "icon_size": self.sp_icon.value(),
                "hover_lift_px": self.sp_lift.value(),
                "magnification_scale": round(self.sp_mag.value(), 2),
                "corner_radius": self.sp_curve.value(),
                "bottom_margin": self.sp_gap.value(),
                "dock_opacity": round(self.sp_opacity.value(), 2),
                "show_duration_ms": self.sp_show.value(),
                "hide_duration_ms": self.sp_hide.value(),
                "auto_hide": self.chk_autohide.isChecked(),
                "hide_windows_taskbar": self.chk_hide_tb.isChecked(),
                "magnification": self.chk_mag.isChecked(),
                "show_running_unpinned": self.chk_running.isChecked(),
                "show_tray_icon": self.chk_tray.isChecked(),
                "auto_start_windows": self.chk_autostart.isChecked(),
            }
        )
        self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 15.0, 15.0)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(30, 32, 42, 236))
        grad.setColorAt(1.0, QColor(18, 20, 28, 244))
        p.fillPath(path, grad)
        p.setPen(QPen(QColor(255, 255, 255, 52), 1.0))
        p.drawPath(path)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 40:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)
