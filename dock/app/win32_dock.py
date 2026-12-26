"""64-bit-safe Win32 helpers for KalekaDock: window tracking, icon extraction, Recycle Bin, shortcuts."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import subprocess
from pathlib import Path
from typing import Optional

import psutil
from PyQt6.QtCore import QFileInfo, QSize, Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QFileIconProvider


user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
shell32 = ctypes.windll.shell32
gdi32 = ctypes.windll.gdi32

CREATE_NO_WINDOW = 0x08000000

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000

SW_HIDE = 0
SW_SHOW = 5
SW_RESTORE = 9
SW_MINIMIZE = 6
WM_CLOSE = 0x0010
DWMWA_CLOAKED = 14

# Explicit 64-bit-safe Win32 prototypes
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
shell32.SHEmptyRecycleBinW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.DWORD]
shell32.SHEmptyRecycleBinW.restype = ctypes.c_long

GW_OWNER = 4

IGNORED_EXES = {
    "textinputhost.exe",
    "searchhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "lockapp.exe",
    "applicationframehost.exe",
    "nvidia overlay.exe",
    "systemsettings.exe",
    "pythonw.exe",
}

FRIENDLY_NAMES: dict[str, str] = {
    "explorer.exe": "File Explorer",
    "chrome.exe": "Chrome",
    "msedge.exe": "Edge",
    "firefox.exe": "Firefox",
    "brave.exe": "Brave",
    "code.exe": "VS Code",
    "cursor.exe": "Cursor",
    "wt.exe": "Terminal",
    "windowsterminal.exe": "Terminal",
    "spotify.exe": "Spotify",
    "discord.exe": "Discord",
    "notepad.exe": "Notepad",
    "calc.exe": "Calculator",
    "calculatorapp.exe": "Calculator",
    "vlc.exe": "VLC",
    "whatsapp.exe": "WhatsApp",
    "telegram.exe": "Telegram",
    "steam.exe": "Steam",
    "winword.exe": "Word",
    "excel.exe": "Excel",
    "powerpnt.exe": "PowerPoint",
}


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("i64Size", ctypes.c_int64),
        ("i64NumItems", ctypes.c_int64),
    ]


shell32.SHQueryRecycleBinW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_SHQUERYRBINFO)]
shell32.SHQueryRecycleBinW.restype = ctypes.c_long


def make_window_no_activate(hwnd: int) -> None:
    if not hwnd:
        return
    try:
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style = (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


def set_windows_taskbar_visible(visible: bool) -> None:
    """Hide or restore the native Windows taskbar across primary and secondary displays."""
    cmd = SW_SHOW if visible else SW_HIDE
    try:
        main_tb = user32.FindWindowW("Shell_TrayWnd", None)
        if main_tb:
            user32.ShowWindow(main_tb, cmd)
        # Also handle secondary monitor taskbars
        sec = user32.FindWindowExW(None, None, "Shell_SecondaryTrayWnd", None)
        while sec:
            user32.ShowWindow(sec, cmd)
            sec = user32.FindWindowExW(None, sec, "Shell_SecondaryTrayWnd", None)
    except Exception:
        pass


def _window_title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value.strip()


def _is_cloaked(hwnd: int) -> bool:
    cloaked = ctypes.c_int(0)
    res = dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return res == 0 and cloaked.value != 0


def friendly_name_for_path(path: str, fallback: str = "") -> str:
    low = Path(path).name.lower()
    if low in FRIENDLY_NAMES:
        return FRIENDLY_NAMES[low]
    stem = Path(path).stem
    if stem:
        return stem[0].upper() + stem[1:]
    return fallback or "App"


def list_running_apps(own_pid: int) -> dict[str, dict]:
    """Return running top-level user apps keyed by lowercase exe name."""
    apps: dict[str, dict] = {}
    fg_hwnd = int(user32.GetForegroundWindow() or 0)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex & WS_EX_TOOLWINDOW:
            return True
        if _is_cloaked(hwnd):
            return True
        title = _window_title(hwnd)
        if not title:
            return True

        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == 0 or pid.value == own_pid:
            return True

        try:
            proc = psutil.Process(pid.value)
            exe_name = proc.name()
            exe_path = proc.exe()
        except Exception:
            return True

        low = exe_name.lower()
        if low in IGNORED_EXES:
            return True
        # Ignore desktop wallpaper / Program Manager explorer host
        if low == "explorer.exe" and title.lower() in ("program manager", ""):
            return True

        # Normalize WindowsTerminal.exe -> wt.exe matching
        key = "wt.exe" if low == "windowsterminal.exe" else low
        entry = apps.get(key)
        if entry is None:
            entry = {
                "key": key,
                "name": friendly_name_for_path(exe_path, exe_name),
                "path": exe_path,
                "hwnds": [],
                "pids": set(),
                "is_foreground": False,
            }
            apps[key] = entry
        entry["hwnds"].append(int(hwnd))
        entry["pids"].add(int(pid.value))
        if int(hwnd) == fg_hwnd:
            entry["is_foreground"] = True
        return True

    user32.EnumWindows(_enum, 0)
    return apps


def focus_window(hwnd: int) -> None:
    if not hwnd or not user32.IsWindow(hwnd):
        return
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def minimize_window(hwnd: int) -> None:
    if hwnd and user32.IsWindow(hwnd):
        user32.ShowWindow(hwnd, SW_MINIMIZE)


def close_window(hwnd: int) -> None:
    if hwnd and user32.IsWindow(hwnd):
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def launch_app(path: str) -> None:
    try:
        os.startfile(path)  # type: ignore[attr-defined]
    except Exception:
        try:
            subprocess.Popen([path], creationflags=CREATE_NO_WINDOW)
        except Exception:
            pass


def open_file_location(path: str) -> None:
    p = Path(path)
    if p.exists():
        subprocess.Popen(["explorer.exe", f"/select,{p}"], creationflags=CREATE_NO_WINDOW)


def resolve_shortcut(path: str) -> tuple[str, str]:
    """Resolve a .lnk shortcut to (display_name, target_path)."""
    p = Path(path)
    if p.suffix.lower() != ".lnk":
        return friendly_name_for_path(str(p), p.stem), str(p)
    try:
        escaped = str(p).replace("'", "''")
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"(New-Object -ComObject WScript.Shell).CreateShortcut('{escaped}').TargetPath",
            ],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=CREATE_NO_WINDOW,
        )
        target = (res.stdout or "").strip()
        if target and Path(target).exists():
            return p.stem, target
    except Exception:
        pass
    return p.stem, str(p)


def is_recycle_bin_full() -> bool:
    try:
        info = _SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(_SHQUERYRBINFO)
        if shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
            return info.i64NumItems > 0
    except Exception:
        pass
    return False


def open_recycle_bin() -> None:
    launch_app("shell:RecycleBinFolder")


def empty_recycle_bin() -> None:
    try:
        shell32.SHEmptyRecycleBinW(None, None, 0)
    except Exception:
        pass


# --- High-Resolution Windows App Icon Extraction ---

_ICON_PROVIDER: Optional[QFileIconProvider] = None


def extract_app_pixmap(path: str, size: int = 96) -> QPixmap:
    """Extract a crisp high-resolution icon for any .exe, .lnk, or folder."""
    global _ICON_PROVIDER
    if _ICON_PROVIDER is None:
        _ICON_PROVIDER = QFileIconProvider()

    # Try high-res PrivateExtractIconsW first for .exe/.ico (gets crisp 64/128px instead of blurry 32px!)
    p = Path(path)
    if p.exists() and p.suffix.lower() in (".exe", ".ico", ".dll"):
        pm = _extract_hicon_pixmap(str(p), size)
        if pm is not None and not pm.isNull():
            return pm

    info = QFileInfo(path)
    qicon = _ICON_PROVIDER.icon(info)
    if not qicon.isNull():
        pm = qicon.pixmap(QSize(size, size))
        if not pm.isNull():
            return pm
    return QPixmap()


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _extract_hicon_pixmap(path: str, size: int = 96) -> Optional[QPixmap]:
    try:
        user32.PrivateExtractIconsW.argtypes = [
            wintypes.LPCWSTR,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(wintypes.HICON),
            ctypes.POINTER(wintypes.UINT),
            wintypes.UINT,
            wintypes.UINT,
        ]
        user32.PrivateExtractIconsW.restype = wintypes.UINT
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL
        user32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(_ICONINFO)]
        user32.GetIconInfo.restype = wintypes.BOOL
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL
        gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        gdi32.CreateCompatibleDC.restype = wintypes.HDC
        gdi32.DeleteDC.argtypes = [wintypes.HDC]
        gdi32.DeleteDC.restype = wintypes.BOOL
        gdi32.GetDIBits.argtypes = [
            wintypes.HDC,
            wintypes.HBITMAP,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.UINT,
        ]
        gdi32.GetDIBits.restype = ctypes.c_int

        hicon = wintypes.HICON()
        icon_id = wintypes.UINT()
        count = user32.PrivateExtractIconsW(
            path, 0, size, size, ctypes.byref(hicon), ctypes.byref(icon_id), 1, 0
        )
        if not count or not hicon.value:
            return None

        try:
            ii = _ICONINFO()
            if not user32.GetIconInfo(hicon, ctypes.byref(ii)):
                return None
            try:
                if not ii.hbmColor:
                    return None
                hdc = gdi32.CreateCompatibleDC(None)
                try:
                    bmi = _BITMAPINFOHEADER()
                    bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
                    bmi.biWidth = size
                    bmi.biHeight = -size  # top-down DIB
                    bmi.biPlanes = 1
                    bmi.biBitCount = 32
                    bmi.biCompression = 0

                    buf = (ctypes.c_ubyte * (size * size * 4))()
                    lines = gdi32.GetDIBits(
                        hdc, ii.hbmColor, 0, size, ctypes.byref(buf), ctypes.byref(bmi), 0
                    )
                    if lines <= 0:
                        return None
                    raw = bytes(buf)
                    # Check if icon has non-zero alpha; if all-zero alpha, fallback to QFileIconProvider
                    if not any(raw[3::4]):
                        return None
                    img = QImage(raw, size, size, size * 4, QImage.Format.Format_ARGB32).copy()
                    return QPixmap.fromImage(img)
                finally:
                    gdi32.DeleteDC(hdc)
            finally:
                if ii.hbmColor:
                    gdi32.DeleteObject(ii.hbmColor)
                if ii.hbmMask:
                    gdi32.DeleteObject(ii.hbmMask)
        finally:
            user32.DestroyIcon(hicon)
    except Exception:
        return None
