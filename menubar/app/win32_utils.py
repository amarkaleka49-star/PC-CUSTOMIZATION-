"""Native Windows Win32 & DWM utilities (Acrylic glass, focus tracking, hotkeys, power)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import os
import subprocess
import time
from pathlib import Path
from typing import Optional

import psutil


user32 = ctypes.windll.user32
dwmapi = ctypes.windll.dwmapi
shell32 = ctypes.windll.shell32
kernel32 = ctypes.windll.kernel32
powrprof = ctypes.windll.powrprof

# Explicit 64-bit-safe Win32 function prototypes (prevents HWND truncation / access violations)
try:
    user32.SetWindowCompositionAttribute.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.SetWindowCompositionAttribute.restype = wintypes.BOOL
except Exception:
    pass

dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long

user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.IsZoomed.argtypes = [wintypes.HWND]
user32.IsZoomed.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.LockWorkStation.argtypes = []
user32.LockWorkStation.restype = wintypes.BOOL
powrprof.SetSuspendState.argtypes = [wintypes.BOOLEAN, wintypes.BOOLEAN, wintypes.BOOLEAN]
powrprof.SetSuspendState.restype = wintypes.BOOLEAN
shell32.SHEmptyRecycleBinW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.DWORD]
shell32.SHEmptyRecycleBinW.restype = ctypes.c_long

CREATE_NO_WINDOW = 0x08000000

# Window styles
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_APPWINDOW = 0x00040000

# ShowWindow commands
SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOWMAXIMIZED = 3
SW_SHOWNOACTIVATE = 4
SW_MINIMIZE = 6
SW_RESTORE = 9

WM_CLOSE = 0x0010

# DWM attributes (Windows 11)
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_DEFAULT = 0
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWMWCP_ROUNDSMALL = 3
DWMWA_COLOR_NONE = 0xFFFFFFFE

# Accent policy for SetWindowCompositionAttribute
ACCENT_DISABLED = 0
ACCENT_ENABLE_BLURBEHIND = 3
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4
WCA_ACCENT_POLICY = 19

# Virtual key codes
VK_CONTROL = 0x11
VK_MENU = 0x12      # Alt
VK_SHIFT = 0x10
VK_LWIN = 0x5B
VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_F4 = 0x73
VK_F11 = 0x7A
VK_OEM_PLUS = 0xBB
VK_OEM_MINUS = 0xBD
VK_OEM_PERIOD = 0xBE
VK_OEM_COMMA = 0xBC
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002

FRIENDLY_APP_NAMES: dict[str, str] = {
    "explorer.exe": "Finder",
    "chrome.exe": "Chrome",
    "msedge.exe": "Edge",
    "firefox.exe": "Firefox",
    "brave.exe": "Brave",
    "opera.exe": "Opera",
    "code.exe": "VS Code",
    "cursor.exe": "Cursor",
    "windowsterminal.exe": "Terminal",
    "cmd.exe": "Terminal",
    "powershell.exe": "PowerShell",
    "pwsh.exe": "PowerShell",
    "notepad.exe": "TextEdit",
    "notepad++.exe": "Notepad++",
    "spotify.exe": "Spotify",
    "discord.exe": "Discord",
    "slack.exe": "Slack",
    "teams.exe": "Teams",
    "ms-teams.exe": "Teams",
    "winword.exe": "Word",
    "excel.exe": "Excel",
    "powerpnt.exe": "PowerPoint",
    "outlook.exe": "Mail",
    "olk.exe": "Mail",
    "vlc.exe": "VLC",
    "obs64.exe": "OBS Studio",
    "photoshop.exe": "Photoshop",
    "figma.exe": "Figma",
    "steam.exe": "Steam",
    "taskmgr.exe": "Activity Monitor",
    "systemsettings.exe": "System Settings",
    "applicationframehost.exe": "App",
    "whatsapp.exe": "WhatsApp",
    "telegram.exe": "Telegram",
    "snippingtool.exe": "Screenshot",
}


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint32),
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def _hex_to_aabbggrr(tint_hex: str, opacity: float) -> int:
    clean = tint_hex.lstrip("#")
    if len(clean) != 6:
        clean = "161820"
    r = int(clean[0:2], 16)
    g = int(clean[2:4], 16)
    b = int(clean[4:6], 16)
    # Crystal-clear frosted glass alpha so wallpaper & windows bleed cleanly through Acrylic blur
    a = max(0x0A, min(0xB8, int(opacity * 255 * 0.36)))
    return (a << 24) | (b << 16) | (g << 8) | r


def apply_acrylic_glass(
    hwnd: int,
    tint_hex: str = "#121218",
    opacity: float = 0.72,
    enabled: bool = True,
    rounded: bool = False,
) -> None:
    """Apply Windows 11 DWM dark frosted Acrylic blur and optional rounded clipping."""
    if not hwnd:
        return
    try:
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(dark), ctypes.sizeof(dark)
        )
        corner_pref = ctypes.c_int(DWMWCP_ROUND if rounded else DWMWCP_DONOTROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd,
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner_pref),
            ctypes.sizeof(corner_pref),
        )
        # Hide Windows default border so our glass hairline shines cleanly
        no_border = ctypes.c_uint32(DWMWA_COLOR_NONE)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_BORDER_COLOR, ctypes.byref(no_border), ctypes.sizeof(no_border)
        )
    except Exception:
        pass

    try:
        policy = ACCENT_POLICY()
        if enabled:
            policy.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
            policy.AccentFlags = 2
            policy.GradientColor = _hex_to_aabbggrr(tint_hex, opacity)
        else:
            policy.AccentState = ACCENT_DISABLED
            policy.AccentFlags = 0
            policy.GradientColor = 0
        policy.AnimationId = 0

        data = WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = WCA_ACCENT_POLICY
        data.Data = ctypes.cast(ctypes.byref(policy), ctypes.c_void_p)
        data.SizeOfData = ctypes.sizeof(policy)
        user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data))
    except Exception:
        pass


def make_window_no_activate(hwnd: int) -> None:
    """Ensure the menu bar never steals keyboard focus when shown or hovered."""
    if not hwnd:
        return
    try:
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style = (style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
    except Exception:
        pass


def get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return 0, 9999


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def _friendly_app_name(exe_name: str, title: str) -> str:
    low = exe_name.lower()
    if low in FRIENDLY_APP_NAMES:
        name = FRIENDLY_APP_NAMES[low]
        if low == "applicationframehost.exe" and title:
            return title.split(" - ")[-1][:22]
        return name
    stem = Path(exe_name).stem
    if not stem:
        return "Finder"
    return stem[0].upper() + stem[1:]


def get_foreground_window_info(own_pid: int) -> Optional[dict]:
    """Return metadata for the active external foreground window, or None if it's our own app."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == own_pid or pid.value == 0:
        return None

    title = _get_window_title(hwnd)
    exe_name = ""
    exe_path = ""
    try:
        proc = psutil.Process(pid.value)
        exe_name = proc.name()
        exe_path = proc.exe()
    except Exception:
        pass

    # Ignore Windows shell transient overlays
    if exe_name.lower() in {"searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe"}:
        return None

    app_name = _friendly_app_name(exe_name, title)
    if exe_name.lower() == "explorer.exe" and not title:
        app_name = "Finder"

    return {
        "hwnd": int(hwnd),
        "pid": int(pid.value),
        "app_name": app_name[:24],
        "title": title,
        "exe_name": exe_name,
        "exe_path": exe_path,
    }


def list_open_windows(own_pid: int) -> list[dict]:
    """List visible top-level application windows (for Window menu and Force Quit)."""
    results: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def enum_proc(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        title = _get_window_title(hwnd)
        if not title:
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid or pid.value == 0:
            return True

        exe_name = ""
        try:
            exe_name = psutil.Process(pid.value).name()
        except Exception:
            pass
        if exe_name.lower() in {
            "textinputhost.exe",
            "searchhost.exe",
            "shellexperiencehost.exe",
            "startmenuexperiencehost.exe",
            "lockapp.exe",
        }:
            return True

        results.append(
            {
                "hwnd": int(hwnd),
                "pid": int(pid.value),
                "title": title,
                "exe_name": exe_name,
                "app_name": _friendly_app_name(exe_name, title),
            }
        )
        return True

    user32.EnumWindows(enum_proc, 0)
    return results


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


def maximize_or_restore_window(hwnd: int) -> None:
    if not hwnd or not user32.IsWindow(hwnd):
        return
    if user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    else:
        user32.ShowWindow(hwnd, SW_SHOWMAXIMIZED)


def close_window(hwnd: int) -> None:
    if hwnd and user32.IsWindow(hwnd):
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)


def force_kill_pid(pid: int) -> bool:
    try:
        proc = psutil.Process(pid)
        proc.kill()
        return True
    except Exception:
        return False


def hide_other_windows(keep_hwnd: int, own_pid: int) -> None:
    for w in list_open_windows(own_pid):
        if w["hwnd"] != keep_hwnd:
            minimize_window(w["hwnd"])


def show_all_windows(own_pid: int) -> None:
    for w in list_open_windows(own_pid):
        if user32.IsIconic(w["hwnd"]):
            user32.ShowWindow(w["hwnd"], SW_RESTORE)


def send_hotkey(*vk_codes: int) -> None:
    """Press and release a key combination cleanly using Win32 SendInput."""
    if not vk_codes:
        return
    inputs: list[INPUT] = []
    for vk in vk_codes:
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        inputs.append(inp)
    for vk in reversed(vk_codes):
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.union.ki = KEYBDINPUT(
            wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
        inputs.append(inp)
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(INPUT))


def send_hotkey_to_window(hwnd: Optional[int], *vk_codes: int) -> None:
    """Restore focus to the target external window before sending a shortcut."""
    if hwnd and user32.IsWindow(hwnd):
        focus_window(hwnd)
        time.sleep(0.05)
    send_hotkey(*vk_codes)


def send_media_key(vk_code: int) -> None:
    send_hotkey(vk_code)


# --- Power & Shell Actions ---

def lock_screen() -> None:
    user32.LockWorkStation()


def sleep_pc() -> None:
    powrprof.SetSuspendState(False, True, False)


def restart_pc() -> None:
    subprocess.Popen(["shutdown", "/r", "/t", "0"], creationflags=CREATE_NO_WINDOW)


def shutdown_pc() -> None:
    subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=CREATE_NO_WINDOW)


def logout_user() -> None:
    subprocess.Popen(["shutdown", "/l"], creationflags=CREATE_NO_WINDOW)


def empty_recycle_bin() -> None:
    # SHERB_NOCONFIRMATION = 1, SHERB_NOPROGRESSUI = 2
    try:
        shell32.SHEmptyRecycleBinW(None, None, 0)
    except Exception:
        pass


def open_target(target: str) -> None:
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except Exception:
        try:
            subprocess.Popen(["cmd", "/c", "start", "", target], creationflags=CREATE_NO_WINDOW)
        except Exception:
            pass


def get_recent_files(limit: int = 12) -> list[tuple[str, str]]:
    """Return recent Windows files as (display_name, path) tuples."""
    recent_dir = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Recent"
    if not recent_dir.exists():
        return []
    entries: list[tuple[float, str, str]] = []
    try:
        for item in recent_dir.iterdir():
            if item.suffix.lower() == ".lnk":
                try:
                    stat = item.stat()
                    label = item.stem
                    entries.append((stat.st_mtime, label, str(item)))
                except OSError:
                    continue
    except OSError:
        return []
    entries.sort(key=lambda x: x[0], reverse=True)
    return [(label, path) for _, label, path in entries[:limit]]


def get_desktop_dir() -> Path:
    """Resolve user's actual Desktop path (OneDrive or local)."""
    candidates = [
        Path(os.environ.get("USERPROFILE", "")) / "OneDrive" / "Desktop",
        Path(os.environ.get("USERPROFILE", "")) / "Desktop",
    ]
    for c in candidates:
        if c.exists():
            return c
    return Path.home()
