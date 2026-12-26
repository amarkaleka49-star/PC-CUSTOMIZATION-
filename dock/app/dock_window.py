"""Zero-artifact curved dark-themed Windows Dock with hover rise, live drag reorder, and taskbar hiding."""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QFileDialog, QMenu, QWidget

from app.config import DockConfigManager
from app.mac_icons import dark_theme_icon_tile, fallback_app_pixmap
from app.win32_dock import (
    close_window,
    extract_app_pixmap,
    focus_window,
    friendly_name_for_path,
    launch_app,
    list_running_apps,
    make_window_no_activate,
    open_file_location,
    resolve_shortcut,
    set_windows_taskbar_visible,
)


CONTEXT_MENU_QSS = """
QMenu {
    background-color: rgba(18, 20, 26, 238);
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 38);
    border-radius: 10px;
    padding: 5px;
    font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
    font-size: 12px;
}
QMenu::item {
    background: transparent;
    padding: 5px 22px 5px 12px;
    border-radius: 6px;
    margin: 1px 0px;
}
QMenu::item:selected {
    background: #0A84FF;
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 26);
    margin: 4px 10px;
}
"""

HEADROOM_PX = 58
HORIZONTAL_PAD = 12
ICON_GAP = 7


@dataclass
class DockItem:
    key: str
    exe_key: str
    name: str
    path: str
    pinned: bool = True
    running: bool = False
    hwnds: list[int] = field(default_factory=list)
    pixmap: QPixmap = field(default_factory=QPixmap)
    cur_scale: float = 1.0
    cur_lift: float = 0.0
    target_scale: float = 1.0
    target_lift: float = 0.0
    rect: QRectF = field(default_factory=QRectF)


class KalekaDockWindow(QWidget):
    """Curved, dark-themed Windows Dock with natural dark icons, live drag reorder, and taskbar auto-hide."""

    open_settings_requested = pyqtSignal()
    quit_requested = pyqtSignal()
    tray_visibility_changed = pyqtSignal(bool)

    def __init__(self, config: DockConfigManager) -> None:
        super().__init__()
        self._config = config
        self._own_pid = os.getpid()
        self._items: list[DockItem] = []
        self._icon_cache: dict[str, QPixmap] = {}
        self._running_map: dict[str, dict] = {}
        self._taskbar_hidden_by_us = False

        self._hover_idx: int = -1
        self._mouse_inside = False
        self._menu_open = False
        self._settings_open = False
        self._dragging_external = False

        # Smooth live drag-to-reorder state
        self._drag_idx: int = -1
        self._drag_active: bool = False
        self._drag_start_pos: Optional[QPointF] = None
        self._drag_cursor_x: float = 0.0

        self._dock_state = "hidden"  # "hidden" | "showing" | "shown" | "hiding"
        self._peek_until = 0.0
        self._anim_group: Optional[QParallelAnimationGroup] = None
        self._pill_rect = QRectF()

        # Pure per-pixel alpha layered window -> ZERO square corner artifacts ever!
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)

        self._config.changed.connect(self._on_config_changed)
        self._apply_taskbar_policy()
        self._rebuild_items()

        # 60fps smooth hover magnification & floating rise physics loop
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._tick_physics)
        self._anim_timer.start()

        # 100Hz HiDPI-safe bottom-edge auto-hide/show monitor
        self._edge_timer = QTimer(self)
        self._edge_timer.setInterval(10)
        self._edge_timer.timeout.connect(self._poll_cursor_edge)
        self._edge_timer.start()

        # Live running apps + taskbar hide enforcement (1.2s)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1200)
        self._poll_timer.timeout.connect(self._refresh_runtime_state)
        self._poll_timer.start()
        self._refresh_runtime_state()

        primary = QGuiApplication.primaryScreen()
        if primary:
            primary.geometryChanged.connect(lambda _g: self._sync_window_geometry())

        self._sync_window_geometry()
        if not self._config.get("auto_hide", True):
            self._show_dock(instant=True)
        else:
            self._peek_until = time.monotonic() + 2.0
            self._show_dock(instant=False)
            QTimer.singleShot(2150, self._initial_peek_hide)

    # ------------------------------------------ Native Windows Taskbar ------

    def _apply_taskbar_policy(self) -> None:
        if bool(self._config.get("hide_windows_taskbar", True)):
            set_windows_taskbar_visible(False)
            self._taskbar_hidden_by_us = True
        elif self._taskbar_hidden_by_us:
            set_windows_taskbar_visible(True)
            self._taskbar_hidden_by_us = False

    def restore_windows_taskbar(self) -> None:
        set_windows_taskbar_visible(True)
        self._taskbar_hidden_by_us = False

    def closeEvent(self, event) -> None:
        self._edge_timer.stop()
        self._anim_timer.stop()
        self._poll_timer.stop()
        if self._taskbar_hidden_by_us:
            self.restore_windows_taskbar()
        super().closeEvent(event)

    def set_settings_open(self, is_open: bool) -> None:
        self._settings_open = is_open

    def _initial_peek_hide(self) -> None:
        if self._config.get("auto_hide", True) and not self._should_stay_visible():
            self._hide_dock()

    def _on_config_changed(self, cfg: dict) -> None:
        self.tray_visibility_changed.emit(bool(cfg.get("show_tray_icon", True)))
        self._apply_taskbar_policy()
        self._rebuild_items()
        self._sync_window_geometry()
        if not bool(cfg.get("auto_hide", True)):
            self._show_dock(instant=True)
        self.update()

    # ---------------------------------------- Natural Dark Windows Icons ----

    def _exe_key(self, path: str) -> str:
        low = Path(path).name.lower()
        return "wt.exe" if low == "windowsterminal.exe" else low

    def _get_pixmap_for(self, path: str, name: str) -> QPixmap:
        cache_key = path.lower()
        if cache_key in self._icon_cache:
            return self._icon_cache[cache_key]
        native = extract_app_pixmap(path, 96)
        if not native.isNull():
            pm = dark_theme_icon_tile(native, 128)
        else:
            pm = fallback_app_pixmap(name, 128)
        self._icon_cache[cache_key] = pm
        return pm

    def _rebuild_items(self) -> None:
        prev_anim = {it.exe_key: (it.cur_scale, it.cur_lift) for it in self._items}
        pinned_cfg = self._config.get("pinned_apps", []) or []
        new_items: list[DockItem] = []
        pinned_keys: set[str] = set()

        for entry in pinned_cfg:
            path = str(entry.get("path", "")).strip()
            if not path:
                continue
            name = str(entry.get("name", "")).strip() or friendly_name_for_path(path)
            ek = self._exe_key(path)
            if ek in pinned_keys:
                continue
            pinned_keys.add(ek)

            run_info = self._running_map.get(ek)
            sc, lf = prev_anim.get(ek, (1.0, 0.0))
            new_items.append(
                DockItem(
                    key=f"pin:{ek}",
                    exe_key=ek,
                    name=name,
                    path=path,
                    pinned=True,
                    running=bool(run_info),
                    hwnds=list(run_info["hwnds"]) if run_info else [],
                    pixmap=self._get_pixmap_for(path, name),
                    cur_scale=sc,
                    cur_lift=lf,
                )
            )

        # Dynamically append currently open Windows apps (no pre-added Finder or Trash!)
        if bool(self._config.get("show_running_unpinned", True)):
            for ek, info in self._running_map.items():
                if ek in pinned_keys:
                    continue
                sc, lf = prev_anim.get(ek, (1.0, 0.0))
                new_items.append(
                    DockItem(
                        key=f"run:{ek}",
                        exe_key=ek,
                        name=info["name"],
                        path=info["path"],
                        pinned=False,
                        running=True,
                        hwnds=list(info["hwnds"]),
                        pixmap=self._get_pixmap_for(info["path"], info["name"]),
                        cur_scale=sc,
                        cur_lift=lf,
                    )
                )

        self._items = new_items
        self._layout_items()

    def _refresh_runtime_state(self) -> None:
        if bool(self._config.get("hide_windows_taskbar", True)):
            set_windows_taskbar_visible(False)
            self._taskbar_hidden_by_us = True
        if self._drag_active:
            return
        self._running_map = list_running_apps(self._own_pid)
        self._rebuild_items()
        self._sync_window_geometry()
        self.update()

    # ---------------------------------------- Geometry & Zero-Clip Canvas ---

    def _compute_pill_metrics(self) -> tuple[float, float, float]:
        base = float(self._config.get("icon_size", 40))
        pill_h = base + 14.0
        if not self._items:
            return 170.0, pill_h, base
        total_w = HORIZONTAL_PAD * 2.0
        for idx, it in enumerate(self._items):
            total_w += base * it.cur_scale
            if idx < len(self._items) - 1:
                total_w += ICON_GAP
        return max(90.0, total_w), pill_h, base

    def _sync_window_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        base = float(self._config.get("icon_size", 40))
        mag = float(self._config.get("magnification_scale", 1.38)) if self._config.get("magnification", True) else 1.0
        n = max(2, len(self._items))
        max_pill_w = HORIZONTAL_PAD * 2.0 + n * (base + ICON_GAP) + base * (mag - 1.0) * 3.0 + 40.0
        win_w = int(min(geo.width() - 8, max(240.0, max_pill_w)))
        bottom_margin = int(self._config.get("bottom_margin", 0))
        pill_h = int(base + 14)
        win_h = pill_h + HEADROOM_PX + bottom_margin

        if self.width() != win_w or self.height() != win_h:
            self.setFixedSize(win_w, win_h)

        target_x = geo.x() + (geo.width() - win_w) // 2
        target_y = geo.bottom() - win_h + 1
        if self._dock_state == "shown":
            self.move(target_x, target_y)
        elif self._dock_state == "hidden":
            self.move(target_x, geo.bottom() + 4)

        self._layout_items()

    def _layout_items(self) -> None:
        pill_w, pill_h, base = self._compute_pill_metrics()
        bottom_margin = float(self._config.get("bottom_margin", 0))
        pill_x = (self.width() - pill_w) / 2.0
        pill_y = self.height() - pill_h - bottom_margin
        self._pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)

        x = pill_x + HORIZONTAL_PAD
        baseline_y = pill_y + pill_h - 8.0
        for idx, it in enumerate(self._items):
            sz = base * it.cur_scale
            iy = baseline_y - sz - it.cur_lift
            it.rect = QRectF(x, iy, sz, sz)
            x += sz
            if idx < len(self._items) - 1:
                x += ICON_GAP

    # --------------------------------------- 60fps Wave Magnification & Lift --

    def _tick_physics(self) -> None:
        if not self.isVisible() or not self._items:
            return

        if self._drag_active:
            # Keep dragged item slightly elevated & smoothly update paint
            self.update()
            return

        gcur = QCursor.pos()
        local = self.mapFromGlobal(gcur)
        in_band = (
            self._pill_rect.left() - 10 <= local.x() <= self._pill_rect.right() + 10
            and self._pill_rect.top() - 36 <= local.y() <= self.height() + 4
        )
        self._mouse_inside = in_band and not self._menu_open

        mag_on = bool(self._config.get("magnification", True))
        max_scale = float(self._config.get("magnification_scale", 1.38)) if mag_on else 1.0
        max_lift = float(self._config.get("hover_lift_px", 14))
        base = float(self._config.get("icon_size", 40))
        spread = base * 1.65

        best_idx = -1
        best_dist = 9999.0

        for idx, it in enumerate(self._items):
            if self._mouse_inside:
                cx = it.rect.center().x()
                dx = abs(local.x() - cx)
                if dx < best_dist and dx <= it.rect.width() * 0.65:
                    best_dist = dx
                    best_idx = idx
                w = math.exp(-((dx / spread) ** 2))
                it.target_scale = 1.0 + (max_scale - 1.0) * w
                it.target_lift = max_lift * (w ** 1.15)
            else:
                it.target_scale = 1.0
                it.target_lift = 0.0

        self._hover_idx = best_idx if self._mouse_inside else -1

        dirty = False
        for it in self._items:
            ds = it.target_scale - it.cur_scale
            dl = it.target_lift - it.cur_lift
            if abs(ds) > 0.002 or abs(dl) > 0.05:
                it.cur_scale += ds * 0.28
                it.cur_lift += dl * 0.28
                dirty = True
            else:
                if it.cur_scale != it.target_scale or it.cur_lift != it.target_lift:
                    it.cur_scale = it.target_scale
                    it.cur_lift = it.target_lift
                    dirty = True

        if dirty:
            self._layout_items()
            self.update()

    # --------------------------------------- Bottom-Edge Auto-Hide / Show ----

    def _should_stay_visible(self) -> bool:
        if not self._config.get("auto_hide", True):
            return True
        if self._menu_open or self._settings_open or self._dragging_external or self._drag_active:
            return True
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return False
        geo = screen.geometry()
        c = QCursor.pos()
        local = self.mapFromGlobal(c)
        over_pill = (
            self._pill_rect.left() - 18 <= local.x() <= self._pill_rect.right() + 18
            and self._pill_rect.top() - 34 <= local.y() <= self.height() + 4
        )
        at_edge = geo.x() <= c.x() <= geo.right() and c.y() >= geo.bottom() - int(self._config.get("trigger_edge_px", 3))
        return over_pill or at_edge

    def _poll_cursor_edge(self) -> None:
        if not self._config.get("auto_hide", True):
            if self._dock_state != "shown":
                self._show_dock(instant=True)
            return

        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        c = QCursor.pos()
        trigger = int(self._config.get("trigger_edge_px", 3))
        in_x = geo.x() <= c.x() <= geo.right()

        if self._dock_state in ("hidden", "hiding"):
            if (in_x and c.y() >= geo.bottom() - trigger) or self._menu_open or self._settings_open:
                self._show_dock(instant=False)
        elif self._dock_state in ("shown", "showing"):
            if time.monotonic() < self._peek_until:
                return
            if not self._should_stay_visible():
                self._hide_dock()

    def _stop_anim(self) -> None:
        if self._anim_group is not None:
            self._anim_group.stop()
            self._anim_group.deleteLater()
            self._anim_group = None

    def _show_dock(self, instant: bool = False) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        self._sync_window_geometry()
        target_x = geo.x() + (geo.width() - self.width()) // 2
        target_y = geo.bottom() - self.height() + 1
        hidden_y = geo.bottom() + 4
        target_pos = QPoint(target_x, target_y)
        hidden_pos = QPoint(target_x, hidden_y)

        self._stop_anim()
        if not self.isVisible():
            self.move(target_pos if instant else hidden_pos)
            self.setWindowOpacity(1.0 if instant else 0.0)
            self.show()
            make_window_no_activate(int(self.winId()))
        self.raise_()

        if instant:
            self.move(target_pos)
            self.setWindowOpacity(1.0)
            self._dock_state = "shown"
            return

        dur = max(1, int(self._config.get("show_duration_ms", 95)))
        self._dock_state = "showing"
        grp = QParallelAnimationGroup(self)
        pa = QPropertyAnimation(self, b"pos", grp)
        pa.setDuration(dur)
        pa.setStartValue(self.pos())
        pa.setEndValue(target_pos)
        pa.setEasingCurve(QEasingCurve.Type.OutCubic)

        oa = QPropertyAnimation(self, b"windowOpacity", grp)
        oa.setDuration(dur)
        oa.setStartValue(self.windowOpacity())
        oa.setEndValue(1.0)
        oa.setEasingCurve(QEasingCurve.Type.OutCubic)

        grp.addAnimation(pa)
        grp.addAnimation(oa)
        grp.finished.connect(self._on_show_done)
        self._anim_group = grp
        grp.start()

    def _on_show_done(self) -> None:
        if self._dock_state == "showing":
            self._dock_state = "shown"

    def _hide_dock(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        target_x = geo.x() + (geo.width() - self.width()) // 2
        hidden_pos = QPoint(target_x, geo.bottom() + 4)

        self._hover_idx = -1
        for it in self._items:
            it.target_scale = 1.0
            it.target_lift = 0.0

        self._stop_anim()
        dur = max(1, int(self._config.get("hide_duration_ms", 65)))
        self._dock_state = "hiding"
        grp = QParallelAnimationGroup(self)
        pa = QPropertyAnimation(self, b"pos", grp)
        pa.setDuration(dur)
        pa.setStartValue(self.pos())
        pa.setEndValue(hidden_pos)
        pa.setEasingCurve(QEasingCurve.Type.InCubic)

        oa = QPropertyAnimation(self, b"windowOpacity", grp)
        oa.setDuration(dur)
        oa.setStartValue(self.windowOpacity())
        oa.setEndValue(0.0)
        oa.setEasingCurve(QEasingCurve.Type.InCubic)

        grp.addAnimation(pa)
        grp.addAnimation(oa)
        grp.finished.connect(self._on_hide_done)
        self._anim_group = grp
        grp.start()

    def _on_hide_done(self) -> None:
        if self._dock_state == "hiding":
            self._dock_state = "hidden"
            self.hide()

    def reveal_from_tray(self) -> None:
        self._peek_until = time.monotonic() + 3.0
        self._show_dock(instant=False)

    # ------------------------------------------ Zero-Artifact Dark Paint -----

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # Explicitly clear canvas to 100% transparent -> ZERO square corner pixels!
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

        pill = self._pill_rect
        if pill.isEmpty():
            p.end()
            return

        radius = min(pill.height() / 2.0, float(self._config.get("corner_radius", 16)))
        opacity = float(self._config.get("dock_opacity", 0.78))

        draw_pill = pill.adjusted(0.5, 0.5, -0.5, -0.5)
        pill_path = QPainterPath()
        pill_path.addRoundedRect(draw_pill, radius, radius)

        # Deep sleek dark-themed frosted glass shelf
        shelf_grad = QLinearGradient(0, draw_pill.top(), 0, draw_pill.bottom())
        a_top = int(max(65, min(232, opacity * 215)))
        a_bot = int(max(85, min(244, opacity * 238)))
        shelf_grad.setColorAt(0.0, QColor(28, 30, 38, a_top))
        shelf_grad.setColorAt(0.5, QColor(18, 20, 26, int((a_top + a_bot) * 0.5)))
        shelf_grad.setColorAt(1.0, QColor(12, 13, 18, a_bot))
        p.fillPath(pill_path, shelf_grad)

        # Subtle dark glass top sheen
        p.save()
        p.setClipPath(pill_path)
        sheen = QLinearGradient(0, draw_pill.top(), 0, draw_pill.top() + draw_pill.height() * 0.45)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 24))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(draw_pill, sheen)
        p.restore()

        rim_col = QColor(10, 132, 255, 210) if self._dragging_external else QColor(255, 255, 255, 44)
        p.setPen(QPen(rim_col, 1.15 if self._dragging_external else 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(pill_path)

        # Empty-dock hint (when no apps are open and none pinned yet)
        if not self._items:
            f = QFont("Segoe UI Variable Text", 9)
            p.setFont(f)
            p.setPen(QColor(220, 225, 235, 165))
            p.drawText(draw_pill, Qt.AlignmentFlag.AlignCenter, "Drag apps here")
            p.end()
            return

        # Draw non-dragged icons first, then dragged icon on top so it glides cleanly above others
        dot_y = pill.bottom() - 3.6
        for idx, it in enumerate(self._items):
            if self._drag_active and idx == self._drag_idx:
                continue
            self._paint_icon(p, it, pill, dot_y)

        if self._drag_active and 0 <= self._drag_idx < len(self._items):
            dragged = self._items[self._drag_idx]
            base = float(self._config.get("icon_size", 40))
            sz = base * 1.18
            cx = max(pill.left() + sz / 2.0, min(pill.right() - sz / 2.0, self._drag_cursor_x))
            cy = pill.bottom() - 8.0 - sz / 2.0 - 10.0
            drag_rect = QRectF(cx - sz / 2.0, cy - sz / 2.0, sz, sz)

            # Soft elevated shadow under dragged icon
            sw = sz * 0.8
            rad = QRadialGradient(cx, pill.bottom() - 7.0, sw * 0.5)
            rad.setColorAt(0.0, QColor(0, 0, 0, 125))
            rad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rad)
            p.drawEllipse(QRectF(cx - sw / 2.0, pill.bottom() - 10.0, sw, 6.0))
            if not dragged.pixmap.isNull():
                p.drawPixmap(drag_rect.toRect(), dragged.pixmap)

        # Floating app name tooltip directly above hovered risen icon
        if 0 <= self._hover_idx < len(self._items) and not self._menu_open and not self._drag_active:
            hov = self._items[self._hover_idx]
            label = hov.name
            font = QFont("Segoe UI Variable Text", 9)
            font.setWeight(QFont.Weight.Medium)
            p.setFont(font)
            fm = QFontMetrics(font)
            tw = fm.horizontalAdvance(label) + 18
            th = fm.height() + 8
            tx = max(4.0, min(self.width() - tw - 4.0, hov.rect.center().x() - tw / 2.0))
            ty = max(2.0, hov.rect.top() - th - 7.0)
            tip_rect = QRectF(tx, ty, tw, th)

            p.setPen(QPen(QColor(255, 255, 255, 42), 0.9))
            p.setBrush(QColor(18, 20, 26, 224))
            p.drawRoundedRect(tip_rect, 6.0, 6.0)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(tip_rect, Qt.AlignmentFlag.AlignCenter, label)

        p.end()

    def _paint_icon(self, p: QPainter, it: DockItem, pill: QRectF, dot_y: float) -> None:
        r = it.rect
        if it.cur_lift > 0.6:
            shadow_w = r.width() * 0.72
            shadow_cx = r.center().x()
            shadow_cy = pill.bottom() - 8.0
            alpha = int(min(115, it.cur_lift * 7.2))
            rad = QRadialGradient(shadow_cx, shadow_cy, shadow_w * 0.5)
            rad.setColorAt(0.0, QColor(0, 0, 0, alpha))
            rad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rad)
            p.drawEllipse(QRectF(shadow_cx - shadow_w / 2.0, shadow_cy - 3.0, shadow_w, 6.0))

        if not it.pixmap.isNull():
            p.drawPixmap(r.toRect(), it.pixmap)

        # Clean active indicator bar/dot under running Windows apps
        if it.running:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(235, 240, 248, 230))
            p.drawRoundedRect(QRectF(r.center().x() - 3.0, dot_y - 1.2, 6.0, 2.4), 1.2, 1.2)

    # ------------------------------------ Clicks, Smooth Live Drag-Reorder ---

    def _item_at(self, pos: QPointF) -> int:
        for idx, it in enumerate(self._items):
            hit = it.rect.adjusted(-3, -4, 3, 6)
            if hit.contains(pos):
                return idx
        return -1

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        idx = self._item_at(pos)
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start_pos = pos
            self._drag_idx = idx
            self._drag_active = False
            self._drag_cursor_x = pos.x()
        elif event.button() == Qt.MouseButton.RightButton:
            self._open_context_menu(idx, event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:
        if self._drag_idx >= 0 and self._drag_start_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            cur_pos = event.position()
            if not self._drag_active and abs(cur_pos.x() - self._drag_start_pos.x()) > 6.0:
                self._drag_active = True
                # If dragging an unpinned open app to reorder it, pin it cleanly so order persists!
                if 0 <= self._drag_idx < len(self._items) and not self._items[self._drag_idx].pinned:
                    it = self._items[self._drag_idx]
                    it.pinned = True
                    self._save_current_pinned_order()

            if self._drag_active and 0 <= self._drag_idx < len(self._items):
                self._drag_cursor_x = cur_pos.x()
                # Live-swap whenever cursor crosses a neighboring icon's center!
                while self._drag_idx > 0 and self._drag_cursor_x < self._items[self._drag_idx - 1].rect.center().x():
                    self._items[self._drag_idx], self._items[self._drag_idx - 1] = (
                        self._items[self._drag_idx - 1],
                        self._items[self._drag_idx],
                    )
                    self._drag_idx -= 1
                    self._layout_items()
                while (
                    self._drag_idx < len(self._items) - 1
                    and self._drag_cursor_x > self._items[self._drag_idx + 1].rect.center().x()
                ):
                    self._items[self._drag_idx], self._items[self._drag_idx + 1] = (
                        self._items[self._drag_idx + 1],
                        self._items[self._drag_idx],
                    )
                    self._drag_idx += 1
                    self._layout_items()
                self.update()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            was_dragging = self._drag_active
            self._drag_active = False
            self._drag_idx = -1
            self._drag_start_pos = None
            if was_dragging:
                self._save_current_pinned_order()
                self.update()
            else:
                idx = self._item_at(event.position())
                if idx >= 0:
                    self._activate_item(self._items[idx])
        super().mouseReleaseEvent(event)

    def _save_current_pinned_order(self) -> None:
        pinned = [
            {"name": it.name, "path": it.path}
            for it in self._items
            if it.pinned
        ]
        self._config.update({"pinned_apps": pinned})

    def _activate_item(self, item: DockItem) -> None:
        """Immediate open/focus with ZERO app opening/closing bounce animation."""
        if item.hwnds:
            focus_window(item.hwnds[0])
        else:
            launch_app(item.path)

    # --- Drag & Drop files/shortcuts/apps onto the Dock to add them ---

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self._dragging_external = True
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._dragging_external = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._dragging_external = False
        urls = event.mimeData().urls()
        added = False
        pinned = list(self._config.get("pinned_apps", []) or [])
        existing_keys = {self._exe_key(str(p.get("path", ""))) for p in pinned}

        for u in urls:
            local_path = u.toLocalFile()
            if not local_path or not Path(local_path).exists():
                continue
            name, resolved = resolve_shortcut(local_path)
            ek = self._exe_key(resolved)
            if ek in existing_keys:
                continue
            existing_keys.add(ek)
            pinned.append({"name": name, "path": resolved})
            added = True

        if added:
            self._config.update({"pinned_apps": pinned})
            event.acceptProposedAction()
        self.update()

    # ---------------------------------------------- Right-Click Menus -------

    def _keep_in_dock(self, item: DockItem) -> None:
        pinned = list(self._config.get("pinned_apps", []) or [])
        if any(self._exe_key(str(p.get("path", ""))) == item.exe_key for p in pinned):
            return
        pinned.append({"name": item.name, "path": item.path})
        self._config.update({"pinned_apps": pinned})

    def _remove_from_dock(self, item: DockItem) -> None:
        pinned = [
            p for p in (self._config.get("pinned_apps", []) or [])
            if self._exe_key(str(p.get("path", ""))) != item.exe_key
        ]
        self._config.update({"pinned_apps": pinned})

    def _move_pinned_app(self, item_idx: int, delta: int) -> bool:
        pinned = list(self._config.get("pinned_apps", []) or [])
        if item_idx < 0 or item_idx >= len(pinned):
            return False
        new_idx = item_idx + delta
        if new_idx < 0 or new_idx >= len(pinned):
            return False
        pinned[item_idx], pinned[new_idx] = pinned[new_idx], pinned[item_idx]
        self._config.update({"pinned_apps": pinned})
        return True

    def _add_app_via_picker(self) -> None:
        self._settings_open = True
        try:
            path, _ = QFileDialog.getOpenFileName(
                None,
                "Add Application to Dock",
                os.path.expanduser("~"),
                "Applications & Shortcuts (*.exe *.lnk *.url);;All Files (*.*)",
            )
            if path:
                name, resolved = resolve_shortcut(path)
                pinned = list(self._config.get("pinned_apps", []) or [])
                ek = self._exe_key(resolved)
                if not any(self._exe_key(str(p.get("path", ""))) == ek for p in pinned):
                    pinned.append({"name": name, "path": resolved})
                    self._config.update({"pinned_apps": pinned})
        finally:
            self._settings_open = False

    def _make_menu(self) -> QMenu:
        m = QMenu(self)
        m.setStyleSheet(CONTEXT_MENU_QSS)
        return m

    def _open_context_menu(self, idx: int, global_pos: QPoint) -> None:
        self._menu_open = True
        m = self._make_menu()

        if idx >= 0:
            item = self._items[idx]
            if item.hwnds:
                m.addAction(f"Show {item.name}").triggered.connect(lambda: focus_window(item.hwnds[0]))
                m.addAction("New Window").triggered.connect(lambda: launch_app(item.path))
            else:
                m.addAction(f"Open {item.name}").triggered.connect(lambda: launch_app(item.path))

            m.addSeparator()
            opts = m.addMenu("Options")
            opts.setStyleSheet(CONTEXT_MENU_QSS)
            if item.pinned:
                opts.addAction("Remove from Dock").triggered.connect(lambda: self._remove_from_dock(item))
                opts.addAction("Move Left").triggered.connect(lambda: self._move_pinned_app(idx, -1))
                opts.addAction("Move Right").triggered.connect(lambda: self._move_pinned_app(idx, 1))
            else:
                opts.addAction("Keep in Dock").triggered.connect(lambda: self._keep_in_dock(item))
            opts.addAction("Show in Explorer").triggered.connect(lambda: open_file_location(item.path))

            if item.hwnds:
                m.addSeparator()
                m.addAction(f"Close {item.name}").triggered.connect(
                    lambda: [close_window(h) for h in item.hwnds]
                )

            m.addSeparator()
            self._append_dock_options_submenu(m)
        else:
            m.addAction("Add App to Dock...").triggered.connect(self._add_app_via_picker)
            m.addSeparator()
            self._append_dock_options_items(m)

        try:
            m.exec(global_pos)
        finally:
            self._menu_open = False

    def _append_dock_options_submenu(self, parent_menu: QMenu) -> None:
        sub = parent_menu.addMenu("Dock Options")
        sub.setStyleSheet(CONTEXT_MENU_QSS)
        sub.addAction("Add App to Dock...").triggered.connect(self._add_app_via_picker)
        sub.addSeparator()
        self._append_dock_options_items(sub)

    def _append_dock_options_items(self, m: QMenu) -> None:
        auto_act = QAction("Turn Auto-Hide On", m)
        auto_act.setCheckable(True)
        auto_act.setChecked(bool(self._config.get("auto_hide", True)))
        auto_act.triggered.connect(lambda ch: self._config.update({"auto_hide": ch}))
        m.addAction(auto_act)

        tb_act = QAction("Hide Windows Taskbar", m)
        tb_act.setCheckable(True)
        tb_act.setChecked(bool(self._config.get("hide_windows_taskbar", True)))
        tb_act.triggered.connect(lambda ch: self._config.update({"hide_windows_taskbar": ch}))
        m.addAction(tb_act)

        mag_act = QAction("Turn Magnification On", m)
        mag_act.setCheckable(True)
        mag_act.setChecked(bool(self._config.get("magnification", True)))
        mag_act.triggered.connect(lambda ch: self._config.update({"magnification": ch}))
        m.addAction(mag_act)

        size_menu = m.addMenu("Dock Size")
        size_menu.setStyleSheet(CONTEXT_MENU_QSS)
        cur_sz = int(self._config.get("icon_size", 40))
        for label, px in [("Extra Small (34 px)", 34), ("Small (40 px)", 40), ("Medium (46 px)", 46), ("Large (54 px)", 54)]:
            act = QAction(label, size_menu)
            act.setCheckable(True)
            act.setChecked(cur_sz == px)
            act.triggered.connect(lambda _=False, s=px: self._config.update({"icon_size": s}))
            size_menu.addAction(act)

        m.addSeparator()
        m.addAction("Dock Settings...").triggered.connect(self.open_settings_requested.emit)
        m.addAction("Quit Dock (Restores Taskbar)").triggered.connect(self.quit_requested.emit)
