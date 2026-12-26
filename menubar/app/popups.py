"""macOS frosted dark popups: Control Center, Spotlight, Notification Center, Wi-Fi, Volume, Battery."""

from __future__ import annotations

import calendar
import datetime
import urllib.parse
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager, get_notes_path
from app.icons import (
    apple_music_art_placeholder,
    bluetooth_pixmap,
    media_next_pixmap,
    media_pause_pixmap,
    media_play_pixmap,
    media_prev_pixmap,
    moon_pixmap,
    music_pixmap,
    search_pixmap,
    spotify_pixmap,
    sun_pixmap,
    volume_pixmap,
    wifi_pixmap,
)
from app.system_info import (
    BrightnessController,
    SpotlightIndex,
    VolumeController,
    connect_wifi,
    control_media,
    disconnect_wifi,
    get_active_audio_sources,
    get_battery_info,
    get_bluetooth_status,
    get_live_system_stats,
    get_now_playing_info,
    get_wifi_status,
    launch_spotify_item,
    scan_wifi_networks,
    seek_media_position,
    set_bluetooth_enabled,
    set_power_plan,
)
from app.widgets import ControlToggleRow, FrostedGlassPopup, GlassCard, MacMediaTimeline, MacPillSlider
from app.win32_utils import (
    VK_LWIN,
    VK_MEDIA_NEXT_TRACK,
    VK_MEDIA_PLAY_PAUSE,
    VK_MEDIA_PREV_TRACK,
    empty_recycle_bin,
    lock_screen,
    open_target,
    send_hotkey,
    send_media_key,
    sleep_pc,
)


SUBTLE_BTN_STYLE = """
QPushButton {
    background: rgba(255, 255, 255, 16);
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 24);
    border-radius: 8px;
    padding: 6px 10px;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 12px;
    font-weight: 500;
}
QPushButton:hover {
    background: rgba(255, 255, 255, 32);
}
QPushButton:pressed {
    background: rgba(255, 255, 255, 48);
}
"""

FOOTER_LINK_STYLE = """
QPushButton {
    background: transparent;
    color: rgba(245, 245, 247, 215);
    border: none;
    border-radius: 7px;
    padding: 6px 8px;
    text-align: left;
    font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
    font-size: 12.5px;
}
QPushButton:hover {
    background: rgba(255, 255, 255, 22);
    color: #FFFFFF;
}
"""

LABEL_HEADER_STYLE = (
    'color: #F5F5F7; font-size: 13px; font-weight: 600; '
    'font-family: "Segoe UI Variable", "Segoe UI", sans-serif;'
)
LABEL_DIM_STYLE = (
    'color: rgba(245, 245, 247, 165); font-size: 11.5px; '
    'font-family: "Segoe UI Variable", "Segoe UI", sans-serif;'
)


def _divider() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet("background: rgba(255, 255, 255, 24); border: none;")
    return line


def _position_below_anchor(popup: QWidget, anchor_x: int, top_y: int) -> None:
    screen = QGuiApplication.primaryScreen()
    if screen:
        geo = screen.geometry()
        x = min(max(geo.x() + 8, anchor_x - popup.width() + 28), geo.right() - popup.width() - 8)
        y = geo.y() + top_y + 6
    else:
        x = max(8, anchor_x - popup.width())
        y = top_y + 6
    popup.move(x, y)


class WifiScanThread(QThread):
    finished_scan = pyqtSignal(dict, list)

    def run(self) -> None:
        status = get_wifi_status()
        nets = scan_wifi_networks()
        self.finished_scan.emit(status, nets)


class VolumePopup(FrostedGlassPopup):
    volume_updated = pyqtSignal(int, bool)

    def __init__(self, volume_ctrl: VolumeController, **glass_kw) -> None:
        super().__init__(**glass_kw)
        self._vol = volume_ctrl
        self.setFixedWidth(290)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("Sound")
        title.setStyleSheet(LABEL_HEADER_STYLE)
        self.pct_lbl = QLabel("50%")
        self.pct_lbl.setStyleSheet(LABEL_DIM_STYLE)
        self.mute_btn = QPushButton("Mute")
        self.mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mute_btn.setStyleSheet(SUBTLE_BTN_STYLE)
        self.mute_btn.setFixedHeight(26)
        self.mute_btn.clicked.connect(self._toggle_mute)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.pct_lbl)
        top.addSpacing(6)
        top.addWidget(self.mute_btn)
        root.addLayout(top)

        self.slider = MacPillSlider(50, volume_pixmap(50, False, 13, "#1C1C22"))
        self.slider.valueChanged.connect(self._on_slide)
        root.addWidget(self.slider)

        self.sources_lbl = QLabel("No active audio tabs")
        self.sources_lbl.setWordWrap(True)
        self.sources_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(self.sources_lbl)

        root.addWidget(_divider())

        settings_btn = QPushButton("Sound Settings...")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setStyleSheet(FOOTER_LINK_STYLE)
        settings_btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:sound")))
        root.addWidget(settings_btn)

    def open_at(self, anchor_x: int, bar_h: int, audio_sources: Optional[list] = None) -> None:
        level = self._vol.get_volume()
        muted = self._vol.is_muted()
        self._sync_ui(level, muted)
        if audio_sources:
            lines = [f'● {s["app"]}: {s["tab_title"][:34]}' for s in audio_sources[:4]]
            self.sources_lbl.setText("Playing Audio:\n" + "\n".join(lines))
        else:
            self.sources_lbl.setText("No tab or app currently playing sound")
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()

    def _sync_ui(self, level: int, muted: bool) -> None:
        self.slider.setValue(0 if muted else level, emit=False)
        self.slider.setIcon(volume_pixmap(level, muted, 13, "#1C1C22"))
        self.pct_lbl.setText("Muted" if muted else f"{level}%")
        self.mute_btn.setText("Unmute" if muted else "Mute")

    def _on_slide(self, val: int) -> None:
        self._vol.set_volume(val)
        muted = val == 0
        self._sync_ui(val, muted)
        self.volume_updated.emit(val, muted)

    def _toggle_mute(self) -> None:
        muted = self._vol.toggle_mute()
        level = self._vol.get_volume()
        self._sync_ui(level, muted)
        self.volume_updated.emit(level, muted)


class BatteryPopup(FrostedGlassPopup):
    def __init__(self, **glass_kw) -> None:
        super().__init__(**glass_kw)
        self.setFixedWidth(285)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top = QHBoxLayout()
        title = QLabel("Battery")
        title.setStyleSheet(LABEL_HEADER_STYLE)
        self.pct_lbl = QLabel("100%")
        self.pct_lbl.setStyleSheet(
            'color: #F5F5F7; font-size: 13px; font-weight: 600; font-family: "Segoe UI Variable", sans-serif;'
        )
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.pct_lbl)
        root.addLayout(top)

        self.source_lbl = QLabel("Power Source: Power Adapter")
        self.source_lbl.setStyleSheet(LABEL_DIM_STYLE)
        self.time_lbl = QLabel("Fully Charged")
        self.time_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(self.source_lbl)
        root.addWidget(self.time_lbl)

        root.addWidget(_divider())

        mode_lbl = QLabel("Energy Mode")
        mode_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(mode_lbl)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        for label, key in [("Low Power", "saver"), ("Balanced", "balanced"), ("High", "performance")]:
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(SUBTLE_BTN_STYLE)
            b.clicked.connect(lambda _=False, m=key: self._apply_plan(m))
            mode_row.addWidget(b)
        root.addLayout(mode_row)

        root.addWidget(_divider())

        settings_btn = QPushButton("Battery Settings...")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setStyleSheet(FOOTER_LINK_STYLE)
        settings_btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:powersleep")))
        root.addWidget(settings_btn)

    def _apply_plan(self, mode: str) -> None:
        set_power_plan(mode)
        self.time_lbl.setText(f"Switched to {mode.capitalize()} mode")

    def open_at(self, anchor_x: int, bar_h: int) -> None:
        info = get_battery_info()
        if info["present"]:
            self.pct_lbl.setText(f'{info["percent"]}%')
            src = "Power Adapter" if info["plugged"] else "Battery"
            self.source_lbl.setText(f"Power Source: {src}")
            self.time_lbl.setText(info["time_str"])
        else:
            self.pct_lbl.setText("AC")
            self.source_lbl.setText("Power Source: Desktop AC Power")
            self.time_lbl.setText("No internal battery detected")
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()


class WifiPopup(FrostedGlassPopup):
    wifi_changed = pyqtSignal()

    def __init__(self, **glass_kw) -> None:
        super().__init__(**glass_kw)
        self.setFixedWidth(300)
        self._scanner: Optional[WifiScanThread] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top = QHBoxLayout()
        title = QLabel("Wi-Fi")
        title.setStyleSheet(LABEL_HEADER_STYLE)
        self.disconnect_btn = QPushButton("Disconnect")
        self.disconnect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.disconnect_btn.setStyleSheet(SUBTLE_BTN_STYLE)
        self.disconnect_btn.setFixedHeight(25)
        self.disconnect_btn.clicked.connect(self._on_disconnect)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.disconnect_btn)
        root.addLayout(top)

        self.status_lbl = QLabel("Checking connection...")
        self.status_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(self.status_lbl)

        root.addWidget(_divider())

        other_lbl = QLabel("Nearby Networks")
        other_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(other_lbl)

        self.net_scroll = QScrollArea()
        self.net_scroll.setWidgetResizable(True)
        self.net_scroll.setFixedHeight(175)
        self.net_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.net_scroll.setStyleSheet("background: transparent;")
        self.net_container = QWidget()
        self.net_container.setStyleSheet("background: transparent;")
        self.net_layout = QVBoxLayout(self.net_container)
        self.net_layout.setContentsMargins(0, 0, 0, 0)
        self.net_layout.setSpacing(3)
        self.net_scroll.setWidget(self.net_container)
        root.addWidget(self.net_scroll)

        root.addWidget(_divider())

        settings_btn = QPushButton("Wi-Fi Settings...")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setStyleSheet(FOOTER_LINK_STYLE)
        settings_btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:network-wifi")))
        root.addWidget(settings_btn)

    def _clear_nets(self) -> None:
        while self.net_layout.count():
            item = self.net_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _on_disconnect(self) -> None:
        disconnect_wifi()
        self.status_lbl.setText("Disconnecting...")
        QTimer.singleShot(800, self.wifi_changed.emit)
        self.hide()

    def _on_connect(self, ssid: str) -> None:
        connect_wifi(ssid)
        self.status_lbl.setText(f"Connecting to {ssid}...")
        QTimer.singleShot(1500, self.wifi_changed.emit)
        self.hide()

    def _populate_scan(self, status: dict, nets: list) -> None:
        if status["connected"]:
            self.status_lbl.setText(f'Connected to {status["ssid"]}  ·  {status["signal"]}%  ·  {status["ip"]}')
            self.disconnect_btn.setVisible(True)
        elif status["ethernet"]:
            self.status_lbl.setText(f'Ethernet Connected  ·  {status["ip"]}')
            self.disconnect_btn.setVisible(False)
        else:
            self.status_lbl.setText("Not Connected")
            self.disconnect_btn.setVisible(False)

        self._clear_nets()
        if not nets:
            empty = QLabel("No Wi-Fi networks found")
            empty.setStyleSheet(LABEL_DIM_STYLE)
            self.net_layout.addWidget(empty)
        else:
            for n in nets:
                ssid = n["ssid"]
                sig = n["signal"]
                is_curr = status["connected"] and ssid == status["ssid"]
                btn = QPushButton(f'{"✓ " if is_curr else "   "}{ssid}   ({sig}%)')
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(
                    """
                    QPushButton {
                        background: transparent;
                        color: #F5F5F7;
                        border: none;
                        border-radius: 7px;
                        padding: 6px 8px;
                        text-align: left;
                        font-size: 12px;
                        font-family: "Segoe UI Variable", sans-serif;
                    }
                    QPushButton:hover {
                        background: rgba(10, 132, 255, 190);
                    }
                    """
                )
                btn.clicked.connect(lambda _=False, s=ssid: self._on_connect(s))
                self.net_layout.addWidget(btn)
        self.net_layout.addStretch()

    def open_at(self, anchor_x: int, bar_h: int) -> None:
        self._clear_nets()
        scanning = QLabel("Scanning nearby networks...")
        scanning.setStyleSheet(LABEL_DIM_STYLE)
        self.net_layout.addWidget(scanning)
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()

        if self._scanner is not None and self._scanner.isRunning():
            return
        self._scanner = WifiScanThread(self)
        self._scanner.finished_scan.connect(self._populate_scan)
        self._scanner.start()


class ControlCenterPopup(FrostedGlassPopup):
    """Full macOS Control Center frosted glass bento popup."""

    dnd_toggled = pyqtSignal(bool)
    volume_updated = pyqtSignal(int, bool)
    open_settings_requested = pyqtSignal()

    def __init__(
        self,
        volume_ctrl: VolumeController,
        brightness_ctrl: BrightnessController,
        **glass_kw,
    ) -> None:
        super().__init__(**glass_kw)
        self._vol = volume_ctrl
        self._bright = brightness_ctrl
        self._dnd = False
        self._pending_brightness: Optional[int] = None
        self._bright_timer = QTimer(self)
        self._bright_timer.setSingleShot(True)
        self._bright_timer.setInterval(40)
        self._bright_timer.timeout.connect(self._apply_pending_brightness)
        self.setFixedWidth(342)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # --- Top Bento Row ---
        top_grid = QGridLayout()
        top_grid.setSpacing(10)

        # Left card: Connectivity (Wi-Fi, Bluetooth, Network)
        conn_card = GlassCard()
        conn_l = QVBoxLayout(conn_card)
        conn_l.setContentsMargins(6, 6, 6, 6)
        conn_l.setSpacing(2)

        self.wifi_row = ControlToggleRow(
            "Wi-Fi", "Checking...", wifi_pixmap(100, True, 15), active=True
        )
        self.wifi_row.clicked.connect(lambda: (self.hide(), open_target("ms-settings:network-wifi")))

        self.bt_row = ControlToggleRow(
            "Bluetooth", "Settings", bluetooth_pixmap(15), active=True
        )
        self.bt_row.clicked.connect(lambda: (self.hide(), open_target("ms-settings:bluetooth")))

        self.airdrop_row = ControlToggleRow(
            "Nearby Share", "Windows Share", sun_pixmap(14), active=False
        )
        self.airdrop_row.clicked.connect(
            lambda: (self.hide(), open_target("ms-settings:crossdevice"))
        )

        conn_l.addWidget(self.wifi_row)
        conn_l.addWidget(self.bt_row)
        conn_l.addWidget(self.airdrop_row)
        top_grid.addWidget(conn_card, 0, 0, 2, 1)

        # Right-top card: Focus / Do Not Disturb
        dnd_card = GlassCard()
        dnd_l = QVBoxLayout(dnd_card)
        dnd_l.setContentsMargins(6, 8, 6, 8)
        self.dnd_row = ControlToggleRow(
            "Focus", "Off", moon_pixmap(15), active=False, accent="#5E5CE6"
        )
        self.dnd_row.clicked.connect(self._toggle_dnd)
        dnd_l.addWidget(self.dnd_row)
        top_grid.addWidget(dnd_card, 0, 1)

        # Right-bottom row: Screenshot & Lock tiles
        mini_row = QHBoxLayout()
        mini_row.setSpacing(10)

        shot_btn = self._mini_tile("Capture", "Screenshot", lambda: (self.hide(), open_target("ms-screenclip:")))
        lock_btn = self._mini_tile("Lock", "Screen", lambda: (self.hide(), lock_screen()))
        mini_row.addWidget(shot_btn)
        mini_row.addWidget(lock_btn)
        top_grid.addLayout(mini_row, 1, 1)

        top_grid.setColumnStretch(0, 1)
        top_grid.setColumnStretch(1, 1)
        root.addLayout(top_grid)

        # --- Display Brightness Card ---
        bright_card = GlassCard()
        bl = QVBoxLayout(bright_card)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(6)
        b_head = QHBoxLayout()
        b_lbl = QLabel("Display")
        b_lbl.setStyleSheet(LABEL_HEADER_STYLE)
        self.bright_pct_lbl = QLabel("80%")
        self.bright_pct_lbl.setStyleSheet(LABEL_DIM_STYLE)
        b_head.addWidget(b_lbl)
        b_head.addStretch()
        b_head.addWidget(self.bright_pct_lbl)
        bl.addLayout(b_head)

        self.bright_slider = MacPillSlider(80, sun_pixmap(13, "#1C1C22"))
        self.bright_slider.valueChanged.connect(self._on_brightness)
        bl.addWidget(self.bright_slider)
        root.addWidget(bright_card)

        # --- Sound Volume Card ---
        sound_card = GlassCard()
        sl = QVBoxLayout(sound_card)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(6)
        s_head = QHBoxLayout()
        s_lbl = QLabel("Sound")
        s_lbl.setStyleSheet(LABEL_HEADER_STYLE)
        self.sound_pct_lbl = QLabel("50%")
        self.sound_pct_lbl.setStyleSheet(LABEL_DIM_STYLE)
        s_head.addWidget(s_lbl)
        s_head.addStretch()
        s_head.addWidget(self.sound_pct_lbl)
        sl.addLayout(s_head)

        self.sound_slider = MacPillSlider(50, volume_pixmap(50, False, 13, "#1C1C22"))
        self.sound_slider.valueChanged.connect(self._on_volume)
        sl.addWidget(self.sound_slider)
        root.addWidget(sound_card)

        # --- Now Playing Media Card ---
        media_card = GlassCard()
        ml = QHBoxLayout(media_card)
        ml.setContentsMargins(12, 10, 12, 10)
        ml.setSpacing(8)
        m_info = QVBoxLayout()
        m_info.setSpacing(1)
        m_title = QLabel("Now Playing")
        m_title.setStyleSheet(LABEL_HEADER_STYLE)
        m_sub = QLabel("Media Controls")
        m_sub.setStyleSheet(LABEL_DIM_STYLE)
        m_info.addWidget(m_title)
        m_info.addWidget(m_sub)
        ml.addLayout(m_info, 1)

        for glyph, vk in [("⏮", VK_MEDIA_PREV_TRACK), ("⏯", VK_MEDIA_PLAY_PAUSE), ("⏭", VK_MEDIA_NEXT_TRACK)]:
            mb = QPushButton(glyph)
            mb.setFixedSize(32, 32)
            mb.setCursor(Qt.CursorShape.PointingHandCursor)
            mb.setStyleSheet(
                """
                QPushButton {
                    background: rgba(255, 255, 255, 20);
                    color: #F5F5F7;
                    border: none;
                    border-radius: 16px;
                    font-size: 13px;
                }
                QPushButton:hover { background: rgba(255, 255, 255, 42); }
                """
            )
            mb.clicked.connect(lambda _=False, key=vk: send_media_key(key))
            ml.addWidget(mb)
        root.addWidget(media_card)

        # --- Bottom Stats + Kaleka Settings ---
        foot_card = GlassCard()
        fl = QHBoxLayout(foot_card)
        fl.setContentsMargins(12, 8, 10, 8)
        fl.setSpacing(10)
        self.stats_lbl = QLabel("CPU 0%  ·  RAM 0%")
        self.stats_lbl.setStyleSheet(LABEL_DIM_STYLE)
        fl.addWidget(self.stats_lbl, 1)

        gear_btn = QPushButton("Kaleka Settings")
        gear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        gear_btn.setStyleSheet(SUBTLE_BTN_STYLE)
        gear_btn.clicked.connect(lambda: (self.hide(), self.open_settings_requested.emit()))
        fl.addWidget(gear_btn)
        root.addWidget(foot_card)

    def _mini_tile(self, title: str, sub: str, callback: Callable[[], None]) -> QPushButton:
        btn = QPushButton(f"{title}\n{sub}")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(64)
        btn.setStyleSheet(
            """
            QPushButton {
                background: rgba(255, 255, 255, 18);
                color: #F5F5F7;
                border: 1px solid rgba(255, 255, 255, 24);
                border-radius: 12px;
                font-family: "Segoe UI Variable", sans-serif;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 34); }
            """
        )
        btn.clicked.connect(callback)
        return btn

    def _toggle_dnd(self) -> None:
        self._dnd = not self._dnd
        self.dnd_row.set_active(self._dnd)
        self.dnd_row.set_subtitle("Do Not Disturb" if self._dnd else "Off")
        self.dnd_toggled.emit(self._dnd)

    def _on_brightness(self, val: int) -> None:
        self.bright_pct_lbl.setText(f"{val}%")
        self._pending_brightness = val
        self._bright_timer.start()

    def _apply_pending_brightness(self) -> None:
        if self._pending_brightness is not None:
            self._bright.set_brightness(self._pending_brightness)

    def _on_volume(self, val: int) -> None:
        self.sound_pct_lbl.setText(f"{val}%")
        self._vol.set_volume(val)
        self.sound_slider.setIcon(volume_pixmap(val, val == 0, 13, "#1C1C22"))
        self.volume_updated.emit(val, val == 0)

    def open_at(self, anchor_x: int, bar_h: int, wifi_status: dict) -> None:
        # Sync Wi-Fi row
        conn = wifi_status.get("connected", False) or wifi_status.get("ethernet", False)
        self.wifi_row.set_active(conn)
        self.wifi_row.set_subtitle(wifi_status.get("ssid", "Not Connected")[:18])

        # Sync Sound
        lvl = self._vol.get_volume()
        muted = self._vol.is_muted()
        self.sound_slider.setValue(0 if muted else lvl, emit=False)
        self.sound_slider.setIcon(volume_pixmap(lvl, muted, 13, "#1C1C22"))
        self.sound_pct_lbl.setText("Muted" if muted else f"{lvl}%")

        # Sync Brightness
        br = self._bright.get_brightness()
        if br is not None:
            self.bright_slider.setValue(br, emit=False)
            self.bright_pct_lbl.setText(f"{br}%")
        else:
            self.bright_pct_lbl.setText("N/A")

        # Sync live stats
        st = get_live_system_stats()
        self.stats_lbl.setText(f'CPU {st["cpu_pct"]:.0f}%  ·  RAM {st["ram_pct"]:.0f}%')

        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()


class SpotlightPopup(FrostedGlassPopup):
    """Authentic floating macOS Spotlight frosted search overlay."""

    internal_action = pyqtSignal(str)

    def __init__(self, index: SpotlightIndex, **glass_kw) -> None:
        super().__init__(radius=16, **glass_kw)
        self._index = index
        self._results: list[dict[str, str]] = []
        self.setFixedWidth(580)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Search input row
        in_row = QHBoxLayout()
        in_row.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(search_pixmap(20, "#F5F5F7"))
        in_row.addWidget(icon_lbl)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Spotlight Search  (Apps, Files, Math e.g. 25*14, Commands...)")
        self.search_edit.setStyleSheet(
            """
            QLineEdit {
                background: transparent;
                color: #FFFFFF;
                border: none;
                font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
                font-size: 18px;
                font-weight: 400;
                selection-background-color: #0A84FF;
            }
            """
        )
        self.search_edit.textChanged.connect(self._on_query)
        self.search_edit.returnPressed.connect(self._launch_selected)
        in_row.addWidget(self.search_edit, 1)

        esc_lbl = QLabel("ESC")
        esc_lbl.setStyleSheet(
            "color: rgba(255,255,255,110); background: rgba(255,255,255,18); "
            "border-radius: 5px; padding: 2px 6px; font-size: 10px; font-weight: 600;"
        )
        in_row.addWidget(esc_lbl)
        root.addLayout(in_row)

        root.addWidget(_divider())

        self.list_widget = QListWidget()
        self.list_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list_widget.setMaximumHeight(320)
        self.list_widget.setStyleSheet(
            """
            QListWidget {
                background: transparent;
                border: none;
                outline: none;
                color: #F5F5F7;
                font-family: "Segoe UI Variable", "Segoe UI", sans-serif;
                font-size: 13px;
            }
            QListWidget::item {
                padding: 8px 10px;
                border-radius: 8px;
                margin: 1px 0px;
            }
            QListWidget::item:selected {
                background: #0A84FF;
                color: #FFFFFF;
            }
            QListWidget::item:hover:!selected {
                background: rgba(255, 255, 255, 22);
            }
            """
        )
        self.list_widget.itemClicked.connect(lambda _item: self._launch_selected())
        root.addWidget(self.list_widget)

    def open_centered(self) -> None:
        self.search_edit.clear()
        self._on_query("")
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + max(110, int(geo.height() * 0.18))
            self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()
        self.search_edit.setFocus()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key.Key_Down:
            row = self.list_widget.currentRow()
            if row < self.list_widget.count() - 1:
                self.list_widget.setCurrentRow(row + 1)
            return
        if key == Qt.Key.Key_Up:
            row = self.list_widget.currentRow()
            if row > 0:
                self.list_widget.setCurrentRow(row - 1)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._launch_selected()
            return
        super().keyPressEvent(event)

    def _on_query(self, text: str) -> None:
        self._results = self._index.search(text, limit=8)
        self.list_widget.clear()
        for res in self._results:
            badge = res["kind"].upper()
            item = QListWidgetItem(f'[{badge}]   {res["title"]}   —   {res["subtitle"]}')
            self.list_widget.addItem(item)
        if self._results:
            self.list_widget.setCurrentRow(0)
        self.list_widget.setFixedHeight(min(320, max(44, len(self._results) * 38 + 8)))
        self.adjustSize()

    def _launch_selected(self) -> None:
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._results):
            return
        action = self._results[row]["action"]
        self.hide()

        if action.startswith("copy:"):
            QApplication.clipboard().setText(action[5:])
        elif action.startswith("web:"):
            q = urllib.parse.quote_plus(action[4:])
            open_target(f"https://www.google.com/search?q={q}")
        elif action.startswith("uri:") or action.startswith("exe:") or action.startswith("file:"):
            target = action.split(":", 1)[1]
            open_target(target)
        elif action.startswith("internal:"):
            cmd = action.split(":", 1)[1]
            if cmd == "lock":
                lock_screen()
            elif cmd == "sleep":
                sleep_pc()
            else:
                self.internal_action.emit(cmd)


class NotificationCenterPopup(FrostedGlassPopup):
    """Right-side macOS Date, Calendar, System Monitor, and Quick Notes drawer."""

    open_settings_requested = pyqtSignal()

    def __init__(self, **glass_kw) -> None:
        super().__init__(radius=16, **glass_kw)
        self.setFixedWidth(346)
        now = datetime.date.today()
        self._cal_year = now.year
        self._cal_month = now.month

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Date header
        hdr = QHBoxLayout()
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(1)
        self.date_title = QLabel()
        self.date_title.setStyleSheet(
            'color: #FFFFFF; font-size: 16px; font-weight: 700; font-family: "Segoe UI Variable", sans-serif;'
        )
        self.time_sub = QLabel()
        self.time_sub.setStyleSheet(LABEL_DIM_STYLE)
        hdr_col.addWidget(self.date_title)
        hdr_col.addWidget(self.time_sub)
        hdr.addLayout(hdr_col, 1)

        win_notif = QPushButton("Alerts")
        win_notif.setCursor(Qt.CursorShape.PointingHandCursor)
        win_notif.setStyleSheet(SUBTLE_BTN_STYLE)
        win_notif.setToolTip("Open Windows Notification Center (Win+N)")
        win_notif.clicked.connect(lambda: (self.hide(), send_hotkey(VK_LWIN, ord("N"))))
        hdr.addWidget(win_notif)
        root.addLayout(hdr)

        # Calendar Card
        cal_card = GlassCard()
        cal_l = QVBoxLayout(cal_card)
        cal_l.setContentsMargins(12, 10, 12, 10)
        cal_l.setSpacing(6)

        cal_nav = QHBoxLayout()
        prev_b = QPushButton("‹")
        next_b = QPushButton("›")
        for b in (prev_b, next_b):
            b.setFixedSize(24, 24)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,18); color: #FFF; border: none; border-radius: 12px; font-size: 14px; }"
                "QPushButton:hover { background: rgba(255,255,255,36); }"
            )
        prev_b.clicked.connect(lambda: self._shift_month(-1))
        next_b.clicked.connect(lambda: self._shift_month(1))

        self.cal_month_lbl = QLabel()
        self.cal_month_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cal_month_lbl.setStyleSheet(LABEL_HEADER_STYLE)
        cal_nav.addWidget(prev_b)
        cal_nav.addWidget(self.cal_month_lbl, 1)
        cal_nav.addWidget(next_b)
        cal_l.addLayout(cal_nav)

        self.cal_grid = QGridLayout()
        self.cal_grid.setSpacing(3)
        cal_l.addLayout(self.cal_grid)
        root.addWidget(cal_card)

        # System Monitor Card
        sys_card = GlassCard()
        sys_l = QVBoxLayout(sys_card)
        sys_l.setContentsMargins(12, 10, 12, 10)
        sys_l.setSpacing(6)
        sh = QHBoxLayout()
        stitle = QLabel("System Monitor")
        stitle.setStyleSheet(LABEL_HEADER_STYLE)
        self.uptime_lbl = QLabel("Up 0m")
        self.uptime_lbl.setStyleSheet(LABEL_DIM_STYLE)
        sh.addWidget(stitle)
        sh.addStretch()
        sh.addWidget(self.uptime_lbl)
        sys_l.addLayout(sh)

        self.cpu_lbl, self.cpu_bar = self._stat_bar("#0A84FF")
        self.ram_lbl, self.ram_bar = self._stat_bar("#30D158")
        self.disk_lbl, self.disk_bar = self._stat_bar("#FF9F0A")
        for lbl, bar in [(self.cpu_lbl, self.cpu_bar), (self.ram_lbl, self.ram_bar), (self.disk_lbl, self.disk_bar)]:
            sys_l.addWidget(lbl)
            sys_l.addWidget(bar)
        root.addWidget(sys_card)

        # Quick Notes Card
        notes_card = GlassCard()
        nl = QVBoxLayout(notes_card)
        nl.setContentsMargins(12, 10, 12, 10)
        nl.setSpacing(5)
        n_hdr = QLabel("Quick Notes")
        n_hdr.setStyleSheet(LABEL_HEADER_STYLE)
        nl.addWidget(n_hdr)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Jot something down... (auto-saved)")
        self.notes_edit.setFixedHeight(86)
        self.notes_edit.setStyleSheet(
            """
            QPlainTextEdit {
                background: rgba(0, 0, 0, 55);
                color: #F5F5F7;
                border: 1px solid rgba(255, 255, 255, 20);
                border-radius: 8px;
                padding: 6px;
                font-family: "Segoe UI Variable", sans-serif;
                font-size: 12px;
            }
            """
        )
        self._load_notes()
        self.notes_edit.textChanged.connect(self._save_notes)
        nl.addWidget(self.notes_edit)
        root.addWidget(notes_card)

        # Quick actions footer
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        trash_btn = QPushButton("Empty Trash")
        trash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        trash_btn.setStyleSheet(SUBTLE_BTN_STYLE)
        trash_btn.clicked.connect(empty_recycle_bin)

        cfg_btn = QPushButton("Kaleka Settings")
        cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cfg_btn.setStyleSheet(SUBTLE_BTN_STYLE)
        cfg_btn.clicked.connect(lambda: (self.hide(), self.open_settings_requested.emit()))

        act_row.addWidget(trash_btn, 1)
        act_row.addWidget(cfg_btn, 1)
        root.addLayout(act_row)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(1500)
        self._refresh_timer.timeout.connect(self._refresh_stats)

    def _stat_bar(self, color: str) -> tuple[QLabel, QProgressBar]:
        lbl = QLabel()
        lbl.setStyleSheet(LABEL_DIM_STYLE)
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        bar.setRange(0, 100)
        bar.setStyleSheet(
            f"""
            QProgressBar {{
                background: rgba(255, 255, 255, 24);
                border: none;
                border-radius: 3px;
            }}
            QProgressBar::chunk {{
                background: {color};
                border-radius: 3px;
            }}
            """
        )
        return lbl, bar

    def _load_notes(self) -> None:
        p = get_notes_path()
        if p.exists():
            try:
                self.notes_edit.setPlainText(p.read_text(encoding="utf-8"))
            except OSError:
                pass

    def _save_notes(self) -> None:
        try:
            get_notes_path().write_text(self.notes_edit.toPlainText(), encoding="utf-8")
        except OSError:
            pass

    def _shift_month(self, delta: int) -> None:
        m = self._cal_month + delta
        y = self._cal_year
        if m < 1:
            m = 12
            y -= 1
        elif m > 12:
            m = 1
            y += 1
        self._cal_year, self._cal_month = y, m
        self._render_calendar()

    def _render_calendar(self) -> None:
        while self.cal_grid.count():
            item = self.cal_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        today = datetime.date.today()
        month_name = calendar.month_name[self._cal_month]
        self.cal_month_lbl.setText(f"{month_name} {self._cal_year}")

        for col, day_name in enumerate(["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]):
            dl = QLabel(day_name)
            dl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dl.setStyleSheet("color: rgba(245,245,247,125); font-size: 10.5px; font-weight: 600;")
            self.cal_grid.addWidget(dl, 0, col)

        cal = calendar.Calendar(firstweekday=6)  # Sunday first like macOS
        row = 1
        for week in cal.monthdayscalendar(self._cal_year, self._cal_month):
            for col, day in enumerate(week):
                lbl = QLabel("" if day == 0 else str(day))
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl.setFixedSize(36, 24)
                is_today = (
                    day == today.day
                    and self._cal_month == today.month
                    and self._cal_year == today.year
                )
                if is_today:
                    lbl.setStyleSheet(
                        "background: #0A84FF; color: #FFFFFF; border-radius: 12px; font-weight: 700; font-size: 11.5px;"
                    )
                else:
                    lbl.setStyleSheet("color: rgba(245,245,247,225); font-size: 11.5px;")
                self.cal_grid.addWidget(lbl, row, col)
            row += 1

    def _refresh_stats(self) -> None:
        now = datetime.datetime.now()
        self.date_title.setText(now.strftime("%A, %B %d"))
        self.time_sub.setText(now.strftime("%I:%M:%S %p  ·  KALEKA"))
        st = get_live_system_stats()
        self.uptime_lbl.setText(f'Up {st["uptime"]}')
        self.cpu_lbl.setText(f'CPU   {st["cpu_pct"]:.0f}%')
        self.cpu_bar.setValue(int(st["cpu_pct"]))
        self.ram_lbl.setText(f'Memory   {st["ram_used_gb"]:.1f} / {st["ram_total_gb"]:.1f} GB ({st["ram_pct"]:.0f}%)')
        self.ram_bar.setValue(int(st["ram_pct"]))
        self.disk_lbl.setText(f'Storage C:   {st["disk_used_gb"]:.0f} / {st["disk_total_gb"]:.0f} GB ({st["disk_pct"]:.0f}%)')
        self.disk_bar.setValue(int(st["disk_pct"]))

    def open_at(self, anchor_x: int, bar_h: int) -> None:
        now = datetime.date.today()
        self._cal_year, self._cal_month = now.year, now.month
        self._render_calendar()
        self._refresh_stats()
        self._refresh_timer.start()
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()

    def hideEvent(self, event) -> None:
        self._refresh_timer.stop()
        super().hideEvent(event)


# ---------------------------------------------------------------------------
# Bluetooth Popup, Music / Spotify Playlist Popup, and Interactive Hover Card
# ---------------------------------------------------------------------------

class BluetoothWorkerThread(QThread):
    status_ready = pyqtSignal(dict)

    def __init__(self, toggle_to: Optional[bool] = None, parent=None) -> None:
        super().__init__(parent)
        self._toggle_to = toggle_to

    def run(self) -> None:
        if self._toggle_to is not None:
            set_bluetooth_enabled(self._toggle_to)
        self.status_ready.emit(get_bluetooth_status())


class BluetoothPopup(FrostedGlassPopup):
    """Full-featured frosted dark macOS Bluetooth manager popup."""

    bt_updated = pyqtSignal(dict)

    def __init__(self, **glass_kw) -> None:
        super().__init__(**glass_kw)
        self.setFixedWidth(308)
        self._worker: Optional[BluetoothWorkerThread] = None
        self._enabled = True

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        top = QHBoxLayout()
        icon_l = QLabel()
        icon_l.setPixmap(bluetooth_pixmap(16, "#64D2FF", True, True))
        title = QLabel("Bluetooth")
        title.setStyleSheet(LABEL_HEADER_STYLE)
        self.toggle_btn = QPushButton("On")
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.setFixedSize(56, 26)
        self.toggle_btn.clicked.connect(self._on_toggle)
        top.addWidget(icon_l)
        top.addSpacing(4)
        top.addWidget(title)
        top.addStretch()
        top.addWidget(self.toggle_btn)
        root.addLayout(top)

        self.status_lbl = QLabel("Checking Bluetooth...")
        self.status_lbl.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(self.status_lbl)

        root.addWidget(_divider())

        dev_hdr = QLabel("Devices")
        dev_hdr.setStyleSheet(LABEL_DIM_STYLE)
        root.addWidget(dev_hdr)

        self.dev_scroll = QScrollArea()
        self.dev_scroll.setWidgetResizable(True)
        self.dev_scroll.setFixedHeight(175)
        self.dev_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.dev_scroll.setStyleSheet("background: transparent;")
        self.dev_container = QWidget()
        self.dev_container.setStyleSheet("background: transparent;")
        self.dev_layout = QVBoxLayout(self.dev_container)
        self.dev_layout.setContentsMargins(0, 0, 0, 0)
        self.dev_layout.setSpacing(4)
        self.dev_scroll.setWidget(self.dev_container)
        root.addWidget(self.dev_scroll)

        root.addWidget(_divider())

        quick_btn = QPushButton("Quick Connect Audio / Devices  (Win+K)")
        quick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quick_btn.setStyleSheet(FOOTER_LINK_STYLE)
        quick_btn.clicked.connect(lambda: (self.hide(), send_hotkey(VK_LWIN, ord("K"))))
        root.addWidget(quick_btn)

        settings_btn = QPushButton("Bluetooth Settings...")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setStyleSheet(FOOTER_LINK_STYLE)
        settings_btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:bluetooth")))
        root.addWidget(settings_btn)

    def _style_toggle(self, enabled: bool) -> None:
        self._enabled = enabled
        if enabled:
            self.toggle_btn.setText("On")
            self.toggle_btn.setStyleSheet(
                "QPushButton { background: #0A84FF; color: #FFF; border: none; border-radius: 13px; font-weight: 600; font-size: 12px; }"
                "QPushButton:hover { background: #3399FF; }"
            )
        else:
            self.toggle_btn.setText("Off")
            self.toggle_btn.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,26); color: #F5F5F7; border: none; border-radius: 13px; font-weight: 600; font-size: 12px; }"
                "QPushButton:hover { background: rgba(255,255,255,44); }"
            )

    def _clear_devices(self) -> None:
        while self.dev_layout.count():
            item = self.dev_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _populate(self, status: dict) -> None:
        self.bt_updated.emit(status)
        enabled = bool(status.get("enabled", False))
        self._style_toggle(enabled)
        connected = status.get("connected", [])
        devices = status.get("devices", [])

        if not status.get("available", False):
            self.status_lbl.setText("No Bluetooth adapter detected")
        elif not enabled:
            self.status_lbl.setText("Bluetooth is turned off")
        elif connected:
            names = ", ".join(d["name"] for d in connected[:2])
            self.status_lbl.setText(f"Connected: {names}")
        else:
            self.status_lbl.setText("On · No devices connected")

        self._clear_devices()
        if not enabled:
            lbl = QLabel("Turn on Bluetooth to connect devices")
            lbl.setStyleSheet(LABEL_DIM_STYLE)
            self.dev_layout.addWidget(lbl)
        elif not devices:
            lbl = QLabel("No paired Bluetooth devices found")
            lbl.setStyleSheet(LABEL_DIM_STYLE)
            self.dev_layout.addWidget(lbl)
        else:
            for d in devices[:12]:
                is_conn = d["connected"]
                dot = "●" if is_conn else "○"
                state_txt = "Connected" if is_conn else d["kind"]
                btn = QPushButton(f'{dot}  {d["name"]}   ·   {state_txt}')
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                col = "#64D2FF" if is_conn else "#F5F5F7"
                btn.setStyleSheet(
                    f"""
                    QPushButton {{
                        background: {"rgba(100, 210, 255, 28)" if is_conn else "transparent"};
                        color: {col};
                        border: none;
                        border-radius: 8px;
                        padding: 7px 9px;
                        text-align: left;
                        font-size: 12px;
                        font-weight: {"600" if is_conn else "400"};
                        font-family: "Segoe UI Variable", sans-serif;
                    }}
                    QPushButton:hover {{
                        background: rgba(10, 132, 255, 185);
                        color: #FFFFFF;
                    }}
                    """
                )
                btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:bluetooth")))
                self.dev_layout.addWidget(btn)
        self.dev_layout.addStretch()

    def _run_worker(self, toggle_to: Optional[bool] = None) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._worker = BluetoothWorkerThread(toggle_to=toggle_to, parent=self)
        self._worker.status_ready.connect(self._populate)
        self._worker.start()

    def _on_toggle(self) -> None:
        target = not self._enabled
        self.status_lbl.setText("Turning On..." if target else "Turning Off...")
        self._run_worker(toggle_to=target)

    def open_at(self, anchor_x: int, bar_h: int, cached_status: Optional[dict] = None) -> None:
        if cached_status:
            self._populate(cached_status)
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()
        self._run_worker(toggle_to=None)


def _fmt_mmss(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    mins, rem = divmod(sec, 60)
    return f"{mins:02d}:{rem:02d}"


def _rounded_artwork_pixmap(raw_bytes: bytes, size: int = 52, radius: int = 8) -> Optional[QPixmap]:
    if not raw_bytes:
        return None
    src = QPixmap()
    if not src.loadFromData(raw_bytes):
        return None
    dpr = 2.0
    px = int(size * dpr)
    scaled = src.scaled(
        px,
        px,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    cx = max(0, (scaled.width() - px) // 2)
    cy = max(0, (scaled.height() - px) // 2)
    cropped = scaled.copy(cx, cy, px, px)

    out = QPixmap(px, px)
    out.setDevicePixelRatio(dpr)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(0.0, 0.0, float(size), float(size), float(radius), float(radius))
    p.setClipPath(path)
    p.drawPixmap(0, 0, size, size, cropped)
    p.end()
    return out


class MusicPopup(FrostedGlassPopup):
    """Authentic macOS Now Playing popover matching reference Image 2, plus compact Spotify Playlists."""

    media_action_done = pyqtSignal()
    open_settings_requested = pyqtSignal()

    def __init__(self, config: ConfigManager, **glass_kw) -> None:
        super().__init__(radius=12, **glass_kw)
        self._config = config
        self._pos_sec = 0.0
        self._dur_sec = 0.0
        self._is_playing = False
        self._playlists_expanded = False
        self.setFixedWidth(332)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        # --- Top Row (Exact Image 2 layout: 52x52 Album Art + Bold Title & Artist/Album) ---
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self.art_lbl = QLabel()
        self.art_lbl.setFixedSize(52, 52)
        self.art_lbl.setPixmap(apple_music_art_placeholder(52))
        top_row.addWidget(self.art_lbl)

        meta_col = QVBoxLayout()
        meta_col.setContentsMargins(0, 2, 0, 2)
        meta_col.setSpacing(2)
        meta_col.addStretch()

        self.song_lbl = QLabel("Not Playing")
        self.song_lbl.setStyleSheet(
            'color: #FFFFFF; font-size: 14px; font-weight: 600; '
            'font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;'
        )
        self.artist_lbl = QLabel("Open Spotify or play media")
        self.artist_lbl.setStyleSheet(
            'color: rgba(255, 255, 255, 178); font-size: 12px; '
            'font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;'
        )
        meta_col.addWidget(self.song_lbl)
        meta_col.addWidget(self.artist_lbl)
        meta_col.addStretch()
        top_row.addLayout(meta_col, 1)
        root.addLayout(top_row)

        # --- Middle Row: Thin macOS Scrubber Bar + Elapsed / Total Time (Exact Image 2) ---
        tl_box = QVBoxLayout()
        tl_box.setSpacing(2)
        self.timeline = MacMediaTimeline()
        self.timeline.seekRequested.connect(self._on_seek)
        tl_box.addWidget(self.timeline)

        time_row = QHBoxLayout()
        time_row.setContentsMargins(0, 0, 0, 0)
        self.elapsed_lbl = QLabel("00:00")
        self.elapsed_lbl.setStyleSheet(
            'color: rgba(255, 255, 255, 168); font-size: 10.5px; font-family: "Segoe UI Variable Text", sans-serif;'
        )
        self.total_lbl = QLabel("00:00")
        self.total_lbl.setStyleSheet(
            'color: rgba(255, 255, 255, 168); font-size: 10.5px; font-family: "Segoe UI Variable Text", sans-serif;'
        )
        time_row.addWidget(self.elapsed_lbl)
        time_row.addStretch()
        time_row.addWidget(self.total_lbl)
        tl_box.addLayout(time_row)
        root.addLayout(tl_box)

        # --- Classic Borderless Centered macOS Transport Controls (Exact Image 2) ---
        ctrl_row = QHBoxLayout()
        ctrl_row.setContentsMargins(0, 2, 0, 4)
        ctrl_row.setSpacing(28)
        ctrl_row.addStretch()
        self.prev_btn = self._transport_btn(media_prev_pixmap(22, "#FFFFFF"), lambda: self._do_media("prev"))
        self.play_btn = self._transport_btn(media_play_pixmap(22, "#FFFFFF"), lambda: self._do_media("toggle"))
        self.next_btn = self._transport_btn(media_next_pixmap(22, "#FFFFFF"), lambda: self._do_media("next"))
        ctrl_row.addWidget(self.prev_btn)
        ctrl_row.addWidget(self.play_btn)
        ctrl_row.addWidget(self.next_btn)
        ctrl_row.addStretch()
        root.addLayout(ctrl_row)

        # --- Clean Subtle Divider + Spotify Playlists Section ---
        root.addWidget(_divider())

        sp_hdr = QHBoxLayout()
        sp_hdr.setContentsMargins(0, 0, 0, 0)
        sp_ic = QLabel()
        sp_ic.setPixmap(spotify_pixmap(14))
        sp_title = QLabel("Spotify Playlists")
        sp_title.setStyleSheet(
            'color: rgba(255, 255, 255, 210); font-size: 11.5px; font-weight: 600; '
            'font-family: "Segoe UI Variable Text", sans-serif;'
        )
        edit_btn = QPushButton("Edit")
        edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        edit_btn.setStyleSheet(
            "QPushButton { background: transparent; color: rgba(255,255,255,155); border: none; font-size: 11px; padding: 1px 6px; border-radius: 4px; }"
            "QPushButton:hover { background: rgba(255,255,255,26); color: #FFFFFF; }"
        )
        edit_btn.clicked.connect(lambda: (self.hide(), self.open_settings_requested.emit()))
        sp_hdr.addWidget(sp_ic)
        sp_hdr.addSpacing(5)
        sp_hdr.addWidget(sp_title)
        sp_hdr.addStretch()
        sp_hdr.addWidget(edit_btn)
        root.addLayout(sp_hdr)

        self.pl_container = QWidget()
        self.pl_container.setStyleSheet("background: transparent;")
        self.pl_layout = QVBoxLayout(self.pl_container)
        self.pl_layout.setContentsMargins(0, 0, 0, 0)
        self.pl_layout.setSpacing(2)
        root.addWidget(self.pl_container)

        # Live 1s timeline tick while popover is open
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick_timeline)

    def _transport_btn(self, pm: QPixmap, cb: Callable[[], None]) -> QPushButton:
        b = QPushButton()
        b.setIcon(QIcon(pm))
        b.setIconSize(pm.deviceIndependentSize().toSize())
        b.setFixedSize(34, 30)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 7px;
            }
            QPushButton:hover { background: rgba(255, 255, 255, 28); }
            QPushButton:pressed { background: rgba(255, 255, 255, 48); }
            """
        )
        b.clicked.connect(cb)
        return b

    def _on_seek(self, ratio: float) -> None:
        if self._dur_sec > 0:
            target = ratio * self._dur_sec
            self._pos_sec = target
            self.elapsed_lbl.setText(_fmt_mmss(target))
            seek_media_position(target)

    def _tick_timeline(self) -> None:
        if self._is_playing and self._dur_sec > 0 and self._pos_sec < self._dur_sec:
            self._pos_sec = min(self._dur_sec, self._pos_sec + 1.0)
            self.elapsed_lbl.setText(_fmt_mmss(self._pos_sec))
            self.timeline.setRatio(self._pos_sec / self._dur_sec)

    def _do_media(self, action: str) -> None:
        control_media(action)
        QTimer.singleShot(250, self._refresh_now_playing)
        QTimer.singleShot(300, self.media_action_done.emit)

    def _refresh_now_playing(self) -> None:
        self.sync_media(get_now_playing_info(include_thumbnail=True))

    def sync_media(self, info: dict) -> None:
        if info.get("active"):
            title = info.get("title", "Not Playing")
            artist = info.get("artist", "")
            album = info.get("album", "")
            app_name = info.get("app", "")
            self._is_playing = bool(info.get("is_playing"))
            self._pos_sec = float(info.get("position_sec", 0.0))
            self._dur_sec = float(info.get("duration_sec", 0.0))

            self.song_lbl.setText(title[:32] + ("…" if len(title) > 32 else ""))
            if artist and album and album.lower() != title.lower():
                sub = f"{artist} — {album}"
            elif artist and app_name:
                sub = f"{artist} — {app_name}"
            elif artist:
                sub = artist
            else:
                sub = app_name or "Now Playing"
            self.artist_lbl.setText(sub[:38] + ("…" if len(sub) > 38 else ""))

            pm = media_pause_pixmap(22, "#FFFFFF") if self._is_playing else media_play_pixmap(22, "#FFFFFF")
            self.play_btn.setIcon(QIcon(pm))

            art = _rounded_artwork_pixmap(info.get("thumbnail", b""), 52, 8)
            self.art_lbl.setPixmap(art if art is not None else apple_music_art_placeholder(52))

            self.elapsed_lbl.setText(_fmt_mmss(self._pos_sec))
            self.total_lbl.setText(_fmt_mmss(self._dur_sec) if self._dur_sec > 0 else "--:--")
            self.timeline.setRatio((self._pos_sec / self._dur_sec) if self._dur_sec > 0 else 0.0)
        else:
            self._is_playing = False
            self._pos_sec = 0.0
            self._dur_sec = 0.0
            self.song_lbl.setText("Not Playing")
            self.artist_lbl.setText("Choose a playlist below to play")
            self.play_btn.setIcon(QIcon(media_play_pixmap(22, "#FFFFFF")))
            self.art_lbl.setPixmap(apple_music_art_placeholder(52))
            self.elapsed_lbl.setText("00:00")
            self.total_lbl.setText("00:00")
            self.timeline.setRatio(0.0)

    def _rebuild_playlists(self) -> None:
        while self.pl_layout.count():
            item = self.pl_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        playlists = (self._config.get("spotify_playlists", []) or [])[:6]
        if not playlists:
            empty = QLabel("No playlists added — click Edit to add yours")
            empty.setStyleSheet(LABEL_DIM_STYLE)
            self.pl_layout.addWidget(empty)
        else:
            for pl in playlists:
                name = str(pl.get("name", "Spotify Playlist"))
                uri = str(pl.get("uri", "spotify:"))
                btn = QPushButton(f"  {name}")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(
                    """
                    QPushButton {
                        background: transparent;
                        color: rgba(255, 255, 255, 232);
                        border: none;
                        border-radius: 6px;
                        padding: 5px 8px;
                        text-align: left;
                        font-size: 12px;
                        font-family: "Segoe UI Variable Text", sans-serif;
                    }
                    QPushButton:hover {
                        background: rgba(255, 255, 255, 34);
                        color: #FFFFFF;
                    }
                    """
                )
                btn.clicked.connect(lambda _=False, u=uri: (self.hide(), launch_spotify_item(u)))
                self.pl_layout.addWidget(btn)

    def open_at(self, anchor_x: int, bar_h: int, media_info: dict) -> None:
        self.sync_media(media_info)
        self._rebuild_playlists()
        self._tick_timer.start()
        self.adjustSize()
        _position_below_anchor(self, anchor_x, bar_h)
        self.show()
        self.raise_()
        self.activateWindow()

    def hideEvent(self, event) -> None:
        self._tick_timer.stop()
        super().hideEvent(event)


class InteractiveHoverCard(FrostedGlassPopup):
    """Classic ultra-transparent macOS hover pill/mini-card for individual status icons."""

    media_action_done = pyqtSignal()

    def __init__(self, **glass_kw) -> None:
        super().__init__(radius=10, close_on_deactivate=False, **glass_kw)
        self._hovered = False
        self._kind = ""
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(11, 8, 11, 8)
        self._root.setSpacing(5)

        self.header_lbl = QLabel()
        self.header_lbl.setStyleSheet(
            'color: #FFFFFF; font-size: 12px; font-weight: 600; '
            'font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;'
        )
        self._root.addWidget(self.header_lbl)

        self.body_lbl = QLabel()
        self.body_lbl.setWordWrap(True)
        self.body_lbl.setStyleSheet(
            'color: rgba(255, 255, 255, 195); font-size: 11px; '
            'font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;'
        )
        self._root.addWidget(self.body_lbl)

        # Classic borderless transport strip (shown ONLY when hovering Music icon)
        self.media_bar = QWidget()
        mb_l = QHBoxLayout(self.media_bar)
        mb_l.setContentsMargins(0, 2, 0, 0)
        mb_l.setSpacing(18)
        mb_l.addStretch()
        self.btn_prev = self._mini_media_btn(media_prev_pixmap(16, "#FFFFFF"), lambda: self._media_click("prev"))
        self.btn_play = self._mini_media_btn(media_play_pixmap(16, "#FFFFFF"), lambda: self._media_click("toggle"))
        self.btn_next = self._mini_media_btn(media_next_pixmap(16, "#FFFFFF"), lambda: self._media_click("next"))
        mb_l.addWidget(self.btn_prev)
        mb_l.addWidget(self.btn_play)
        mb_l.addWidget(self.btn_next)
        mb_l.addStretch()
        self.media_bar.setVisible(False)
        self._root.addWidget(self.media_bar)

    def _mini_media_btn(self, pm: QPixmap, cb: Callable[[], None]) -> QPushButton:
        b = QPushButton()
        b.setIcon(QIcon(pm))
        b.setIconSize(pm.deviceIndependentSize().toSize())
        b.setFixedSize(26, 24)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setStyleSheet(
            """
            QPushButton { background: transparent; border: none; border-radius: 6px; }
            QPushButton:hover { background: rgba(255, 255, 255, 32); }
            """
        )
        b.clicked.connect(cb)
        return b

    def _media_click(self, action: str) -> None:
        control_media(action)
        QTimer.singleShot(250, self._refresh_music_hover)
        QTimer.singleShot(300, self.media_action_done.emit)

    def _refresh_music_hover(self) -> None:
        if self.isVisible() and self._kind == "music":
            self._fill_music(get_now_playing_info(include_thumbnail=False))

    def _fill_music(self, info: dict) -> None:
        if info.get("active"):
            title = info.get("title", "Not Playing")
            artist = info.get("artist", "")
            self.header_lbl.setText(title[:34] + ("…" if len(title) > 34 else ""))
            self.body_lbl.setText(artist[:38] if artist else (info.get("app") or "Now Playing"))
            self.body_lbl.setVisible(True)
            pm = media_pause_pixmap(16, "#FFFFFF") if info.get("is_playing") else media_play_pixmap(16, "#FFFFFF")
            self.btn_play.setIcon(QIcon(pm))
        else:
            self.header_lbl.setText("Not Playing")
            self.body_lbl.setVisible(False)
            self.btn_play.setIcon(QIcon(media_play_pixmap(16, "#FFFFFF")))

    def is_hovered(self) -> bool:
        return self._hovered

    def enterEvent(self, event) -> None:
        self._hovered = True
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        super().leaveEvent(event)

    def show_wifi_only(self, anchor_x: int, top_y: int, wifi: dict) -> None:
        """Show ONLY Wi-Fi status cleanly on Wi-Fi hover."""
        self._kind = "wifi"
        self.media_bar.setVisible(False)
        self.setFixedWidth(218)
        w_conn = bool(wifi.get("connected") or wifi.get("ethernet"))
        if w_conn:
            self.header_lbl.setText(wifi.get("ssid", "Wi-Fi"))
            self.body_lbl.setText(f'Connected · {wifi.get("signal", 100)}%')
        else:
            self.header_lbl.setText("Wi-Fi")
            self.body_lbl.setText("Not Connected")
        self.body_lbl.setVisible(True)
        self._reveal(anchor_x, top_y)

    def show_bt_only(self, anchor_x: int, top_y: int, bt: dict) -> None:
        """Show ONLY Bluetooth status cleanly on Bluetooth hover."""
        self._kind = "bluetooth"
        self.media_bar.setVisible(False)
        self.setFixedWidth(218)
        bt_en = bool(bt.get("enabled", False))
        bt_devs = bt.get("connected", [])
        self.header_lbl.setText("Bluetooth")
        if not bt_en:
            self.body_lbl.setText("Off")
        elif bt_devs:
            names = ", ".join(d["name"] for d in bt_devs[:2])
            self.body_lbl.setText(f"Connected · {names}")
        else:
            self.body_lbl.setText("On · Not Connected")
        self.body_lbl.setVisible(True)
        self._reveal(anchor_x, top_y)

    def show_music(self, anchor_x: int, top_y: int, media_info: dict) -> None:
        self._kind = "music"
        self.setFixedWidth(242)
        self._fill_music(media_info)
        self.media_bar.setVisible(True)
        self._reveal(anchor_x, top_y)

    def show_sound(self, anchor_x: int, top_y: int, vol_pct: int, muted: bool, sources: list) -> None:
        self._kind = "sound"
        self.media_bar.setVisible(False)
        self.setFixedWidth(248)
        self.header_lbl.setText("Sound · Muted" if muted else f"Sound · {vol_pct}%")
        if sources:
            lines = []
            for s in sources[:3]:
                tab = s["tab_title"]
                if len(tab) > 32:
                    tab = tab[:31] + "…"
                lines.append(f'{s["app"]} · {tab}')
            self.body_lbl.setText("\n".join(lines))
        else:
            self.body_lbl.setText("No tab playing sound")
        self.body_lbl.setVisible(True)
        self._reveal(anchor_x, top_y)

    def show_simple(self, anchor_x: int, top_y: int, title: str, body: str = "") -> None:
        self._kind = "info"
        self.media_bar.setVisible(False)
        self.setFixedWidth(210)
        self.header_lbl.setText(title)
        self.body_lbl.setText(body)
        self.body_lbl.setVisible(bool(body))
        self._reveal(anchor_x, top_y)

    def _reveal(self, anchor_x: int, top_y: int) -> None:
        self.adjustSize()
        _position_below_anchor(self, anchor_x, top_y)
        if not self.isVisible():
            self.show()
        self.raise_()

