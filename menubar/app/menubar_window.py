"""Main macOS Frosted Dark Menu Bar with KALEKA center label and 75ms/25ms edge auto-hide."""

from __future__ import annotations

import datetime
import getpass
import os
import time
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import (
    QAbstractNativeEventFilter,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from app.config import ConfigManager
from app.dialogs import (
    AboutThisPCDialog,
    ForceQuitDialog,
    PowerConfirmDialog,
    SettingsDialog,
)
from app.icons import (
    apple_pixmap,
    battery_pixmap,
    bluetooth_pixmap,
    control_center_pixmap,
    moon_pixmap,
    music_pixmap,
    search_pixmap,
    volume_pixmap,
    wifi_pixmap,
)
from app.popups import (
    BatteryPopup,
    BluetoothPopup,
    ControlCenterPopup,
    InteractiveHoverCard,
    MusicPopup,
    NotificationCenterPopup,
    SpotlightPopup,
    VolumePopup,
    WifiPopup,
)
from app.system_info import (
    BrightnessController,
    SpotlightIndex,
    VolumeController,
    get_active_audio_sources,
    get_battery_info,
    get_bluetooth_status,
    get_now_playing_info,
    get_wifi_status,
)
from app.widgets import FrostedMenu, MenuBarButton, SilverTechBrandButton
from app.win32_utils import (
    MOD_ALT,
    MOD_NOREPEAT,
    VK_CONTROL,
    VK_F4,
    VK_F11,
    VK_LEFT,
    VK_LWIN,
    VK_MENU,
    VK_OEM_COMMA,
    VK_OEM_MINUS,
    VK_OEM_PERIOD,
    VK_OEM_PLUS,
    VK_RIGHT,
    VK_SHIFT,
    VK_SPACE,
    VK_TAB,
    apply_acrylic_glass,
    close_window,
    focus_window,
    get_cursor_pos,
    get_desktop_dir,
    get_foreground_window_info,
    get_recent_files,
    hide_other_windows,
    list_open_windows,
    lock_screen,
    logout_user,
    make_window_no_activate,
    maximize_or_restore_window,
    minimize_window,
    open_target,
    restart_pc,
    send_hotkey,
    send_hotkey_to_window,
    show_all_windows,
    shutdown_pc,
    sleep_pc,
    user32,
)


HOTKEY_SPOTLIGHT_ID = 0x4B41  # 'KA'
WM_HOTKEY = 0x0312


class SpotlightHotkeyFilter(QAbstractNativeEventFilter):
    """Safe PyQt6 Windows native event filter for the Alt+Space Spotlight hotkey."""

    def __init__(self, on_trigger) -> None:
        super().__init__()
        self._on_trigger = on_trigger

    def nativeEventFilter(self, eventType, message):
        try:
            if eventType == b"windows_generic_MSG" and message is not None:
                import ctypes.wintypes as wt

                msg = wt.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_SPOTLIGHT_ID:
                    QTimer.singleShot(0, self._on_trigger)
                    return True, 0
        except Exception:
            pass
        return False, 0


class WifiPollThread(QThread):
    status_ready = pyqtSignal(dict)

    def run(self) -> None:
        self.status_ready.emit(get_wifi_status())


class LiveMediaAudioBtThread(QThread):
    """Non-blocking background refresh for Now Playing (SMTC), Audio Tabs, and Bluetooth."""

    data_ready = pyqtSignal(dict, list, dict)

    def __init__(self, include_bt: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._include_bt = include_bt

    def run(self) -> None:
        media = get_now_playing_info(include_thumbnail=True)
        sources = get_active_audio_sources(media)
        bt = get_bluetooth_status() if self._include_bt else {}
        self.data_ready.emit(media, sources, bt)


class IndexBuildThread(QThread):
    def __init__(self, index: SpotlightIndex, parent=None) -> None:
        super().__init__(parent)
        self._index = index

    def run(self) -> None:
        self._index.rebuild()


class KalekaMenuBar(QWidget):
    """Full-featured macOS frosted dark menu bar with KALEKA branding & 75ms/25ms auto-hide."""

    quit_requested = pyqtSignal()
    tray_visibility_changed = pyqtSignal(bool)

    def __init__(self, config: ConfigManager) -> None:
        super().__init__()
        self._config = config
        self._own_pid = os.getpid()
        self._last_ext_win: dict = {"hwnd": 0, "app_name": "Finder", "title": ""}
        self._wifi_status: dict = {"connected": True, "ethernet": False, "ssid": "Wi-Fi", "signal": 100, "ip": ""}
        self._bt_status: dict = {"available": True, "enabled": True, "devices": [], "connected": []}
        self._media_info: dict = {"active": False, "title": "Nothing Playing", "artist": "", "app": "", "is_playing": False, "sessions": []}
        self._audio_sources: list = []
        self._hover_target: Optional[str] = None
        self._pending_hover: Optional[tuple[str, MenuBarButton]] = None
        self._hover_open_timer = QTimer(self)
        self._hover_open_timer.setSingleShot(True)
        self._hover_open_timer.setInterval(360)
        self._hover_open_timer.timeout.connect(self._trigger_pending_hover)
        self._hover_hide_timer = QTimer(self)
        self._hover_hide_timer.setSingleShot(True)
        self._hover_hide_timer.setInterval(240)
        self._hover_hide_timer.timeout.connect(self._check_hide_hover_card)
        self._menu_open = False
        self._bar_state = "hidden"  # "hidden" | "showing" | "shown" | "hiding"
        self._peek_until = 0.0
        self._anim_group: Optional[QParallelAnimationGroup] = None
        self._hotkey_registered = False
        self._hotkey_filter = SpotlightHotkeyFilter(self.open_spotlight)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.installNativeEventFilter(self._hotkey_filter)
        self._active_confirm: Optional[PowerConfirmDialog] = None

        self._volume = VolumeController()
        self._brightness = BrightnessController()
        self._spotlight_index = SpotlightIndex()

        # Frameless always-on-top frosted bar
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._build_ui()
        self._build_popups_and_dialogs()
        self._apply_config(self._config.all())
        self._config.changed.connect(self._apply_config)

        # Start Spotlight index build in background
        self._index_thread = IndexBuildThread(self._spotlight_index, self)
        self._index_thread.start()

        # Timers
        # 1. Edge cursor monitor (10ms -> responsive 75ms show / 25ms hide)
        self._edge_timer = QTimer(self)
        self._edge_timer.setInterval(10)
        self._edge_timer.timeout.connect(self._poll_cursor_edge)
        self._edge_timer.start()

        # 2. Clock (1s)
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start()
        self._update_clock()

        # 3. Active foreground app tracker (350ms)
        self._fg_timer = QTimer(self)
        self._fg_timer.setInterval(350)
        self._fg_timer.timeout.connect(self._update_foreground_app)
        self._fg_timer.start()

        # 4. Battery & Volume telemetry (2.5s)
        self._sys_timer = QTimer(self)
        self._sys_timer.setInterval(2500)
        self._sys_timer.timeout.connect(self._update_battery_and_volume)
        self._sys_timer.start()
        self._update_battery_and_volume()

        # 5. Wi-Fi status async poll (12s)
        self._wifi_thread: Optional[WifiPollThread] = None
        self._wifi_timer = QTimer(self)
        self._wifi_timer.setInterval(12000)
        self._wifi_timer.timeout.connect(self._poll_wifi_async)
        self._wifi_timer.start()
        self._poll_wifi_async()

        # 6. Live Media (SMTC), Active Audio Tabs, & Bluetooth async poll (3s)
        self._media_bt_thread: Optional[LiveMediaAudioBtThread] = None
        self._media_poll_count = 0
        self._media_timer = QTimer(self)
        self._media_timer.setInterval(3000)
        self._media_timer.timeout.connect(self._poll_media_audio_bt_async)
        self._media_timer.start()
        self._poll_media_audio_bt_async(force_bt=True)

        # Screen geometry changes (resolution/DPI/monitor changes)
        primary = QGuiApplication.primaryScreen()
        if primary:
            primary.geometryChanged.connect(lambda _g: self._sync_geometry())

        # Initial reveal briefly if auto-hide so user immediately sees it installed, or stay pinned
        self._sync_geometry()
        if not self._config.get("auto_hide", True):
            self._show_bar(instant=True)
        else:
            # Brief 2.0s welcome peek so user immediately confirms the bar is alive, then hides in 25ms
            self._peek_until = time.monotonic() + 2.0
            self._show_bar(instant=False)
            QTimer.singleShot(2100, self._initial_peek_hide)

    def _initial_peek_hide(self) -> None:
        if self._config.get("auto_hide", True) and not self._should_stay_visible():
            self._hide_bar()

    def _glass_kwargs(self) -> dict:
        return {
            "glass_tint": str(self._config.get("glass_tint_hex", "#121218")),
            "glass_opacity": float(self._config.get("glass_opacity", 0.72)),
            "acrylic": bool(self._config.get("acrylic_blur", True)),
        }

    # ------------------------------------------------------------------ UI --

    def _build_ui(self) -> None:
        self._root_layout = QHBoxLayout(self)
        self._root_layout.setContentsMargins(6, 1, 8, 1)
        self._root_layout.setSpacing(1)

        # --- LEFT: Apple icon + Active App + Classic macOS menus ---
        self.apple_btn = MenuBarButton(icon_only=True)
        self.apple_btn.setIcon(QIcon(apple_pixmap(14, "#F5F5F7")))
        self.apple_btn.setFixedWidth(28)
        self.apple_btn.clicked.connect(self._open_apple_menu)
        self._root_layout.addWidget(self.apple_btn)

        self.app_btn = MenuBarButton("Finder", bold=True)
        self.app_btn.clicked.connect(self._open_app_menu)
        self._root_layout.addWidget(self.app_btn)

        self.menu_buttons: dict[str, MenuBarButton] = {}
        for label, handler in [
            ("File", self._open_file_menu),
            ("Edit", self._open_edit_menu),
            ("View", self._open_view_menu),
            ("Go", self._open_go_menu),
            ("Window", self._open_window_menu),
            ("Help", self._open_help_menu),
        ]:
            btn = MenuBarButton(label)
            btn.clicked.connect(handler)
            self.menu_buttons[label] = btn
            self._root_layout.addWidget(btn)

        self._root_layout.addStretch(1)

        # --- RIGHT: Exact macOS Big Sur / Sonoma Icon Order & Spacing (Image 1 & 2) ---
        self.dnd_btn = MenuBarButton(icon_only=True)
        self.dnd_btn.setIcon(QIcon(moon_pixmap(14, "#FFFFFF")))
        self.dnd_btn.setFixedWidth(28)
        self.dnd_btn.setVisible(False)
        self.dnd_btn.clicked.connect(self._toggle_control_center)
        self._root_layout.addWidget(self.dnd_btn)

        self.music_btn = MenuBarButton(icon_only=True)
        self.music_btn.setIcon(QIcon(music_pixmap(False, 15, "#FFFFFF")))
        self.music_btn.setFixedWidth(28)
        self.music_btn.clicked.connect(self._toggle_music_popup)
        self._bind_hover(self.music_btn, "music")
        self._root_layout.addWidget(self.music_btn)

        self.vol_btn = MenuBarButton(icon_only=True)
        self.vol_btn.setFixedWidth(28)
        self.vol_btn.clicked.connect(self._toggle_volume_popup)
        self._bind_hover(self.vol_btn, "sound")
        self._root_layout.addWidget(self.vol_btn)

        self.bt_btn = MenuBarButton(icon_only=True)
        self.bt_btn.setIcon(QIcon(bluetooth_pixmap(15, "#FFFFFF", True, False)))
        self.bt_btn.setFixedWidth(26)
        self.bt_btn.clicked.connect(self._toggle_bt_popup)
        self._bind_hover(self.bt_btn, "bluetooth")
        self._root_layout.addWidget(self.bt_btn)

        self.batt_btn = MenuBarButton()
        self.batt_btn.clicked.connect(self._toggle_battery_popup)
        self._bind_hover(self.batt_btn, "battery")
        self._root_layout.addWidget(self.batt_btn)

        self.wifi_btn = MenuBarButton(icon_only=True)
        self.wifi_btn.setFixedWidth(28)
        self.wifi_btn.clicked.connect(self._toggle_wifi_popup)
        self._bind_hover(self.wifi_btn, "wifi")
        self._root_layout.addWidget(self.wifi_btn)

        self.search_btn = MenuBarButton(icon_only=True)
        self.search_btn.setIcon(QIcon(search_pixmap(14, "#FFFFFF")))
        self.search_btn.setFixedWidth(28)
        self.search_btn.clicked.connect(self.open_spotlight)
        self._bind_hover(self.search_btn, "spotlight")
        self._root_layout.addWidget(self.search_btn)

        self.cc_btn = MenuBarButton(icon_only=True)
        self.cc_btn.setIcon(QIcon(control_center_pixmap(15, "#FFFFFF")))
        self.cc_btn.setFixedWidth(28)
        self.cc_btn.clicked.connect(self._toggle_control_center)
        self._bind_hover(self.cc_btn, "control_center")
        self._root_layout.addWidget(self.cc_btn)

        self.clock_btn = MenuBarButton()
        self.clock_btn.clicked.connect(self._toggle_notification_center)
        self._bind_hover(self.clock_btn, "clock")
        self._root_layout.addWidget(self.clock_btn)

        # --- TRUE GEOMETRIC CENTER: CLEAN NORMAL BLACK TEXT ---
        self.center_btn = SilverTechBrandButton("KALEKA", self)
        self.center_btn.setToolTip("Click to customize center text & Spotify playlists")
        self.center_btn.clicked.connect(self.open_settings)

    def _style_center_label(self) -> None:
        text = str(self._config.get("center_text", "KALEKA"))
        fstyle = str(self._config.get("center_font_style", "macOS Normal"))
        fsize = int(self._config.get("center_font_size", 11))
        spacing = float(self._config.get("center_letter_spacing", 0.6))
        color = str(self._config.get("center_text_color", "#000000"))
        self.center_btn.configure(text, fstyle, fsize, spacing, color)
        self._reposition_center_label()

    def _reposition_center_label(self) -> None:
        sh = self.center_btn.sizeHint()
        bw = sh.width()
        bh = max(18, self.height() - 4)
        self.center_btn.setGeometry((self.width() - bw) // 2, (self.height() - bh) // 2, bw, bh)
        self.center_btn.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reposition_center_label()

    def _build_popups_and_dialogs(self) -> None:
        gkw = self._glass_kwargs()
        self.vol_popup = VolumePopup(self._volume, **gkw)
        self.vol_popup.volume_updated.connect(self._on_volume_changed)
        self.vol_popup.closed_signal.connect(lambda: self.vol_btn.set_active(False))

        self.batt_popup = BatteryPopup(**gkw)
        self.batt_popup.closed_signal.connect(lambda: self.batt_btn.set_active(False))

        self.wifi_popup = WifiPopup(**gkw)
        self.wifi_popup.wifi_changed.connect(self._poll_wifi_async)
        self.wifi_popup.closed_signal.connect(lambda: self.wifi_btn.set_active(False))

        self.bt_popup = BluetoothPopup(**gkw)
        self.bt_popup.bt_updated.connect(self._on_bt_status)
        self.bt_popup.closed_signal.connect(lambda: self.bt_btn.set_active(False))

        self.music_popup = MusicPopup(self._config, **gkw)
        self.music_popup.media_action_done.connect(lambda: self._poll_media_audio_bt_async(force_bt=False))
        self.music_popup.open_settings_requested.connect(self.open_settings)
        self.music_popup.closed_signal.connect(lambda: self.music_btn.set_active(False))

        self.hover_card = InteractiveHoverCard(**gkw)
        self.hover_card.media_action_done.connect(lambda: self._poll_media_audio_bt_async(force_bt=False))

        self.cc_popup = ControlCenterPopup(self._volume, self._brightness, **gkw)
        self.cc_popup.dnd_toggled.connect(lambda active: self.dnd_btn.setVisible(active))
        self.cc_popup.volume_updated.connect(self._on_volume_changed)
        self.cc_popup.open_settings_requested.connect(self.open_settings)
        self.cc_popup.closed_signal.connect(lambda: self.cc_btn.set_active(False))

        self.spotlight_popup = SpotlightPopup(self._spotlight_index, **gkw)
        self.spotlight_popup.internal_action.connect(self._handle_spotlight_internal)
        self.spotlight_popup.closed_signal.connect(lambda: self.search_btn.set_active(False))

        self.notif_popup = NotificationCenterPopup(**gkw)
        self.notif_popup.open_settings_requested.connect(self.open_settings)
        self.notif_popup.closed_signal.connect(lambda: self.clock_btn.set_active(False))

        self.about_dialog = AboutThisPCDialog(**gkw)
        self.force_quit_dialog = ForceQuitDialog(**gkw)
        self.settings_dialog = SettingsDialog(self._config, **gkw)

        self._all_popups = [
            self.vol_popup,
            self.batt_popup,
            self.wifi_popup,
            self.bt_popup,
            self.music_popup,
            self.cc_popup,
            self.spotlight_popup,
            self.notif_popup,
        ]
        self._all_dialogs = [
            self.about_dialog,
            self.force_quit_dialog,
            self.settings_dialog,
        ]

    # -------------------------------------------------------------- Config --

    def _apply_config(self, cfg: dict) -> None:
        self._sync_geometry()
        self._style_center_label()

        self.wifi_btn.setVisible(bool(cfg.get("show_wifi", True)))
        self.bt_btn.setVisible(bool(cfg.get("show_bluetooth", True)))
        self.music_btn.setVisible(bool(cfg.get("show_music", True)))
        self.vol_btn.setVisible(bool(cfg.get("show_volume", True)))
        self.search_btn.setVisible(bool(cfg.get("show_spotlight", True)))
        self.cc_btn.setVisible(bool(cfg.get("show_control_center", True)))

        tint = str(cfg.get("glass_tint_hex", "#1A1C24"))
        opacity = float(cfg.get("glass_opacity", 0.36))
        acrylic = bool(cfg.get("acrylic_blur", True))
        rounded = int(cfg.get("bar_corner_radius", 0)) > 0

        if self.isVisible():
            apply_acrylic_glass(int(self.winId()), tint, opacity, acrylic, rounded=rounded)
        for p in self._all_popups + self._all_dialogs + [self.hover_card]:
            p.update_glass_style(tint, opacity, acrylic)

        self._update_clock()
        self._update_battery_and_volume()
        self._sync_hotkey(bool(cfg.get("spotlight_hotkey", True)))
        self.tray_visibility_changed.emit(bool(cfg.get("show_tray_icon", True)))

        if not bool(cfg.get("auto_hide", True)):
            self._show_bar(instant=True)
        self.update()

    def _sync_geometry(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        bar_h = int(self._config.get("bar_height", 26))
        margin_x = int(self._config.get("bar_margin_x", 0))
        margin_top = int(self._config.get("bar_margin_top", 0))
        self.setFixedSize(max(600, geo.width() - margin_x * 2), bar_h)
        if self._bar_state == "shown":
            self.move(geo.x() + margin_x, geo.y() + margin_top)
        elif self._bar_state == "hidden":
            self.move(geo.x() + margin_x, geo.y() - bar_h)
        self._reposition_center_label()

    # ---------------------------------------------------- Global Hotkey -----

    def _sync_hotkey(self, enable: bool) -> None:
        try:
            hwnd = int(self.winId())
            if enable and not self._hotkey_registered:
                if user32.RegisterHotKey(hwnd, HOTKEY_SPOTLIGHT_ID, MOD_ALT | MOD_NOREPEAT, VK_SPACE):
                    self._hotkey_registered = True
            elif not enable and self._hotkey_registered:
                user32.UnregisterHotKey(hwnd, HOTKEY_SPOTLIGHT_ID)
                self._hotkey_registered = False
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self._sync_hotkey(False)
        self._edge_timer.stop()
        self._clock_timer.stop()
        self._fg_timer.stop()
        self._sys_timer.stop()
        self._wifi_timer.stop()
        self._media_timer.stop()
        self._hover_open_timer.stop()
        self._hover_hide_timer.stop()
        for t in (self._index_thread, self._wifi_thread, self._media_bt_thread):
            if t is not None and t.isRunning():
                t.wait(1500)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.removeNativeEventFilter(self._hotkey_filter)
        super().closeEvent(event)

    # --------------------------------------- 75ms Show / 25ms Hide Engine ---

    def _any_popup_open(self) -> bool:
        if self._menu_open:
            return True
        if self.hover_card.isVisible():
            return True
        if any(p.isVisible() for p in self._all_popups):
            return True
        if any(d.isVisible() for d in self._all_dialogs):
            return True
        if self._active_confirm is not None and self._active_confirm.isVisible():
            return True
        return False

    def _should_stay_visible(self) -> bool:
        if not self._config.get("auto_hide", True):
            return True
        if self._any_popup_open():
            return True
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return False
        geo = screen.geometry()
        cursor = QCursor.pos()
        cx, cy = cursor.x(), cursor.y()
        bar_h = self.height()
        margin_top = int(self._config.get("bar_margin_top", 0))
        margin = int(self._config.get("hide_margin_px", 8))
        return geo.x() <= cx <= geo.right() and cy <= geo.y() + margin_top + bar_h + margin

    def _poll_cursor_edge(self) -> None:
        if not self._config.get("auto_hide", True):
            if self._bar_state != "shown":
                self._show_bar(instant=True)
            return

        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        cursor = QCursor.pos()
        cx, cy = cursor.x(), cursor.y()
        trigger_px = int(self._config.get("trigger_edge_px", 4))
        bar_h = self.height()
        margin_top = int(self._config.get("bar_margin_top", 0))
        hide_margin = int(self._config.get("hide_margin_px", 8))

        in_x = geo.x() <= cx <= geo.right()

        if self._bar_state in ("hidden", "hiding"):
            if (in_x and cy <= geo.y() + trigger_px) or self._any_popup_open():
                self._show_bar(instant=False)
        elif self._bar_state in ("shown", "showing"):
            if time.monotonic() < self._peek_until:
                return
            if not self._any_popup_open():
                if (not in_x) or (cy > geo.y() + margin_top + bar_h + hide_margin):
                    self._hide_bar()

    def _stop_anim(self) -> None:
        if self._anim_group is not None:
            self._anim_group.stop()
            self._anim_group.deleteLater()
            self._anim_group = None

    def _show_bar(self, instant: bool = False) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        bar_h = int(self._config.get("bar_height", 26))
        margin_x = int(self._config.get("bar_margin_x", 0))
        margin_top = int(self._config.get("bar_margin_top", 0))
        rounded = int(self._config.get("bar_corner_radius", 0)) > 0
        target_pos = QPoint(geo.x() + margin_x, geo.y() + margin_top)
        hidden_pos = QPoint(geo.x() + margin_x, geo.y() - bar_h)

        self._stop_anim()

        was_hidden = not self.isVisible()
        if was_hidden:
            self.move(target_pos if instant else hidden_pos)
            self.setWindowOpacity(1.0 if instant else 0.0)
            self.show()
            hwnd = int(self.winId())
            make_window_no_activate(hwnd)
            apply_acrylic_glass(
                hwnd,
                tint_hex=str(self._config.get("glass_tint_hex", "#1A1C24")),
                opacity=float(self._config.get("glass_opacity", 0.36)),
                enabled=bool(self._config.get("acrylic_blur", True)),
                rounded=rounded,
            )
        self.raise_()

        if instant:
            self.move(target_pos)
            self.setWindowOpacity(1.0)
            self._bar_state = "shown"
            return

        duration = max(1, int(self._config.get("show_duration_ms", 75)))
        self._bar_state = "showing"

        group = QParallelAnimationGroup(self)
        pos_anim = QPropertyAnimation(self, b"pos", group)
        pos_anim.setDuration(duration)
        pos_anim.setStartValue(self.pos())
        pos_anim.setEndValue(target_pos)
        pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        op_anim = QPropertyAnimation(self, b"windowOpacity", group)
        op_anim.setDuration(duration)
        op_anim.setStartValue(self.windowOpacity())
        op_anim.setEndValue(1.0)
        op_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        group.addAnimation(pos_anim)
        group.addAnimation(op_anim)
        group.finished.connect(self._on_show_finished)
        self._anim_group = group
        group.start()

    def _on_show_finished(self) -> None:
        if self._bar_state == "showing":
            self._bar_state = "shown"

    def _hide_bar(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.geometry()
        bar_h = int(self._config.get("bar_height", 26))
        margin_x = int(self._config.get("bar_margin_x", 0))
        hidden_pos = QPoint(geo.x() + margin_x, geo.y() - bar_h)

        self._stop_anim()
        duration = max(1, int(self._config.get("hide_duration_ms", 25)))
        self._bar_state = "hiding"

        group = QParallelAnimationGroup(self)
        pos_anim = QPropertyAnimation(self, b"pos", group)
        pos_anim.setDuration(duration)
        pos_anim.setStartValue(self.pos())
        pos_anim.setEndValue(hidden_pos)
        pos_anim.setEasingCurve(QEasingCurve.Type.InCubic)

        op_anim = QPropertyAnimation(self, b"windowOpacity", group)
        op_anim.setDuration(duration)
        op_anim.setStartValue(self.windowOpacity())
        op_anim.setEndValue(0.0)
        op_anim.setEasingCurve(QEasingCurve.Type.InCubic)

        group.addAnimation(pos_anim)
        group.addAnimation(op_anim)
        group.finished.connect(self._on_hide_finished)
        self._anim_group = group
        group.start()

    def _on_hide_finished(self) -> None:
        if self._bar_state == "hiding":
            self._bar_state = "hidden"
            self.hide()

    def reveal_from_tray(self) -> None:
        self._show_bar(instant=False)

    # ---------------------------------------------------- Frosted Painting --

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        acrylic = bool(self._config.get("acrylic_blur", True))
        opacity = float(self._config.get("glass_opacity", 0.22))
        radius = min(h / 2.0, float(self._config.get("bar_corner_radius", 0)))

        # Ultra-transparent authentic macOS frosted glass bar matching Image 1 & 2
        grad = QLinearGradient(0, 0, 0, h)
        if acrylic:
            top_a = int(min(110, max(16, opacity * 105)))
            bot_a = int(min(130, max(24, opacity * 135)))
            grad.setColorAt(0.0, QColor(36, 40, 52, top_a))
            grad.setColorAt(1.0, QColor(20, 24, 34, bot_a))
        else:
            a = int(min(235, max(110, opacity * 230)))
            grad.setColorAt(0.0, QColor(36, 38, 46, a))
            grad.setColorAt(1.0, QColor(22, 24, 32, a))

        if radius > 0.5:
            rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
            path = QPainterPath()
            path.addRoundedRect(rect, radius, radius)
            p.fillPath(path, grad)
            p.setPen(QPen(QColor(255, 255, 255, 44), 1.0))
            p.drawPath(path)
        else:
            p.fillRect(QRectF(0.0, 0.0, w, h), grad)
            # Whisper-subtle classic macOS bottom edge hairline
            p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            p.drawLine(0, int(h - 1), int(w), int(h - 1))
        p.end()

    # -------------------------------------------------------- Live Updates --

    def _update_clock(self) -> None:
        now = datetime.datetime.now()
        use_24 = bool(self._config.get("clock_format_24h", False))
        show_sec = bool(self._config.get("clock_show_seconds", False))
        show_date = bool(self._config.get("clock_show_date", True))

        if use_24:
            t_fmt = "%H:%M:%S" if show_sec else "%H:%M"
        else:
            t_fmt = "%I:%M:%S %p" if show_sec else "%I:%M %p"

        t_str = now.strftime(t_fmt).lstrip("0")
        if show_date:
            d_str = now.strftime("%a %b ") + str(now.day)
            self.clock_btn.setText(f"{d_str}  {t_str}")
        else:
            self.clock_btn.setText(t_str)

    def _update_foreground_app(self) -> None:
        info = get_foreground_window_info(self._own_pid)
        if info:
            self._last_ext_win = info
            if self.app_btn.text() != info["app_name"]:
                self.app_btn.setText(info["app_name"])

    def _update_battery_and_volume(self) -> None:
        batt = get_battery_info()
        if batt["present"]:
            self.batt_btn.setVisible(True)
            self.batt_btn.setIcon(QIcon(battery_pixmap(batt["percent"], batt["plugged"])))
            if self._config.get("show_battery_percentage", True):
                self.batt_btn.setText(f' {batt["percent"]}%')
            else:
                self.batt_btn.setText("")
            self.batt_btn.setToolTip(f'Battery: {batt["percent"]}% ({batt["time_str"]})')
        else:
            # Show sleek AC battery icon if desktop without battery
            self.batt_btn.setVisible(True)
            self.batt_btn.setIcon(QIcon(battery_pixmap(100, True)))
            self.batt_btn.setText("")
            self.batt_btn.setToolTip("Power Adapter (AC)")

        lvl = self._volume.get_volume()
        muted = self._volume.is_muted()
        self._on_volume_changed(lvl, muted)

    def _on_volume_changed(self, level: int, muted: bool) -> None:
        self.vol_btn.setIcon(QIcon(volume_pixmap(level, muted, 15, "#FFFFFF")))

    def _poll_wifi_async(self) -> None:
        if self._wifi_thread is not None and self._wifi_thread.isRunning():
            return
        self._wifi_thread = WifiPollThread(self)
        self._wifi_thread.status_ready.connect(self._on_wifi_status)
        self._wifi_thread.start()

    def _on_wifi_status(self, status: dict) -> None:
        self._wifi_status = status
        conn = bool(status.get("connected") or status.get("ethernet"))
        sig = int(status.get("signal", 0))
        self.wifi_btn.setIcon(QIcon(wifi_pixmap(sig, conn, 15, "#FFFFFF")))

    def _poll_media_audio_bt_async(self, force_bt: bool = False) -> None:
        if self._media_bt_thread is not None and self._media_bt_thread.isRunning():
            return
        self._media_poll_count += 1
        do_bt = force_bt or (self._media_poll_count % 3 == 1)
        self._media_bt_thread = LiveMediaAudioBtThread(include_bt=do_bt, parent=self)
        self._media_bt_thread.data_ready.connect(self._on_media_audio_bt)
        self._media_bt_thread.start()

    def _on_media_audio_bt(self, media: dict, sources: list, bt: dict) -> None:
        self._media_info = media
        self._audio_sources = sources
        self.music_btn.setIcon(QIcon(music_pixmap(bool(media.get("is_playing")), 15, "#FFFFFF")))
        if bt:
            self._on_bt_status(bt)
        if self.music_popup.isVisible():
            self.music_popup.sync_media(media)

    def _on_bt_status(self, bt: dict) -> None:
        self._bt_status = bt
        enabled = bool(bt.get("enabled", False))
        connected = bool(bt.get("connected"))
        self.bt_btn.setIcon(QIcon(bluetooth_pixmap(15, "#FFFFFF", enabled=enabled, connected=connected)))

    # ---------------------------------------------- Classic macOS Hover Pills --

    def _bind_hover(self, btn: MenuBarButton, kind: str) -> None:
        btn.hovered_in.connect(lambda _b, k=kind, w=btn: self._schedule_hover_in(k, w))
        btn.hovered_out.connect(lambda _b: self._schedule_hover_out())

    def _schedule_hover_in(self, kind: str, btn: MenuBarButton) -> None:
        if self._menu_open or any(p.isVisible() for p in self._all_popups):
            return
        self._hover_hide_timer.stop()
        self._pending_hover = (kind, btn)
        # If a hover pill is already open, transition smoothly after 120ms; otherwise classic 360ms delay
        self._hover_open_timer.setInterval(120 if self.hover_card.isVisible() else 360)
        self._hover_open_timer.start()

    def _schedule_hover_out(self) -> None:
        self._hover_open_timer.stop()
        self._pending_hover = None
        if self.hover_card.isVisible():
            self._hover_hide_timer.start()

    def _trigger_pending_hover(self) -> None:
        if not self._pending_hover:
            return
        kind, btn = self._pending_hover
        self._pending_hover = None
        if self._menu_open or any(p.isVisible() for p in self._all_popups):
            return
        self._hover_target = kind
        ax = self._anchor_x(btn)
        top_y = self._popup_top_y()

        if kind == "wifi":
            self.hover_card.show_wifi_only(ax, top_y, self._wifi_status)
        elif kind == "bluetooth":
            self.hover_card.show_bt_only(ax, top_y, self._bt_status)
        elif kind == "music":
            self.hover_card.show_music(ax, top_y, self._media_info)
            self._poll_media_audio_bt_async(force_bt=False)
        elif kind == "sound":
            lvl = self._volume.get_volume()
            muted = self._volume.is_muted()
            self.hover_card.show_sound(ax, top_y, lvl, muted, self._audio_sources)
            self._poll_media_audio_bt_async(force_bt=False)
        elif kind == "battery":
            b = get_battery_info()
            src = "Power Adapter" if b["plugged"] else "Battery"
            self.hover_card.show_simple(ax, top_y, f'Battery · {b["percent"]}%', f'{src} · {b["time_str"]}')
        elif kind == "spotlight":
            self.hover_card.show_simple(ax, top_y, "Spotlight", "Alt+Space")
        elif kind == "control_center":
            self.hover_card.show_simple(ax, top_y, "Control Center")
        elif kind == "clock":
            now = datetime.datetime.now()
            self.hover_card.show_simple(ax, top_y, now.strftime("%A, %B %d"))

    def _check_hide_hover_card(self) -> None:
        if not self.hover_card.isVisible():
            return
        if self.hover_card.is_hovered():
            self._hover_hide_timer.start()
            return
        cursor = QCursor.pos()
        for btn in (
            self.batt_btn,
            self.music_btn,
            self.bt_btn,
            self.wifi_btn,
            self.vol_btn,
            self.search_btn,
            self.cc_btn,
            self.clock_btn,
        ):
            if btn.isVisible() and btn.rect().contains(btn.mapFromGlobal(cursor)):
                return
        self.hover_card.hide()
        self._hover_target = None

    # ------------------------------------------------------ Menu Helpers ----

    def _hide_all_popups(self, except_popup: Optional[QWidget] = None) -> None:
        self._hover_open_timer.stop()
        self._pending_hover = None
        if self.hover_card.isVisible():
            self.hover_card.hide()
        for p in self._all_popups:
            if p is not except_popup and p.isVisible():
                p.hide()

    def _make_menu(self) -> FrostedMenu:
        return FrostedMenu(
            parent=self,
            glass_tint=str(self._config.get("glass_tint_hex", "#121218")),
            glass_opacity=float(self._config.get("glass_opacity", 0.78)),
            acrylic=bool(self._config.get("acrylic_blur", True)),
        )

    def _exec_menu(self, btn: MenuBarButton, menu: FrostedMenu) -> None:
        self._hide_all_popups()
        self._menu_open = True
        btn.set_active(True)
        pos = btn.mapToGlobal(QPoint(0, self.height() - btn.y() + 4))
        try:
            menu.exec(pos)
        finally:
            btn.set_active(False)
            self._menu_open = False

    def _ext_hwnd(self) -> Optional[int]:
        hwnd = self._last_ext_win.get("hwnd", 0)
        return int(hwnd) if hwnd else None

    def _send_to_ext(self, *vks: int) -> None:
        hwnd = self._ext_hwnd()
        QTimer.singleShot(30, lambda: send_hotkey_to_window(hwnd, *vks))

    def _confirm_power(self, title: str, msg: str, btn_label: str, fn) -> None:
        self._active_confirm = PowerConfirmDialog(title, msg, btn_label, fn, **self._glass_kwargs())
        self._active_confirm.center_and_show()

    # --------------------------------------------------------- Left Menus ---

    def _open_apple_menu(self) -> None:
        m = self._make_menu()
        m.addAction("About This PC").triggered.connect(self.open_about)
        m.addSeparator()
        m.addAction("System Settings...").triggered.connect(lambda: open_target("ms-settings:"))
        m.addAction("Kaleka Bar Settings...").triggered.connect(self.open_settings)
        m.addAction("App Store...").triggered.connect(lambda: open_target("ms-windows-store:"))
        m.addSeparator()

        recent_menu = self._make_menu()
        recent_menu.setTitle("Recent Items")
        recents = get_recent_files(12)
        if recents:
            for name, path in recents:
                act = recent_menu.addAction(name[:42])
                act.triggered.connect(lambda _=False, p=path: open_target(p))
        else:
            empty = recent_menu.addAction("No Recent Items")
            empty.setEnabled(False)
        m.addMenu(recent_menu)

        m.addSeparator()
        m.addAction("Force Quit...").triggered.connect(self.open_force_quit)
        m.addSeparator()
        m.addAction("Sleep").triggered.connect(sleep_pc)
        m.addAction("Restart...").triggered.connect(
            lambda: self._confirm_power(
                "Restart",
                "Are you sure you want to restart your computer now?",
                "Restart",
                restart_pc,
            )
        )
        m.addAction("Shut Down...").triggered.connect(
            lambda: self._confirm_power(
                "Shut Down",
                "Are you sure you want to shut down your computer now?",
                "Shut Down",
                shutdown_pc,
            )
        )
        m.addSeparator()
        m.addAction("Lock Screen\tWin+L").triggered.connect(lock_screen)
        m.addAction(f"Log Out {getpass.getuser()}...").triggered.connect(
            lambda: self._confirm_power(
                "Log Out",
                f"Are you sure you want to log out {getpass.getuser()}?",
                "Log Out",
                logout_user,
            )
        )
        self._exec_menu(self.apple_btn, m)

    def _open_app_menu(self) -> None:
        app_name = self._last_ext_win.get("app_name", "Finder")
        hwnd = self._ext_hwnd()
        m = self._make_menu()
        m.addAction(f"About {app_name}").triggered.connect(self.open_about)
        m.addSeparator()
        m.addAction("Settings...\tCtrl+,").triggered.connect(
            lambda: self._send_to_ext(VK_CONTROL, VK_OEM_COMMA)
        )
        m.addSeparator()
        m.addAction(f"Minimize {app_name}").triggered.connect(
            lambda: minimize_window(hwnd) if hwnd else None
        )
        m.addAction("Hide Others").triggered.connect(
            lambda: hide_other_windows(hwnd or 0, self._own_pid)
        )
        m.addAction("Show All").triggered.connect(lambda: show_all_windows(self._own_pid))
        m.addSeparator()
        m.addAction(f"Quit {app_name}\tAlt+F4").triggered.connect(
            lambda: close_window(hwnd) if hwnd else None
        )
        self._exec_menu(self.app_btn, m)

    def _open_file_menu(self) -> None:
        m = self._make_menu()
        m.addAction("New Window\tCtrl+N").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("N")))
        m.addAction("New Tab\tCtrl+T").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("T")))
        m.addAction("Open...\tCtrl+O").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("O")))
        m.addSeparator()
        m.addAction("Save\tCtrl+S").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("S")))
        m.addAction("Save As...\tCtrl+Shift+S").triggered.connect(
            lambda: self._send_to_ext(VK_CONTROL, VK_SHIFT, ord("S"))
        )
        m.addSeparator()
        m.addAction("Print...\tCtrl+P").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("P")))
        m.addAction("Close Tab / Window\tCtrl+W").triggered.connect(
            lambda: self._send_to_ext(VK_CONTROL, ord("W"))
        )
        m.addSeparator()
        m.addAction("Open File Explorer\tWin+E").triggered.connect(lambda: open_target("explorer.exe"))
        self._exec_menu(self.menu_buttons["File"], m)

    def _open_edit_menu(self) -> None:
        m = self._make_menu()
        m.addAction("Undo\tCtrl+Z").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("Z")))
        m.addAction("Redo\tCtrl+Y").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("Y")))
        m.addSeparator()
        m.addAction("Cut\tCtrl+X").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("X")))
        m.addAction("Copy\tCtrl+C").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("C")))
        m.addAction("Paste\tCtrl+V").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("V")))
        m.addAction("Select All\tCtrl+A").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("A")))
        m.addSeparator()
        m.addAction("Find...\tCtrl+F").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("F")))
        m.addAction("Emoji & Symbols\tWin+.").triggered.connect(
            lambda: QTimer.singleShot(40, lambda: send_hotkey(VK_LWIN, VK_OEM_PERIOD))
        )
        m.addAction("Clipboard History\tWin+V").triggered.connect(
            lambda: QTimer.singleShot(40, lambda: send_hotkey(VK_LWIN, ord("V")))
        )
        self._exec_menu(self.menu_buttons["Edit"], m)

    def _open_view_menu(self) -> None:
        m = self._make_menu()
        m.addAction("Zoom In\tCtrl++").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, VK_OEM_PLUS))
        m.addAction("Zoom Out\tCtrl+-").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, VK_OEM_MINUS))
        m.addAction("Actual Size\tCtrl+0").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("0")))
        m.addSeparator()
        m.addAction("Reload\tCtrl+R").triggered.connect(lambda: self._send_to_ext(VK_CONTROL, ord("R")))
        m.addAction("Toggle Full Screen\tF11").triggered.connect(lambda: self._send_to_ext(VK_F11))
        m.addSeparator()
        pin_act = QAction("Always Pin Menu Bar (Disable Auto-Hide)", m)
        pin_act.setCheckable(True)
        pin_act.setChecked(not bool(self._config.get("auto_hide", True)))
        pin_act.triggered.connect(
            lambda checked: self._config.update({"auto_hide": not checked})
        )
        m.addAction(pin_act)
        self._exec_menu(self.menu_buttons["View"], m)

    def _open_go_menu(self) -> None:
        home = Path.home()
        m = self._make_menu()
        m.addAction("Desktop").triggered.connect(lambda: open_target(str(get_desktop_dir())))
        m.addAction("Documents").triggered.connect(lambda: open_target(str(home / "Documents")))
        m.addAction("Downloads").triggered.connect(lambda: open_target(str(home / "Downloads")))
        m.addAction("Pictures").triggered.connect(lambda: open_target(str(home / "Pictures")))
        m.addAction("Home").triggered.connect(lambda: open_target(str(home)))
        m.addSeparator()
        m.addAction("This PC").triggered.connect(lambda: open_target("shell:MyComputerFolder"))
        m.addAction("Recycle Bin").triggered.connect(lambda: open_target("shell:RecycleBinFolder"))
        m.addSeparator()
        m.addAction("Terminal").triggered.connect(lambda: open_target("wt.exe"))
        m.addAction("Activity Monitor (Task Manager)").triggered.connect(
            lambda: open_target("taskmgr.exe")
        )
        self._exec_menu(self.menu_buttons["Go"], m)

    def _open_window_menu(self) -> None:
        hwnd = self._ext_hwnd()
        m = self._make_menu()
        m.addAction("Minimize").triggered.connect(lambda: minimize_window(hwnd) if hwnd else None)
        m.addAction("Zoom / Maximize").triggered.connect(
            lambda: maximize_or_restore_window(hwnd) if hwnd else None
        )
        m.addAction("Snap Window Left").triggered.connect(lambda: self._send_to_ext(VK_LWIN, VK_LEFT))
        m.addAction("Snap Window Right").triggered.connect(lambda: self._send_to_ext(VK_LWIN, VK_RIGHT))
        m.addSeparator()
        m.addAction("Show Desktop\tWin+D").triggered.connect(
            lambda: QTimer.singleShot(30, lambda: send_hotkey(VK_LWIN, ord("D")))
        )
        m.addAction("Mission Control\tWin+Tab").triggered.connect(
            lambda: QTimer.singleShot(30, lambda: send_hotkey(VK_LWIN, VK_TAB))
        )
        m.addSeparator()

        windows = list_open_windows(self._own_pid)[:12]
        if windows:
            for w in windows:
                label = f'{w["app_name"]} — {w["title"][:34]}'
                act = m.addAction(label)
                act.triggered.connect(lambda _=False, h=w["hwnd"]: focus_window(h))
        else:
            none_act = m.addAction("No Open Windows")
            none_act.setEnabled(False)
        self._exec_menu(self.menu_buttons["Window"], m)

    def _open_help_menu(self) -> None:
        m = self._make_menu()
        m.addAction("Spotlight Search\tAlt+Space").triggered.connect(self.open_spotlight)
        m.addAction("Kaleka Bar Settings...").triggered.connect(self.open_settings)
        m.addAction("Edit settings.json").triggered.connect(
            lambda: open_target(str(self._config.path))
        )
        m.addAction("Open Install Folder").triggered.connect(
            lambda: open_target(str(self._config.path.parent))
        )
        m.addSeparator()
        m.addAction("About Kaleka Menu Bar").triggered.connect(self.open_about)
        m.addAction("Quit Kaleka Menu Bar").triggered.connect(self.quit_requested.emit)
        self._exec_menu(self.menu_buttons["Help"], m)

    # ------------------------------------------------------- Right Popups ---

    def _anchor_x(self, btn: QWidget) -> int:
        return btn.mapToGlobal(QPoint(btn.width(), 0)).x()

    def _popup_top_y(self) -> int:
        return int(self._config.get("bar_margin_top", 0)) + self.height()

    def _toggle_volume_popup(self) -> None:
        if self.vol_popup.isVisible():
            self.vol_popup.hide()
            return
        self._hide_all_popups(self.vol_popup)
        self.vol_btn.set_active(True)
        self.vol_popup.open_at(self._anchor_x(self.vol_btn), self._popup_top_y(), self._audio_sources)

    def _toggle_battery_popup(self) -> None:
        if self.batt_popup.isVisible():
            self.batt_popup.hide()
            return
        self._hide_all_popups(self.batt_popup)
        self.batt_btn.set_active(True)
        self.batt_popup.open_at(self._anchor_x(self.batt_btn), self._popup_top_y())

    def _toggle_wifi_popup(self) -> None:
        if self.wifi_popup.isVisible():
            self.wifi_popup.hide()
            return
        self._hide_all_popups(self.wifi_popup)
        self.wifi_btn.set_active(True)
        self.wifi_popup.open_at(self._anchor_x(self.wifi_btn), self._popup_top_y())

    def _toggle_bt_popup(self) -> None:
        if self.bt_popup.isVisible():
            self.bt_popup.hide()
            return
        self._hide_all_popups(self.bt_popup)
        self.bt_btn.set_active(True)
        self.bt_popup.open_at(self._anchor_x(self.bt_btn), self._popup_top_y(), self._bt_status)

    def _toggle_music_popup(self) -> None:
        if self.music_popup.isVisible():
            self.music_popup.hide()
            return
        self._hide_all_popups(self.music_popup)
        self.music_btn.set_active(True)
        self.music_popup.open_at(self._anchor_x(self.music_btn), self._popup_top_y(), self._media_info)

    def _toggle_control_center(self) -> None:
        if self.cc_popup.isVisible():
            self.cc_popup.hide()
            return
        self._hide_all_popups(self.cc_popup)
        self.cc_btn.set_active(True)
        self.cc_popup.open_at(self._anchor_x(self.cc_btn), self._popup_top_y(), self._wifi_status)

    def _toggle_notification_center(self) -> None:
        if self.notif_popup.isVisible():
            self.notif_popup.hide()
            return
        self._hide_all_popups(self.notif_popup)
        self.clock_btn.set_active(True)
        self.notif_popup.open_at(self._anchor_x(self.clock_btn), self._popup_top_y())

    def open_spotlight(self) -> None:
        if self.spotlight_popup.isVisible():
            self.spotlight_popup.hide()
            return
        self._hide_all_popups(self.spotlight_popup)
        self.search_btn.set_active(True)
        self.spotlight_popup.open_centered()

    def _handle_spotlight_internal(self, cmd: str) -> None:
        if cmd == "settings":
            self.open_settings()
        elif cmd == "about":
            self.open_about()
        elif cmd == "force_quit":
            self.open_force_quit()

    def open_settings(self) -> None:
        self._hide_all_popups()
        self.settings_dialog.open_dialog()

    def open_about(self) -> None:
        self._hide_all_popups()
        self.about_dialog.center_and_show()

    def open_force_quit(self) -> None:
        self._hide_all_popups()
        self.force_quit_dialog.open_dialog()
