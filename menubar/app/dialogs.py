"""macOS frosted dark glass dialogs: About This PC, Force Quit, Settings Editor, Power Confirmation."""

from __future__ import annotations

import os
from typing import Callable, Optional

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.config import ConfigManager
from app.icons import apple_pixmap, spotify_pixmap
from app.system_info import get_pc_specs
from app.widgets import FrostedGlassPopup, GlassCard, TECH_FONT_STYLES
from app.win32_utils import force_kill_pid, list_open_windows, open_target


PRIMARY_BTN_STYLE = """
QPushButton {
    background: #0A84FF;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 7px 16px;
    font-family: "Segoe UI Variable", sans-serif;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton:hover { background: #3399FF; }
QPushButton:pressed { background: #006CE0; }
"""

DANGER_BTN_STYLE = """
QPushButton {
    background: #FF453A;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 7px 16px;
    font-family: "Segoe UI Variable", sans-serif;
    font-size: 12.5px;
    font-weight: 600;
}
QPushButton:hover { background: #FF6259; }
"""

SECONDARY_BTN_STYLE = """
QPushButton {
    background: rgba(255, 255, 255, 20);
    color: #F5F5F7;
    border: 1px solid rgba(255, 255, 255, 28);
    border-radius: 8px;
    padding: 7px 14px;
    font-family: "Segoe UI Variable", sans-serif;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton:hover { background: rgba(255, 255, 255, 36); }
"""

INPUT_STYLE = """
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: rgba(0, 0, 0, 75);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 36);
    border-radius: 7px;
    padding: 5px 8px;
    font-family: "Segoe UI Variable", sans-serif;
    font-size: 12.5px;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #0A84FF;
}
QComboBox QAbstractItemView {
    background: #14161F;
    color: #FFFFFF;
    selection-background-color: #0A84FF;
    border: 1px solid rgba(255, 255, 255, 45);
}
QCheckBox {
    color: #F5F5F7;
    spacing: 8px;
    font-family: "Segoe UI Variable", sans-serif;
    font-size: 12.5px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 70);
    background: rgba(0, 0, 0, 65);
}
QCheckBox::indicator:checked {
    background: #0A84FF;
    border: 1px solid #0A84FF;
}
"""


class DraggableGlassDialog(FrostedGlassPopup):
    """Draggable macOS-style frosted dark modal with traffic-light close button."""

    def __init__(self, title: str, **glass_kw) -> None:
        super().__init__(radius=16, close_on_deactivate=False, **glass_kw)
        self._drag_pos: Optional[QPoint] = None

        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(16, 12, 16, 16)
        self.outer.setSpacing(12)

        # macOS title bar with red/yellow/green dots
        bar = QHBoxLayout()
        bar.setSpacing(7)
        close_dot = QPushButton()
        close_dot.setFixedSize(12, 12)
        close_dot.setCursor(Qt.CursorShape.PointingHandCursor)
        close_dot.setToolTip("Close")
        close_dot.setStyleSheet(
            "QPushButton { background: #FF5F57; border: none; border-radius: 6px; }"
            "QPushButton:hover { background: #FF7B73; }"
        )
        close_dot.clicked.connect(self.hide)
        bar.addWidget(close_dot)

        for col in ("#FEBC2E", "#28C840"):
            dot = QLabel()
            dot.setFixedSize(12, 12)
            dot.setStyleSheet(f"background: {col}; border-radius: 6px;")
            bar.addWidget(dot)

        title_lbl = QLabel(title)
        title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_lbl.setStyleSheet(
            'color: rgba(245, 245, 247, 220); font-size: 13px; font-weight: 600; '
            'font-family: "Segoe UI Variable", sans-serif;'
        )
        bar.addWidget(title_lbl, 1)
        bar.addSpacing(44)  # visual symmetry with traffic lights
        self.outer.addLayout(bar)

    def center_and_show(self) -> None:
        self.adjustSize()
        screen = QGuiApplication.primaryScreen()
        if screen:
            geo = screen.geometry()
            self.move(
                geo.x() + (geo.width() - self.width()) // 2,
                geo.y() + (geo.height() - self.height()) // 2,
            )
        self.show()
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 42:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
        super().mouseReleaseEvent(event)


class AboutThisPCDialog(DraggableGlassDialog):
    def __init__(self, **glass_kw) -> None:
        super().__init__("About This PC", **glass_kw)
        self.setFixedWidth(360)

        logo_lbl = QLabel()
        logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_lbl.setPixmap(apple_pixmap(54, "#F5F5F7"))
        self.outer.addWidget(logo_lbl)

        specs = get_pc_specs()
        screen = QGuiApplication.primaryScreen()
        disp = f"{screen.size().width()} × {screen.size().height()}" if screen else "Primary Display"

        name_lbl = QLabel(specs["hostname"])
        name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_lbl.setStyleSheet(
            'color: #FFFFFF; font-size: 20px; font-weight: 700; font-family: "Segoe UI Variable", sans-serif;'
        )
        sub_lbl = QLabel(f'{specs["os"]}  ({specs["build"]})')
        sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub_lbl.setStyleSheet(
            'color: rgba(245, 245, 247, 160); font-size: 12px; font-family: "Segoe UI Variable", sans-serif;'
        )
        self.outer.addWidget(name_lbl)
        self.outer.addWidget(sub_lbl)

        card = GlassCard()
        form = QFormLayout(card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(7)
        rows = [
            ("Processor", specs["cpu"]),
            ("Cores", specs["cores"]),
            ("Graphics", specs["gpu"]),
            ("Memory", specs["ram"]),
            ("Display", disp),
            ("User", specs["username"]),
            ("Menu Bar", "KALEKA macOS Edition"),
        ]
        for k, v in rows:
            kl = QLabel(k)
            kl.setStyleSheet('color: rgba(245,245,247,150); font-size: 12px; font-weight: 600;')
            vl = QLabel(v)
            vl.setWordWrap(True)
            vl.setStyleSheet('color: #F5F5F7; font-size: 12px;')
            form.addRow(kl, vl)
        self.outer.addWidget(card)

        btn_row = QHBoxLayout()
        more_btn = QPushButton("More Info...")
        more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        more_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        more_btn.clicked.connect(lambda: (self.hide(), open_target("ms-settings:about")))

        ok_btn = QPushButton("Done")
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setStyleSheet(PRIMARY_BTN_STYLE)
        ok_btn.clicked.connect(self.hide)
        btn_row.addWidget(more_btn)
        btn_row.addStretch()
        btn_row.addWidget(ok_btn)
        self.outer.addLayout(btn_row)


class ForceQuitDialog(DraggableGlassDialog):
    def __init__(self, **glass_kw) -> None:
        super().__init__("Force Quit Applications", **glass_kw)
        self.setFixedWidth(400)
        self._apps: list[dict] = []

        hint = QLabel("If an app doesn't respond, select its name and click Force Quit.")
        hint.setWordWrap(True)
        hint.setStyleSheet('color: rgba(245,245,247,175); font-size: 12px;')
        self.outer.addWidget(hint)

        self.list_w = QListWidget()
        self.list_w.setFixedHeight(230)
        self.list_w.setStyleSheet(
            """
            QListWidget {
                background: rgba(0, 0, 0, 65);
                color: #F5F5F7;
                border: 1px solid rgba(255, 255, 255, 24);
                border-radius: 10px;
                padding: 4px;
                font-size: 12.5px;
            }
            QListWidget::item { padding: 7px 10px; border-radius: 6px; }
            QListWidget::item:selected { background: #0A84FF; color: #FFFFFF; }
            """
        )
        self.outer.addWidget(self.list_w)

        row = QHBoxLayout()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        refresh_btn.clicked.connect(self.refresh_list)

        quit_btn = QPushButton("Force Quit")
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setStyleSheet(DANGER_BTN_STYLE)
        quit_btn.clicked.connect(self._kill_selected)

        row.addWidget(refresh_btn)
        row.addStretch()
        row.addWidget(quit_btn)
        self.outer.addLayout(row)

    def refresh_list(self) -> None:
        self._apps = list_open_windows(os.getpid())
        self.list_w.clear()
        seen_pids: set[int] = set()
        filtered: list[dict] = []
        for w in self._apps:
            if w["pid"] in seen_pids:
                continue
            seen_pids.add(w["pid"])
            filtered.append(w)
            self.list_w.addItem(QListWidgetItem(f'{w["app_name"]}  —  {w["title"][:44]}'))
        self._apps = filtered
        if self._apps:
            self.list_w.setCurrentRow(0)

    def open_dialog(self) -> None:
        self.refresh_list()
        self.center_and_show()

    def _kill_selected(self) -> None:
        idx = self.list_w.currentRow()
        if 0 <= idx < len(self._apps):
            force_kill_pid(self._apps[idx]["pid"])
            self.refresh_list()


class PowerConfirmDialog(DraggableGlassDialog):
    def __init__(
        self,
        title: str,
        message: str,
        confirm_label: str,
        on_confirm: Callable[[], None],
        **glass_kw,
    ) -> None:
        super().__init__(title, **glass_kw)
        self.setFixedWidth(340)
        self._on_confirm = on_confirm

        msg = QLabel(message)
        msg.setWordWrap(True)
        msg.setStyleSheet('color: #F5F5F7; font-size: 13px; padding: 6px 2px;')
        self.outer.addWidget(msg)

        row = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        cancel_btn.clicked.connect(self.hide)

        ok_btn = QPushButton(confirm_label)
        ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_btn.setStyleSheet(DANGER_BTN_STYLE)
        ok_btn.clicked.connect(lambda: (self.hide(), self._on_confirm()))
        row.addStretch()
        row.addWidget(cancel_btn)
        row.addWidget(ok_btn)
        self.outer.addLayout(row)


class SettingsDialog(DraggableGlassDialog):
    """Live frosted glass editor for KALEKA Menu Bar settings.json, center brand, & Spotify playlists."""

    def __init__(self, config: ConfigManager, **glass_kw) -> None:
        super().__init__("Menu Bar Settings", **glass_kw)
        self._config = config
        self._playlists: list[dict[str, str]] = []
        self.setFixedWidth(480)
        self.setStyleSheet(INPUT_STYLE)

        # Scrollable interior so everything fits cleanly on every screen height
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFixedHeight(500)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        inner_l = QVBoxLayout(inner)
        inner_l.setContentsMargins(0, 0, 6, 0)
        inner_l.setSpacing(10)
        scroll.setWidget(inner)
        self.outer.addWidget(scroll)

        def _lbl(t: str) -> QLabel:
            l = QLabel(t)
            l.setStyleSheet('color: rgba(245,245,247,215); font-size: 12px; font-weight: 500;')
            return l

        # --- Brand & Glass Appearance Card ---
        card = GlassCard()
        form = QFormLayout(card)
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(8)

        self.center_edit = QLineEdit()
        self.center_edit.setPlaceholderText("Write anything (e.g. KALEKA, your name...)")
        form.addRow(_lbl("Center Brand Text"), self.center_edit)

        self.center_color_edit = QLineEdit()
        self.center_color_edit.setPlaceholderText("#000000 (black), #FFFFFF (white), etc.")
        form.addRow(_lbl("Center Text Color"), self.center_color_edit)

        self.font_combo = QComboBox()
        for style_name in TECH_FONT_STYLES.keys():
            self.font_combo.addItem(style_name)
        form.addRow(_lbl("Brand Font Style"), self.font_combo)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(8, 18)
        self.font_size_spin.setSuffix(" pt")
        form.addRow(_lbl("Brand Font Size"), self.font_size_spin)

        self.curve_spin = QSpinBox()
        self.curve_spin.setRange(0, 18)
        self.curve_spin.setSuffix(" px")
        form.addRow(_lbl("Corner Radius (0 = flush)"), self.curve_spin)

        self.opacity_spin = QDoubleSpinBox()
        self.opacity_spin.setRange(0.15, 0.95)
        self.opacity_spin.setSingleStep(0.05)
        self.opacity_spin.setDecimals(2)
        form.addRow(_lbl("Glass Transparency"), self.opacity_spin)

        self.show_ms = QSpinBox()
        self.show_ms.setRange(10, 1000)
        self.show_ms.setSuffix(" ms")
        form.addRow(_lbl("Show Animation"), self.show_ms)

        self.hide_ms = QSpinBox()
        self.hide_ms.setRange(10, 1000)
        self.hide_ms.setSuffix(" ms")
        form.addRow(_lbl("Hide Animation"), self.hide_ms)

        self.edge_px = QSpinBox()
        self.edge_px.setRange(1, 30)
        self.edge_px.setSuffix(" px")
        form.addRow(_lbl("Top Edge Trigger Zone"), self.edge_px)

        self.bar_h = QSpinBox()
        self.bar_h.setRange(22, 40)
        self.bar_h.setSuffix(" px")
        form.addRow(_lbl("Menu Bar Height"), self.bar_h)

        inner_l.addWidget(card)

        # --- Spotify Playlists Card ---
        sp_card = GlassCard()
        sp_l = QVBoxLayout(sp_card)
        sp_l.setContentsMargins(14, 12, 14, 12)
        sp_l.setSpacing(7)

        sp_hdr = QHBoxLayout()
        sp_ic = QLabel()
        sp_ic.setPixmap(spotify_pixmap(16))
        sp_t = QLabel("Spotify Playlists (shown when clicking Music icon)")
        sp_t.setStyleSheet('color: #FFFFFF; font-size: 12.5px; font-weight: 600;')
        sp_hdr.addWidget(sp_ic)
        sp_hdr.addSpacing(4)
        sp_hdr.addWidget(sp_t)
        sp_hdr.addStretch()
        sp_l.addLayout(sp_hdr)

        self.pl_list = QListWidget()
        self.pl_list.setFixedHeight(105)
        self.pl_list.setStyleSheet(
            """
            QListWidget {
                background: rgba(0, 0, 0, 75);
                color: #F5F5F7;
                border: 1px solid rgba(255, 255, 255, 26);
                border-radius: 8px;
                padding: 3px;
                font-size: 11.5px;
            }
            QListWidget::item { padding: 4px 8px; border-radius: 5px; }
            QListWidget::item:selected { background: #1DB954; color: #FFFFFF; }
            """
        )
        sp_l.addWidget(self.pl_list)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self.pl_name_edit = QLineEdit()
        self.pl_name_edit.setPlaceholderText("Playlist Name")
        self.pl_uri_edit = QLineEdit()
        self.pl_uri_edit.setPlaceholderText("Spotify link, URI, or search term")
        add_btn = QPushButton("+ Add")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setStyleSheet(PRIMARY_BTN_STYLE)
        add_btn.clicked.connect(self._add_playlist)
        add_row.addWidget(self.pl_name_edit, 2)
        add_row.addWidget(self.pl_uri_edit, 3)
        add_row.addWidget(add_btn)
        sp_l.addLayout(add_row)

        rem_row = QHBoxLayout()
        rem_hint = QLabel("Tip: Paste any open.spotify.com/playlist/... URL or type a playlist name")
        rem_hint.setStyleSheet('color: rgba(245,245,247,130); font-size: 10.5px;')
        rem_btn = QPushButton("Remove Selected")
        rem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        rem_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        rem_btn.clicked.connect(self._remove_playlist)
        rem_row.addWidget(rem_hint, 1)
        rem_row.addWidget(rem_btn)
        sp_l.addLayout(rem_row)
        inner_l.addWidget(sp_card)

        # --- Toggles Card ---
        toggles_card = GlassCard()
        tl = QVBoxLayout(toggles_card)
        tl.setContentsMargins(14, 10, 14, 10)
        tl.setSpacing(7)

        self.chk_autohide = QCheckBox("Auto-Hide Menu Bar (show near top edge)")
        self.chk_acrylic = QCheckBox("Windows 11 Frosted Acrylic Glass Blur")
        self.chk_music = QCheckBox("Show Music & Spotify Icon")
        self.chk_bt = QCheckBox("Show Bluetooth Icon")
        self.chk_24h = QCheckBox("24-Hour Clock Format")
        self.chk_secs = QCheckBox("Show Seconds in Clock")
        self.chk_date = QCheckBox("Show Date in Menu Bar")
        self.chk_batt_pct = QCheckBox("Show Battery Percentage")
        self.chk_tray = QCheckBox("Show System Tray Icon")
        self.chk_autostart = QCheckBox("Start Automatically with Windows")

        for cb in (
            self.chk_autohide,
            self.chk_acrylic,
            self.chk_music,
            self.chk_bt,
            self.chk_24h,
            self.chk_secs,
            self.chk_date,
            self.chk_batt_pct,
            self.chk_tray,
            self.chk_autostart,
        ):
            tl.addWidget(cb)
        inner_l.addWidget(toggles_card)

        path_lbl = QLabel(f"Settings file: {self._config.path}")
        path_lbl.setWordWrap(True)
        path_lbl.setStyleSheet('color: rgba(245,245,247,125); font-size: 10.5px;')
        self.outer.addWidget(path_lbl)

        btn_row = QHBoxLayout()
        open_json_btn = QPushButton("Open JSON")
        open_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_json_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        open_json_btn.clicked.connect(lambda: open_target(str(self._config.path)))

        reset_btn = QPushButton("Defaults")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setStyleSheet(SECONDARY_BTN_STYLE)
        reset_btn.clicked.connect(self._reset)

        save_btn = QPushButton("Save & Apply")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(PRIMARY_BTN_STYLE)
        save_btn.clicked.connect(self._save)

        btn_row.addWidget(open_json_btn)
        btn_row.addWidget(reset_btn)
        btn_row.addStretch()
        btn_row.addWidget(save_btn)
        self.outer.addLayout(btn_row)

    def _render_playlists_list(self) -> None:
        self.pl_list.clear()
        for pl in self._playlists:
            self.pl_list.addItem(f'{pl.get("name", "Playlist")}   —   {pl.get("uri", "")}')

    def _add_playlist(self) -> None:
        name = self.pl_name_edit.text().strip()
        uri = self.pl_uri_edit.text().strip()
        if not name and not uri:
            return
        if not name:
            name = uri[:28]
        if not uri:
            uri = name
        self._playlists.append({"name": name, "uri": uri})
        self.pl_name_edit.clear()
        self.pl_uri_edit.clear()
        self._render_playlists_list()

    def _remove_playlist(self) -> None:
        idx = self.pl_list.currentRow()
        if 0 <= idx < len(self._playlists):
            self._playlists.pop(idx)
            self._render_playlists_list()

    def _populate(self) -> None:
        cfg = self._config.all()
        self.center_edit.setText(str(cfg.get("center_text", "KALEKA")))
        self.center_color_edit.setText(str(cfg.get("center_text_color", "#000000")))
        style = str(cfg.get("center_font_style", "macOS Normal"))
        idx = self.font_combo.findText(style)
        if idx >= 0:
            self.font_combo.setCurrentIndex(idx)
        self.font_size_spin.setValue(int(cfg.get("center_font_size", 11)))
        self.curve_spin.setValue(int(cfg.get("bar_corner_radius", 0)))
        self.show_ms.setValue(int(cfg.get("show_duration_ms", 75)))
        self.hide_ms.setValue(int(cfg.get("hide_duration_ms", 25)))
        self.edge_px.setValue(int(cfg.get("trigger_edge_px", 4)))
        self.bar_h.setValue(int(cfg.get("bar_height", 26)))
        self.opacity_spin.setValue(float(cfg.get("glass_opacity", 0.36)))
        self.chk_autohide.setChecked(bool(cfg.get("auto_hide", True)))
        self.chk_acrylic.setChecked(bool(cfg.get("acrylic_blur", True)))
        self.chk_music.setChecked(bool(cfg.get("show_music", True)))
        self.chk_bt.setChecked(bool(cfg.get("show_bluetooth", True)))
        self.chk_24h.setChecked(bool(cfg.get("clock_format_24h", False)))
        self.chk_secs.setChecked(bool(cfg.get("clock_show_seconds", False)))
        self.chk_date.setChecked(bool(cfg.get("clock_show_date", True)))
        self.chk_batt_pct.setChecked(bool(cfg.get("show_battery_percentage", True)))
        self.chk_tray.setChecked(bool(cfg.get("show_tray_icon", True)))
        self.chk_autostart.setChecked(bool(cfg.get("auto_start_windows", True)))
        self._playlists = [dict(p) for p in (cfg.get("spotify_playlists") or [])]
        self._render_playlists_list()

    def open_dialog(self) -> None:
        self._populate()
        self.center_and_show()

    def _reset(self) -> None:
        self._config.reset_defaults()
        self._populate()

    def _save(self) -> None:
        self._config.update(
            {
                "center_text": self.center_edit.text().strip() or "KALEKA",
                "center_text_color": self.center_color_edit.text().strip() or "#000000",
                "center_font_style": self.font_combo.currentText(),
                "center_font_size": self.font_size_spin.value(),
                "bar_corner_radius": self.curve_spin.value(),
                "show_duration_ms": self.show_ms.value(),
                "hide_duration_ms": self.hide_ms.value(),
                "trigger_edge_px": self.edge_px.value(),
                "bar_height": self.bar_h.value(),
                "glass_opacity": round(self.opacity_spin.value(), 2),
                "auto_hide": self.chk_autohide.isChecked(),
                "acrylic_blur": self.chk_acrylic.isChecked(),
                "show_music": self.chk_music.isChecked(),
                "show_bluetooth": self.chk_bt.isChecked(),
                "clock_format_24h": self.chk_24h.isChecked(),
                "clock_show_seconds": self.chk_secs.isChecked(),
                "clock_show_date": self.chk_date.isChecked(),
                "show_battery_percentage": self.chk_batt_pct.isChecked(),
                "show_tray_icon": self.chk_tray.isChecked(),
                "auto_start_windows": self.chk_autostart.isChecked(),
                "spotify_playlists": list(self._playlists),
            }
        )
        self.hide()
