"""Configuration management and Windows auto-start registration."""

from __future__ import annotations

import json
import os
import sys
import winreg
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal


DEFAULT_SETTINGS: dict[str, Any] = {
    "center_text": "KALEKA",
    "center_text_color": "#000000",
    "center_font_style": "macOS Normal",
    "center_font_size": 11,
    "center_letter_spacing": 0.6,
    "bar_height": 26,
    "bar_corner_radius": 0,
    "bar_margin_top": 0,
    "bar_margin_x": 0,
    "auto_hide": True,
    "show_duration_ms": 75,
    "hide_duration_ms": 25,
    "trigger_edge_px": 4,
    "hide_margin_px": 8,
    "glass_tint_hex": "#161820",
    "glass_opacity": 0.22,
    "acrylic_blur": True,
    "accent_color": "#0A84FF",
    "clock_format_24h": False,
    "clock_show_seconds": False,
    "clock_show_date": True,
    "show_battery_percentage": True,
    "show_wifi": True,
    "show_bluetooth": True,
    "show_music": True,
    "show_volume": True,
    "show_spotlight": True,
    "show_control_center": True,
    "show_tray_icon": True,
    "auto_start_windows": True,
    "spotlight_hotkey": True,
    "spotify_playlists": [
        {"name": "Liked Songs", "uri": "spotify:collection:tracks"},
        {"name": "Discover Weekly", "uri": "spotify:search:Discover%20Weekly"},
        {"name": "Chill Vibes", "uri": "spotify:search:Chill%20Vibes%20playlist"},
        {"name": "Open Spotify Home", "uri": "spotify:"},
    ],
}

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "KalekaMenuBar"


def get_app_root() -> Path:
    """Return the root folder containing settings.json and the app/ package."""
    return Path(__file__).resolve().parent.parent


def get_settings_path() -> Path:
    return get_app_root() / "settings.json"


def get_notes_path() -> Path:
    return get_app_root() / "notes.txt"


def get_launch_command() -> str:
    """Build a silent pythonw.exe launch command pointing at the current installation."""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    entry = get_app_root() / "app" / "main.py"
    return f'"{launcher}" "{entry}"'


def set_windows_autostart(enabled: bool) -> bool:
    """Enable or disable KalekaMenuBar in HKCU Windows Startup registry."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_REG_PATH,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE,
        )
        with key:
            if enabled:
                winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, get_launch_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_REG_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def is_windows_autostart_enabled() -> bool:
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_REG_PATH,
            0,
            winreg.KEY_QUERY_VALUE,
        )
        with key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
            return bool(val)
    except OSError:
        return False


class ConfigManager(QObject):
    """Loads, validates, persists, and broadcasts live updates to settings.json."""

    changed = pyqtSignal(dict)

    def __init__(self) -> None:
        super().__init__()
        self._path = get_settings_path()
        self._data: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    merged.update(raw)
            except (OSError, json.JSONDecodeError):
                pass
        self._data = merged
        return dict(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, DEFAULT_SETTINGS.get(key, default))

    def all(self) -> dict[str, Any]:
        return dict(self._data)

    def update(self, patch: dict[str, Any], save: bool = True) -> None:
        self._data.update(patch)
        if "auto_start_windows" in patch:
            set_windows_autostart(bool(self._data["auto_start_windows"]))
        if save:
            self.save()
        self.changed.emit(self.all())

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            pass

    def reset_defaults(self) -> None:
        self._data = dict(DEFAULT_SETTINGS)
        set_windows_autostart(bool(self._data["auto_start_windows"]))
        self.save()
        self.changed.emit(self.all())
