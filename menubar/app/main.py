"""Entry point for KALEKA macOS Frosted Dark Menu Bar on Windows."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

# Ensure parent directory is importable even when launched via pythonw app/main.py
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from app.config import ConfigManager, set_windows_autostart
from app.icons import app_tray_icon
from app.menubar_window import KalekaMenuBar
from app.win32_utils import open_target


MUTEX_NAME = "Local\\KalekaMacOSMenuBar_SingleInstance_Mutex"
ERROR_ALREADY_EXISTS = 183


def acquire_single_instance_mutex():
    import ctypes.wintypes as wt

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    kernel32.CreateMutexW.restype = wt.HANDLE
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def main() -> int:
    mutex = acquire_single_instance_mutex()
    if mutex is None:
        return 0

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("KALEKA Menu Bar")
    app.setQuitOnLastWindowClosed(False)

    config = ConfigManager()
    # Keep Windows auto-start synced with settings.json
    set_windows_autostart(bool(config.get("auto_start_windows", True)))

    bar = KalekaMenuBar(config)

    # System tray icon failsafe
    tray = QSystemTrayIcon(app_tray_icon(), app)
    tray.setToolTip("KALEKA macOS Menu Bar")

    tray_menu = QMenu()
    tray_menu.addAction("Show Menu Bar").triggered.connect(bar.reveal_from_tray)
    tray_menu.addAction("Spotlight Search (Alt+Space)").triggered.connect(bar.open_spotlight)

    pin_action = QAction("Pin Bar (Disable Auto-Hide)", tray_menu)
    pin_action.setCheckable(True)
    pin_action.setChecked(not bool(config.get("auto_hide", True)))
    pin_action.triggered.connect(lambda checked: config.update({"auto_hide": not checked}))
    tray_menu.addAction(pin_action)

    def _sync_pin(cfg: dict) -> None:
        pin_action.setChecked(not bool(cfg.get("auto_hide", True)))

    config.changed.connect(_sync_pin)

    tray_menu.addSeparator()
    tray_menu.addAction("Kaleka Bar Settings...").triggered.connect(bar.open_settings)
    tray_menu.addAction("Open settings.json").triggered.connect(
        lambda: open_target(str(config.path))
    )
    tray_menu.addAction("Open Install Folder").triggered.connect(
        lambda: open_target(str(config.path.parent))
    )
    tray_menu.addSeparator()

    def _quit_app() -> None:
        bar.close()
        tray.hide()
        app.quit()

    tray_menu.addAction("Quit KALEKA Menu Bar").triggered.connect(_quit_app)
    tray.setContextMenu(tray_menu)
    tray.activated.connect(
        lambda reason: bar.open_settings()
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick
        else None
    )

    bar.quit_requested.connect(_quit_app)
    bar.tray_visibility_changed.connect(tray.setVisible)
    tray.setVisible(bool(config.get("show_tray_icon", True)))

    code = app.exec()
    ctypes.windll.kernel32.CloseHandle(mutex)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
