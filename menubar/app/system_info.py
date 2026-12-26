"""System telemetry and controls: Volume, Brightness, Battery, Wi-Fi, Hardware specs, Spotlight index."""

from __future__ import annotations

import ast
import asyncio
import ctypes
import ctypes.wintypes as wintypes
import getpass
import operator
import os
import platform
import re
import socket
import subprocess
import time
import urllib.parse
import winreg
from pathlib import Path
from typing import Any, Optional

import psutil

CREATE_NO_WINDOW = 0x08000000


class VolumeController:
    """Safe wrapper around pycaw Windows Core Audio master volume."""

    def __init__(self) -> None:
        self._endpoint = None
        self._init_endpoint()

    def _init_endpoint(self) -> None:
        try:
            import comtypes
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            try:
                comtypes.CoInitialize()
            except Exception:
                pass
            devices = AudioUtilities.GetSpeakers()
            # pycaw >= 2024 may expose .EndpointVolume directly or via .Activate
            if hasattr(devices, "EndpointVolume"):
                self._endpoint = devices.EndpointVolume
            else:
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self._endpoint = cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            self._endpoint = None

    def available(self) -> bool:
        if self._endpoint is None:
            self._init_endpoint()
        return self._endpoint is not None

    def get_volume(self) -> int:
        if not self.available():
            return 50
        try:
            val = self._endpoint.GetMasterVolumeLevelScalar()
            return max(0, min(100, int(round(val * 100))))
        except Exception:
            self._endpoint = None
            return 50

    def set_volume(self, percent: int) -> None:
        if not self.available():
            return
        try:
            clamped = max(0, min(100, int(percent))) / 100.0
            self._endpoint.SetMasterVolumeLevelScalar(clamped, None)
            if clamped > 0 and self.is_muted():
                self._endpoint.SetMute(0, None)
        except Exception:
            self._endpoint = None

    def is_muted(self) -> bool:
        if not self.available():
            return False
        try:
            return bool(self._endpoint.GetMute())
        except Exception:
            return False

    def set_mute(self, muted: bool) -> None:
        if not self.available():
            return
        try:
            self._endpoint.SetMute(1 if muted else 0, None)
        except Exception:
            pass

    def toggle_mute(self) -> bool:
        new_state = not self.is_muted()
        self.set_mute(new_state)
        return new_state


class BrightnessController:
    """Safe wrapper around screen-brightness-control."""

    def __init__(self) -> None:
        self._sbc = None
        try:
            import screen_brightness_control as sbc

            self._sbc = sbc
        except Exception:
            self._sbc = None

    def get_brightness(self) -> Optional[int]:
        if self._sbc is None:
            return None
        try:
            vals = self._sbc.get_brightness()
            if isinstance(vals, list) and vals:
                return max(0, min(100, int(vals[0])))
            if isinstance(vals, (int, float)):
                return max(0, min(100, int(vals)))
        except Exception:
            pass
        return None

    def set_brightness(self, percent: int) -> bool:
        if self._sbc is None:
            return False
        try:
            self._sbc.set_brightness(max(0, min(100, int(percent))))
            return True
        except Exception:
            return False


def get_battery_info() -> dict[str, Any]:
    try:
        batt = psutil.sensors_battery()
    except Exception:
        batt = None

    if batt is None:
        return {
            "present": False,
            "percent": 100,
            "plugged": True,
            "time_str": "Power Adapter",
        }

    secs = batt.secsleft
    if batt.power_plugged:
        time_str = "Fully Charged" if batt.percent >= 99 else "Charging"
    elif secs in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED) or secs < 0:
        time_str = "Calculating..."
    else:
        hrs = secs // 3600
        mins = (secs % 3600) // 60
        time_str = f"{hrs}h {mins:02d}m remaining" if hrs else f"{mins} min remaining"

    return {
        "present": True,
        "percent": max(0, min(100, int(round(batt.percent)))),
        "plugged": bool(batt.power_plugged),
        "time_str": time_str,
    }


def _run_hidden(cmd: list[str], timeout: float = 3.0) -> str:
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
            encoding="utf-8",
            errors="ignore",
        )
        return res.stdout or ""
    except Exception:
        return ""


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "Offline"


def get_wifi_status() -> dict[str, Any]:
    out = _run_hidden(["netsh", "wlan", "show", "interfaces"], timeout=2.5)
    connected = False
    ssid = ""
    signal = 0
    state = "Disconnected"

    for line in out.splitlines():
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        k = key.strip().lower()
        v = val.strip()
        if k == "state":
            state = v.capitalize()
            connected = v.lower() == "connected"
        elif k == "ssid" and not k.startswith("bssid"):
            ssid = v
        elif k == "signal":
            m = re.search(r"(\d+)", v)
            if m:
                signal = int(m.group(1))

    ip = get_local_ip() if connected else "Not Connected"
    # Check ethernet fallback
    ethernet = False
    if not connected and ip != "Offline" and ip != "Not Connected":
        ethernet = True

    return {
        "connected": connected,
        "ethernet": ethernet,
        "ssid": ssid if connected else ("Ethernet" if ethernet else "Not Connected"),
        "signal": signal if connected else (100 if ethernet else 0),
        "state": state,
        "ip": ip,
    }


def scan_wifi_networks() -> list[dict[str, Any]]:
    out = _run_hidden(["netsh", "wlan", "show", "networks", "mode=bssid"], timeout=4.0)
    networks: list[dict[str, Any]] = []
    seen: set[str] = set()
    current: dict[str, Any] = {}

    for raw in out.splitlines():
        line = raw.strip()
        if line.startswith("SSID ") and ":" in line:
            if current.get("ssid") and current["ssid"] not in seen:
                seen.add(current["ssid"])
                networks.append(current)
            ssid = line.split(":", 1)[1].strip()
            current = {"ssid": ssid, "signal": 65, "auth": "WPA2"}
        elif line.startswith("Authentication") and ":" in line and current:
            current["auth"] = line.split(":", 1)[1].strip()
        elif line.startswith("Signal") and ":" in line and current:
            m = re.search(r"(\d+)", line.split(":", 1)[1])
            if m:
                current["signal"] = max(current.get("signal", 0), int(m.group(1)))

    if current.get("ssid") and current["ssid"] not in seen:
        networks.append(current)

    networks.sort(key=lambda n: n["signal"], reverse=True)
    return networks[:10]


def connect_wifi(ssid: str) -> None:
    subprocess.Popen(
        ["netsh", "wlan", "connect", f"name={ssid}"],
        creationflags=CREATE_NO_WINDOW,
    )


def disconnect_wifi() -> None:
    subprocess.Popen(
        ["netsh", "wlan", "disconnect"],
        creationflags=CREATE_NO_WINDOW,
    )


def set_power_plan(mode: str) -> None:
    """Switch Windows power scheme: 'saver', 'balanced', or 'performance'."""
    guids = {
        "saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
        "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
        "performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    }
    guid = guids.get(mode)
    if guid:
        subprocess.Popen(["powercfg", "/setactive", guid], creationflags=CREATE_NO_WINDOW)


def get_live_system_stats() -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=None)
    vm = psutil.virtual_memory()
    try:
        disk = psutil.disk_usage("C:\\")
        disk_pct = disk.percent
        disk_used_gb = disk.used / (1024**3)
        disk_total_gb = disk.total / (1024**3)
    except Exception:
        disk_pct = 0.0
        disk_used_gb = 0.0
        disk_total_gb = 0.0

    uptime_sec = int(time.time() - psutil.boot_time())
    days, rem = divmod(uptime_sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days:
        uptime_str = f"{days}d {hours}h {mins}m"
    elif hours:
        uptime_str = f"{hours}h {mins}m"
    else:
        uptime_str = f"{mins}m"

    return {
        "cpu_pct": round(cpu, 1),
        "ram_pct": round(vm.percent, 1),
        "ram_used_gb": round(vm.used / (1024**3), 1),
        "ram_total_gb": round(vm.total / (1024**3), 1),
        "disk_pct": round(disk_pct, 1),
        "disk_used_gb": round(disk_used_gb, 0),
        "disk_total_gb": round(disk_total_gb, 0),
        "uptime": uptime_str,
    }


def get_pc_specs() -> dict[str, str]:
    cpu_name = platform.processor() or "Unknown CPU"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        ) as k:
            cpu_name = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        pass

    os_caption = f"Windows {platform.release()}"
    os_build = platform.version()
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion",
        ) as k:
            prod = winreg.QueryValueEx(k, "ProductName")[0]
            build = int(winreg.QueryValueEx(k, "CurrentBuildNumber")[0])
            display_ver = ""
            try:
                display_ver = winreg.QueryValueEx(k, "DisplayVersion")[0]
            except OSError:
                pass
            if build >= 22000:
                prod = prod.replace("Windows 10", "Windows 11")
            os_caption = f"{prod} {display_ver}".strip()
            os_build = f"Build {build}"
    except Exception:
        pass

    gpu_name = "Integrated / DirectX GPU"
    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000",
        ) as k:
            gpu_name = winreg.QueryValueEx(k, "DriverDesc")[0].strip()
    except OSError:
        pass

    vm = psutil.virtual_memory()
    ram_gb = round(vm.total / (1024**3))

    return {
        "hostname": socket.gethostname(),
        "username": getpass.getuser(),
        "os": os_caption,
        "build": os_build,
        "cpu": cpu_name,
        "gpu": gpu_name,
        "ram": f"{ram_gb} GB",
        "cores": f"{psutil.cpu_count(logical=False) or 1} Cores / {psutil.cpu_count(logical=True) or 1} Threads",
    }


# --- Safe Math Evaluator for Spotlight ---

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def try_eval_math(expr: str) -> Optional[str]:
    text = expr.strip()
    if not text:
        return None
    if text.startswith("="):
        text = text[1:].strip()
    # Support "15% of 400"
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE)
    if m:
        val = (float(m.group(1)) / 100.0) * float(m.group(2))
        return f"{val:g}"
    if not re.fullmatch(r"[\d\s+\-*/().%^]+", text):
        return None
    if not any(op in text for op in "+-*/%^"):
        return None
    text = text.replace("^", "**")
    try:
        node = ast.parse(text, mode="eval").body

        def _eval(n: ast.AST) -> float:
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
                return float(n.value)
            if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
                if isinstance(n.op, ast.Pow) and abs(_eval(n.right)) > 100:
                    raise ValueError("Exponent too large")
                return _OPS[type(n.op)](_eval(n.left), _eval(n.right))
            if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
                return _OPS[type(n.op)](_eval(n.operand))
            raise ValueError("Unsupported")

        result = _eval(node)
        if abs(result - round(result)) < 1e-9:
            return f"{int(round(result)):,}"
        return f"{result:,.6f}".rstrip("0").rstrip(".")
    except Exception:
        return None


class SpotlightIndex:
    """Fast local index of installed Start Menu apps, system actions, and user files."""

    SYSTEM_COMMANDS: list[dict[str, str]] = [
        {"title": "System Settings", "subtitle": "Windows Settings", "kind": "Command", "action": "uri:ms-settings:"},
        {"title": "Kaleka Bar Settings", "subtitle": "Configure Menu Bar", "kind": "Settings", "action": "internal:settings"},
        {"title": "Task Manager", "subtitle": "Activity Monitor", "kind": "App", "action": "exe:taskmgr.exe"},
        {"title": "Terminal", "subtitle": "Windows Terminal / PowerShell", "kind": "App", "action": "exe:wt.exe"},
        {"title": "Calculator", "subtitle": "Windows Calculator", "kind": "App", "action": "exe:calc.exe"},
        {"title": "Notepad", "subtitle": "Text Editor", "kind": "App", "action": "exe:notepad.exe"},
        {"title": "File Explorer", "subtitle": "Finder / Browse Files", "kind": "App", "action": "exe:explorer.exe"},
        {"title": "Screenshot", "subtitle": "Snipping Tool", "kind": "Command", "action": "uri:ms-screenclip:"},
        {"title": "Lock Screen", "subtitle": "Lock Windows immediately", "kind": "Power", "action": "internal:lock"},
        {"title": "Sleep", "subtitle": "Put PC to sleep", "kind": "Power", "action": "internal:sleep"},
        {"title": "About This PC", "subtitle": "Hardware & OS details", "kind": "System", "action": "internal:about"},
        {"title": "Force Quit Applications", "subtitle": "Close unresponsive apps", "kind": "System", "action": "internal:force_quit"},
        {"title": "Wi-Fi Settings", "subtitle": "Manage wireless networks", "kind": "Command", "action": "uri:ms-settings:network-wifi"},
        {"title": "Bluetooth Settings", "subtitle": "Connect Bluetooth devices", "kind": "Command", "action": "uri:ms-settings:bluetooth"},
        {"title": "Sound Settings", "subtitle": "Audio devices & volume", "kind": "Command", "action": "uri:ms-settings:sound"},
        {"title": "Display Settings", "subtitle": "Resolution, scale & night light", "kind": "Command", "action": "uri:ms-settings:display"},
    ]

    def __init__(self) -> None:
        self._items: list[dict[str, str]] = list(self.SYSTEM_COMMANDS)

    def rebuild(self) -> None:
        items: list[dict[str, str]] = list(self.SYSTEM_COMMANDS)
        seen_names: set[str] = {i["title"].lower() for i in items}

        start_dirs = [
            Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        for sdir in start_dirs:
            if not sdir.exists():
                continue
            for root, _dirs, files in os.walk(sdir):
                for fname in files:
                    if not fname.lower().endswith(".lnk"):
                        continue
                    stem = Path(fname).stem
                    low = stem.lower()
                    if low in seen_names or "uninstall" in low:
                        continue
                    seen_names.add(low)
                    items.append(
                        {
                            "title": stem,
                            "subtitle": "Application",
                            "kind": "App",
                            "action": f"file:{Path(root) / fname}",
                        }
                    )

        user_profile = Path(os.environ.get("USERPROFILE", ""))
        quick_dirs = [
            user_profile / "OneDrive" / "Desktop",
            user_profile / "Desktop",
            user_profile / "Downloads",
            user_profile / "Documents",
        ]
        seen_paths: set[str] = set()
        for qdir in quick_dirs:
            if not qdir.exists():
                continue
            try:
                for entry in list(qdir.iterdir())[:80]:
                    pstr = str(entry)
                    if pstr in seen_paths or entry.name.startswith("."):
                        continue
                    seen_paths.add(pstr)
                    items.append(
                        {
                            "title": entry.name,
                            "subtitle": str(qdir.name),
                            "kind": "Folder" if entry.is_dir() else "File",
                            "action": f"file:{pstr}",
                        }
                    )
            except OSError:
                continue

        self._items = items

    def search(self, query: str, limit: int = 8) -> list[dict[str, str]]:
        q = query.strip()
        if not q:
            return self.SYSTEM_COMMANDS[:6]

        results: list[tuple[int, dict[str, str]]] = []

        # Live calculator check
        calc = try_eval_math(q)
        if calc is not None:
            results.append(
                (
                    1000,
                    {
                        "title": f"= {calc}",
                        "subtitle": f"Calculator · Copy {calc} to clipboard",
                        "kind": "Calc",
                        "action": f"copy:{calc}",
                    },
                )
            )

        ql = q.lower()
        for item in self._items:
            title_l = item["title"].lower()
            sub_l = item["subtitle"].lower()
            if title_l == ql:
                score = 500
            elif title_l.startswith(ql):
                score = 300 - len(title_l)
            elif ql in title_l:
                score = 180 - title_l.index(ql)
            elif ql in sub_l:
                score = 80
            else:
                continue
            if item["kind"] in ("App", "Command", "Settings"):
                score += 40
            results.append((score, item))

        results.sort(key=lambda pair: pair[0], reverse=True)
        top = [item for _, item in results[:limit]]

        # Always append web search option
        top.append(
            {
                "title": f'Search Web for "{q}"',
                "subtitle": "Open in default browser",
                "kind": "Web",
                "action": f"web:{q}",
            }
        )
        return top[:limit]


# ---------------------------------------------------------------------------
# Live Media (Windows SMTC), Spotify Playlists, Bluetooth, Active Audio Tabs
# ---------------------------------------------------------------------------

def _run_async(coro):
    """Run a WinRT coroutine safely on its own temporary event loop."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _friendly_media_app(app_id: str) -> str:
    low = (app_id or "").lower()
    if "spotify" in low:
        return "Spotify"
    if "chrome" in low:
        return "Chrome"
    if "msedge" in low or "edge" in low:
        return "Edge"
    if "firefox" in low:
        return "Firefox"
    if "brave" in low:
        return "Brave"
    if "opera" in low:
        return "Opera"
    if "vlc" in low:
        return "VLC"
    if "applemusic" in low or "itunes" in low:
        return "Apple Music"
    if "music" in low or "zune" in low:
        return "Media Player"
    if not app_id:
        return "Media"
    stem = app_id.split("!")[0].split(".")[-1]
    return stem.replace(".exe", "").strip() or "Media"


def _td_to_seconds(td) -> float:
    if td is None:
        return 0.0
    try:
        if hasattr(td, "total_seconds"):
            return max(0.0, float(td.total_seconds()))
        if hasattr(td, "duration"):
            return max(0.0, float(td.duration) / 10_000_000.0)
    except Exception:
        pass
    return 0.0


def get_now_playing_info(include_thumbnail: bool = True) -> dict[str, Any]:
    """Query Windows 11 SMTC for track title, artist, album, timeline, artwork bytes, and sessions."""
    empty: dict[str, Any] = {
        "active": False,
        "title": "Not Playing",
        "artist": "",
        "album": "",
        "app": "",
        "is_playing": False,
        "position_sec": 0.0,
        "duration_sec": 0.0,
        "thumbnail": b"",
        "sessions": [],
    }
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as GSMTC,
        )

        async def _read_thumb(thumb_ref) -> bytes:
            if not thumb_ref:
                return b""
            try:
                from winrt.windows.storage.streams import DataReader

                stream = await thumb_ref.open_read_async()
                sz = int(stream.size)
                if sz <= 0 or sz > 4_000_000:
                    return b""
                reader = DataReader(stream.get_input_stream_at(0))
                await reader.load_async(sz)
                buf = bytearray(sz)
                reader.read_bytes(buf)
                return bytes(buf)
            except Exception:
                return b""

        async def _query():
            mgr = await GSMTC.request_async()
            cur = mgr.get_current_session()
            all_sessions = []
            raw_map = []
            for sess in mgr.get_sessions():
                try:
                    props = await sess.try_get_media_properties_async()
                    pb = sess.get_playback_info()
                    tl = sess.get_timeline_properties()
                    is_pl = int(pb.playback_status) == 4
                    entry = {
                        "app": _friendly_media_app(sess.source_app_user_model_id),
                        "raw_app": (sess.source_app_user_model_id or "").lower(),
                        "title": (props.title or "").strip(),
                        "artist": (props.artist or "").strip(),
                        "album": (props.album_title or "").strip(),
                        "is_playing": is_pl,
                        "position_sec": _td_to_seconds(tl.position) if tl else 0.0,
                        "duration_sec": _td_to_seconds(tl.end_time) if tl else 0.0,
                        "is_current": (
                            cur is not None
                            and sess.source_app_user_model_id == cur.source_app_user_model_id
                        ),
                    }
                    all_sessions.append(entry)
                    raw_map.append((entry, props.thumbnail))
                except Exception:
                    continue

            chosen = None
            chosen_thumb_ref = None
            for entry, tref in raw_map:
                if entry["is_playing"]:
                    chosen, chosen_thumb_ref = entry, tref
                    break
            if chosen is None:
                for entry, tref in raw_map:
                    if entry["is_current"] and entry["title"]:
                        chosen, chosen_thumb_ref = entry, tref
                        break
            if chosen is None and raw_map:
                chosen, chosen_thumb_ref = raw_map[0]

            if chosen and chosen["title"]:
                thumb_bytes = await _read_thumb(chosen_thumb_ref) if include_thumbnail else b""
                return {
                    "active": True,
                    "title": chosen["title"],
                    "artist": chosen["artist"],
                    "album": chosen["album"],
                    "app": chosen["app"],
                    "is_playing": chosen["is_playing"],
                    "position_sec": chosen["position_sec"],
                    "duration_sec": chosen["duration_sec"],
                    "thumbnail": thumb_bytes,
                    "sessions": all_sessions,
                }
            return {**empty, "sessions": all_sessions}

        return _run_async(_query())
    except Exception:
        return empty


def seek_media_position(seconds: float) -> bool:
    """Seek current Windows SMTC playback position to `seconds`."""
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as GSMTC,
        )

        async def _seek():
            mgr = await GSMTC.request_async()
            sess = mgr.get_current_session()
            if sess is None:
                sessions = list(mgr.get_sessions())
                sess = sessions[0] if sessions else None
            if sess is None:
                return False
            ticks = max(0, int(seconds * 10_000_000))
            return bool(await sess.try_change_playback_position_async(ticks))

        return bool(_run_async(_seek()))
    except Exception:
        return False


def control_media(action: str) -> bool:
    """Control active Windows SMTC session ('toggle', 'next', 'prev'), falling back to media keys."""
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as GSMTC,
        )

        async def _do():
            mgr = await GSMTC.request_async()
            sess = mgr.get_current_session()
            if sess is None:
                sessions = list(mgr.get_sessions())
                sess = sessions[0] if sessions else None
            if sess is None:
                return False
            if action == "toggle":
                return bool(await sess.try_toggle_play_pause_async())
            if action == "next":
                return bool(await sess.try_skip_next_async())
            if action == "prev":
                return bool(await sess.try_skip_previous_async())
            return False

        if _run_async(_do()):
            return True
    except Exception:
        pass

    from app.win32_utils import (
        VK_MEDIA_NEXT_TRACK,
        VK_MEDIA_PLAY_PAUSE,
        VK_MEDIA_PREV_TRACK,
        send_media_key,
    )

    vk_map = {
        "toggle": VK_MEDIA_PLAY_PAUSE,
        "next": VK_MEDIA_NEXT_TRACK,
        "prev": VK_MEDIA_PREV_TRACK,
    }
    if action in vk_map:
        send_media_key(vk_map[action])
        return True
    return False


def resolve_spotify_uri(raw: str) -> str:
    """Normalize a Spotify web URL, URI, or plain search name into a launchable URI."""
    s = (raw or "").strip()
    if not s:
        return "spotify:"
    if s.startswith("spotify:"):
        return s
    m = re.search(
        r"open\.spotify\.com/(playlist|album|track|artist|show|episode)/([A-Za-z0-9]+)",
        s,
    )
    if m:
        return f"spotify:{m.group(1)}:{m.group(2)}"
    if s.startswith("http://") or s.startswith("https://"):
        return s
    return f"spotify:search:{urllib.parse.quote(s)}"


def launch_spotify_item(raw: str) -> None:
    """Open a Spotify playlist/URI in the Spotify app, falling back to browser if needed."""
    from app.win32_utils import open_target

    target = resolve_spotify_uri(raw)
    try:
        os.startfile(target)  # type: ignore[attr-defined]
    except Exception:
        # Fallback to web Spotify if desktop app isn't registered
        if raw.startswith("http://") or raw.startswith("https://"):
            open_target(raw)
        elif target.startswith("spotify:playlist:"):
            pid = target.split(":")[-1]
            open_target(f"https://open.spotify.com/playlist/{pid}")
        elif target.startswith("spotify:search:"):
            q = target.split("spotify:search:", 1)[1]
            open_target(f"https://open.spotify.com/search/{q}")
        else:
            open_target("https://open.spotify.com/")


# --- Bluetooth Radio + Paired/Connected Devices (WinRT + bthprops.cpl) ---

class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", wintypes.WORD),
        ("wMonth", wintypes.WORD),
        ("wDayOfWeek", wintypes.WORD),
        ("wDay", wintypes.WORD),
        ("wHour", wintypes.WORD),
        ("wMinute", wintypes.WORD),
        ("wSecond", wintypes.WORD),
        ("wMilliseconds", wintypes.WORD),
    ]


class _BLUETOOTH_DEVICE_SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("fReturnAuthenticated", wintypes.BOOL),
        ("fReturnRemembered", wintypes.BOOL),
        ("fReturnUnknown", wintypes.BOOL),
        ("fReturnConnected", wintypes.BOOL),
        ("fIssueInquiry", wintypes.BOOL),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", wintypes.HANDLE),
    ]


class _BLUETOOTH_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("Address", ctypes.c_uint64),
        ("ulClassofDevice", wintypes.ULONG),
        ("fConnected", wintypes.BOOL),
        ("fRemembered", wintypes.BOOL),
        ("fAuthenticated", wintypes.BOOL),
        ("stLastSeen", _SYSTEMTIME),
        ("stLastUsed", _SYSTEMTIME),
        ("szName", wintypes.WCHAR * 248),
    ]


def _classify_bt_device(cod: int) -> str:
    major = (cod >> 8) & 0x1F
    return {
        1: "Computer",
        2: "Phone",
        4: "Audio",
        5: "Input",
        6: "Imaging",
        7: "Wearable",
    }.get(major, "Device")


def _enum_bluetooth_devices() -> list[dict[str, Any]]:
    devices: list[dict[str, Any]] = []
    try:
        bth = ctypes.WinDLL("bthprops.cpl")
        bth.BluetoothFindFirstDevice.argtypes = [
            ctypes.POINTER(_BLUETOOTH_DEVICE_SEARCH_PARAMS),
            ctypes.POINTER(_BLUETOOTH_DEVICE_INFO),
        ]
        bth.BluetoothFindFirstDevice.restype = wintypes.HANDLE
        bth.BluetoothFindNextDevice.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_BLUETOOTH_DEVICE_INFO),
        ]
        bth.BluetoothFindNextDevice.restype = wintypes.BOOL
        bth.BluetoothFindDeviceClose.argtypes = [wintypes.HANDLE]
        bth.BluetoothFindDeviceClose.restype = wintypes.BOOL

        params = _BLUETOOTH_DEVICE_SEARCH_PARAMS()
        params.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_SEARCH_PARAMS)
        params.fReturnAuthenticated = True
        params.fReturnRemembered = True
        params.fReturnUnknown = False
        params.fReturnConnected = True
        params.fIssueInquiry = False
        params.cTimeoutMultiplier = 0
        params.hRadio = None

        info = _BLUETOOTH_DEVICE_INFO()
        info.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_INFO)

        handle = bth.BluetoothFindFirstDevice(ctypes.byref(params), ctypes.byref(info))
        if handle:
            try:
                while True:
                    name = (info.szName or "").strip()
                    if name:
                        devices.append(
                            {
                                "name": name,
                                "connected": bool(info.fConnected),
                                "paired": bool(info.fRemembered or info.fAuthenticated),
                                "kind": _classify_bt_device(info.ulClassofDevice),
                            }
                        )
                    info = _BLUETOOTH_DEVICE_INFO()
                    info.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_INFO)
                    if not bth.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                        break
            finally:
                bth.BluetoothFindDeviceClose(handle)
    except Exception:
        pass

    devices.sort(key=lambda d: (not d["connected"], d["name"].lower()))
    return devices


def get_bluetooth_status() -> dict[str, Any]:
    """Return Bluetooth radio state and paired/connected devices."""
    available = False
    enabled = False
    try:
        from winrt.windows.devices.radios import Radio, RadioKind, RadioState

        async def _check():
            radios = await Radio.get_radios_async()
            for r in radios:
                if r.kind == RadioKind.BLUETOOTH:
                    return True, (r.state == RadioState.ON)
            return False, False

        available, enabled = _run_async(_check())
    except Exception:
        pass

    devices = _enum_bluetooth_devices() if (enabled or not available) else []
    if devices and not available:
        available = True
        enabled = True
    connected = [d for d in devices if d["connected"]]
    return {
        "available": available,
        "enabled": enabled,
        "devices": devices,
        "connected": connected,
    }


def set_bluetooth_enabled(enable: bool) -> bool:
    """Toggle Windows Bluetooth radio ON or OFF natively via WinRT."""
    try:
        from winrt.windows.devices.radios import Radio, RadioKind, RadioState

        async def _toggle():
            radios = await Radio.get_radios_async()
            for r in radios:
                if r.kind == RadioKind.BLUETOOTH:
                    target = RadioState.ON if enable else RadioState.OFF
                    await r.set_state_async(target)
                    return True
            return False

        return bool(_run_async(_toggle()))
    except Exception:
        return False


# --- Active Audio Tabs & Apps Detection (pycaw + SMTC + Browser Window Titles) ---

BROWSER_EXES = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}


def _clean_browser_tab_title(title: str) -> str:
    for suffix in (
        " - Google Chrome",
        " - Microsoft\u200b Edge",
        " - Microsoft Edge",
        " — Mozilla Firefox",
        " - Mozilla Firefox",
        " - Brave",
        " - Opera",
    ):
        if title.endswith(suffix):
            return title[: -len(suffix)].strip()
    return title.strip()


def get_active_audio_sources(smtc_info: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    """Return apps and browser tabs currently playing sound on Windows."""
    from app.win32_utils import FRIENDLY_APP_NAMES, list_open_windows

    sources: list[dict[str, Any]] = []
    smtc_sessions = (smtc_info or {}).get("sessions", [])
    open_wins = list_open_windows(os.getpid())

    try:
        import comtypes
        from pycaw.pycaw import AudioUtilities

        try:
            comtypes.CoInitialize()
        except Exception:
            pass

        seen_keys: set[str] = set()
        for sess in AudioUtilities.GetAllSessions():
            if not sess.Process:
                continue
            try:
                exe = sess.Process.name()
                exe_low = exe.lower()
                state = int(sess.State)  # 1 = Active, 0 = Inactive
            except Exception:
                continue

            if state != 1:
                continue

            friendly = FRIENDLY_APP_NAMES.get(exe_low, Path(exe).stem.capitalize())

            # Volume & mute of this session
            vol_pct = 100
            muted = False
            try:
                sv = sess.SimpleAudioVolume
                if sv:
                    vol_pct = int(round(sv.GetMasterVolume() * 100))
                    muted = bool(sv.GetMute())
            except Exception:
                pass

            # Try matching exact SMTC media tab/track for this app
            tab_title = ""
            for ms in smtc_sessions:
                if friendly.lower() in ms["app"].lower() or exe_low.replace(".exe", "") in ms["raw_app"]:
                    if ms["title"]:
                        tab_title = (
                            f'{ms["title"]} — {ms["artist"]}'
                            if ms["artist"]
                            else ms["title"]
                        )
                        break

            # Fallback for browsers: grab top-level browser tab window title
            if not tab_title and exe_low in BROWSER_EXES:
                for w in open_wins:
                    if w["exe_name"].lower() == exe_low and w["title"]:
                        tab_title = _clean_browser_tab_title(w["title"])
                        break
            elif not tab_title:
                for w in open_wins:
                    if w["exe_name"].lower() == exe_low and w["title"]:
                        tab_title = w["title"]
                        break

            dedup = f"{friendly}|{tab_title}"
            if dedup in seen_keys:
                continue
            seen_keys.add(dedup)

            sources.append(
                {
                    "app": friendly,
                    "tab_title": tab_title or friendly,
                    "is_browser": exe_low in BROWSER_EXES,
                    "volume_pct": vol_pct,
                    "muted": muted,
                }
            )
    except Exception:
        pass

    # If SMTC reports something playing that pycaw missed (e.g. sandboxed UWP app)
    if not sources and smtc_info and smtc_info.get("active") and smtc_info.get("is_playing"):
        title = smtc_info["title"]
        artist = smtc_info.get("artist", "")
        sources.append(
            {
                "app": smtc_info.get("app") or "Media",
                "tab_title": f"{title} — {artist}" if artist else title,
                "is_browser": smtc_info.get("app") in ("Chrome", "Edge", "Firefox", "Brave"),
                "volume_pct": 100,
                "muted": False,
            }
        )

    return sources

