"""Entry point for standalone KALEKA macOS Dock on Windows."""

from __future__ import annotations

import atexit
import ctypes
import ctypes.wintypes as wt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app.config import DockConfigManager, set_windows_autostart
from app.dock_settings import DockSettingsDialog
from app.dock_window import KalekaDockWindow
from app.mac_icons import dock_tray_icon
from app.win32_dock import launch_app, set_windows_taskbar_visible


MUTEX_NAME = "Local\\KalekaMacOSDock_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183


def acquire_mutex():
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    k32.CreateMutexW.restype = wt.HANDLE
    k32.CloseHandle.argtypes = [wt.HANDLE]
    k32.CloseHandle.restype = wt.BOOL
    h = k32.CreateMutexW(None, False, MUTEX_NAME)
    if k32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return h


def main() -> int:
    mutex = acquire_mutex()
    if mutex is None:
        return 0

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("KALEKA Dock")
    app.setQuitOnLastWindowClosed(False)

    config = DockConfigManager()
    set_windows_autostart(bool(config.get("auto_start_windows", True)))
    atexit.register(lambda: set_windows_taskbar_visible(True))

    dock = KalekaDockWindow(config)
    settings_dlg = DockSettingsDialog(config)
    settings_dlg.visibility_changed.connect(dock.set_settings_open)
    dock.open_settings_requested.connect(settings_dlg.open_dialog)

    # Subtle failsafe system tray icon
    tray = QSystemTrayIcon(dock_tray_icon(), app)
    tray.setToolTip("KALEKA Dock")
    tray_menu = QMenu()
    tray_menu.addAction("Show Dock").triggered.connect(dock.reveal_from_tray)

    auto_act = QAction("Auto-Hide Dock", tray_menu)
    auto_act.setCheckable(True)
    auto_act.setChecked(bool(config.get("auto_hide", True)))
    auto_act.triggered.connect(lambda ch: config.update({"auto_hide": ch}))

    tb_act = QAction("Hide Windows Taskbar", tray_menu)
    tb_act.setCheckable(True)
    tb_act.setChecked(bool(config.get("hide_windows_taskbar", True)))
    tb_act.triggered.connect(lambda ch: config.update({"hide_windows_taskbar": ch}))

    def _sync_tray_checks(cfg: dict) -> None:
        auto_act.setChecked(bool(cfg.get("auto_hide", True)))
        tb_act.setChecked(bool(cfg.get("hide_windows_taskbar", True)))

    config.changed.connect(_sync_tray_checks)
    tray_menu.addAction(auto_act)
    tray_menu.addAction(tb_act)

    tray_menu.addSeparator()
    tray_menu.addAction("Dock Settings...").triggered.connect(settings_dlg.open_dialog)
    tray_menu.addAction("Open settings.json").triggered.connect(lambda: launch_app(str(config.path)))
    tray_menu.addSeparator()

    def _quit() -> None:
        settings_dlg.hide()
        dock.restore_windows_taskbar()
        dock.close()
        tray.hide()
        app.quit()

    tray_menu.addAction("Quit Dock (Restores Taskbar)").triggered.connect(_quit)
    tray.setContextMenu(tray_menu)
    tray.activated.connect(
        lambda r: settings_dlg.open_dialog() if r == QSystemTrayIcon.ActivationReason.DoubleClick else None
    )

    dock.quit_requested.connect(_quit)
    dock.tray_visibility_changed.connect(tray.setVisible)
    tray.setVisible(bool(config.get("show_tray_icon", True)))

    code = app.exec()
    ctypes.windll.kernel32.CloseHandle(mutex)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
