"""Configuration and Windows auto-start for KalekaDock (no pre-added macOS apps)."""

from __future__ import annotations

import json
import os
import sys
import winreg
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal


DEFAULT_SETTINGS: dict[str, Any] = {
    "icon_size": 40,
    "magnification": True,
    "magnification_scale": 1.38,
    "hover_lift_px": 14,
    "corner_radius": 16,
    "bottom_margin": 0,
    "dock_opacity": 0.78,
    "auto_hide": True,
    "hide_windows_taskbar": True,
    "show_duration_ms": 95,
    "hide_duration_ms": 65,
    "trigger_edge_px": 3,
    "show_running_unpinned": True,
    "show_tray_icon": True,
    "auto_start_windows": True,
    "pinned_apps": [],
}

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "KalekaDock"


def get_app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def get_settings_path() -> Path:
    return get_app_root() / "settings.json"


def get_launch_command() -> str:
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else exe
    entry = get_app_root() / "app" / "main.py"
    return f'"{launcher}" "{entry}"'


def set_windows_autostart(enabled: bool) -> bool:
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


class DockConfigManager(QObject):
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
