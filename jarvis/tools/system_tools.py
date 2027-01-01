"""Cross-platform system control tools (apps, websites, volume, screenshots, stats, power)."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jarvis.config import Settings
from jarvis.tools.registry import ToolDefinition, ToolRegistry

try:
    import psutil
except ImportError:  # pragma: no cover - optional fallback
    psutil = None

WEBSITE_SHORTCUTS: dict[str, str] = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "spotify": "https://open.spotify.com",
    "reddit": "https://www.reddit.com",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "linkedin": "https://www.linkedin.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "netflix": "https://www.netflix.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "calendar": "https://calendar.google.com",
    "whatsapp": "https://web.whatsapp.com",
}

APP_ALIASES: dict[str, dict[str, list[str]]] = {
    "chrome": {
        "Windows": ["chrome"],
        "Darwin": ["Google Chrome"],
        "Linux": ["google-chrome", "chromium", "chromium-browser"],
    },
    "google chrome": {
        "Windows": ["chrome"],
        "Darwin": ["Google Chrome"],
        "Linux": ["google-chrome", "chromium", "chromium-browser"],
    },
    "firefox": {
        "Windows": ["firefox"],
        "Darwin": ["Firefox"],
        "Linux": ["firefox"],
    },
    "edge": {
        "Windows": ["msedge"],
        "Darwin": ["Microsoft Edge"],
        "Linux": ["microsoft-edge"],
    },
    "vscode": {
        "Windows": ["code"],
        "Darwin": ["Visual Studio Code"],
        "Linux": ["code"],
    },
    "vs code": {
        "Windows": ["code"],
        "Darwin": ["Visual Studio Code"],
        "Linux": ["code"],
    },
    "code": {
        "Windows": ["code"],
        "Darwin": ["Visual Studio Code"],
        "Linux": ["code"],
    },
    "terminal": {
        "Windows": ["wt", "cmd"],
        "Darwin": ["Terminal"],
        "Linux": ["gnome-terminal", "konsole", "xfce4-terminal", "xterm"],
    },
    "notepad": {
        "Windows": ["notepad"],
        "Darwin": ["TextEdit"],
        "Linux": ["gedit", "kate", "nano"],
    },
    "calculator": {
        "Windows": ["calc"],
        "Darwin": ["Calculator"],
        "Linux": ["gnome-calculator", "kcalc", "xcalc"],
    },
    "calc": {
        "Windows": ["calc"],
        "Darwin": ["Calculator"],
        "Linux": ["gnome-calculator", "kcalc", "xcalc"],
    },
    "spotify": {
        "Windows": ["spotify"],
        "Darwin": ["Spotify"],
        "Linux": ["spotify"],
    },
    "files": {
        "Windows": ["explorer"],
        "Darwin": ["Finder"],
        "Linux": ["nautilus", "dolphin", "thunar", "xdg-open"],
    },
    "explorer": {
        "Windows": ["explorer"],
        "Darwin": ["Finder"],
        "Linux": ["nautilus", "dolphin", "xdg-open"],
    },
    "finder": {
        "Windows": ["explorer"],
        "Darwin": ["Finder"],
        "Linux": ["nautilus", "xdg-open"],
    },
    "slack": {
        "Windows": ["slack"],
        "Darwin": ["Slack"],
        "Linux": ["slack"],
    },
    "discord": {
        "Windows": ["discord"],
        "Darwin": ["Discord"],
        "Linux": ["discord"],
    },
    "notes": {
        "Windows": ["notepad"],
        "Darwin": ["Notes"],
        "Linux": ["gedit", "kate"],
    },
}


def normalize_url(target: str) -> str | None:
    raw = target.strip()
    if not raw:
        return None
    lower = raw.lower()
    if lower in WEBSITE_SHORTCUTS:
        return WEBSITE_SHORTCUTS[lower]
    if not raw.startswith(("http://", "https://")):
        if "." in raw and " " not in raw:
            raw = f"https://{raw}"
        else:
            return None
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return raw


def _run_quiet(cmd: list[str], timeout: int = 8) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        output = (proc.stdout or proc.stderr or "").strip()
        return proc.returncode == 0, output
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return False, str(exc)


def _open_website(url_or_name: str) -> dict[str, Any]:
    url = normalize_url(url_or_name)
    if not url:
        return {
            "ok": False,
            "summary": f"I couldn't recognize '{url_or_name}' as a valid website URL.",
        }
    opened = webbrowser.open(url)
    return {
        "ok": True,
        "summary": f"Opening {url_or_name} in your browser.",
        "data": {"url": url, "browser_opened": opened},
    }


def _open_application(app_name: str) -> dict[str, Any]:
    key = app_name.strip().lower()
    if not key:
        return {"ok": False, "summary": "Please tell me which application to open."}

    # Check if user asked for a well-known web app when desktop app isn't present
    system = platform.system()
    candidates = APP_ALIASES.get(key, {}).get(system, [app_name.strip()])

    if system == "Darwin":
        for candidate in candidates:
            ok, err = _run_quiet(["open", "-a", candidate])
            if ok:
                return {"ok": True, "summary": f"Opened {candidate}.", "data": {"app": candidate}}
        return {"ok": False, "summary": f"I couldn't open {app_name} on macOS: {err}"}

    if system == "Windows":
        for candidate in candidates:
            try:
                if shutil.which(candidate):
                    subprocess.Popen([candidate], shell=False)
                else:
                    os.startfile(candidate)  # type: ignore[attr-defined]
                return {"ok": True, "summary": f"Opened {candidate}.", "data": {"app": candidate}}
            except OSError:
                continue
        return {"ok": False, "summary": f"I couldn't find the application '{app_name}' on Windows."}

    # Linux
    for candidate in candidates:
        path = shutil.which(candidate)
        if path:
            args = [path, str(Path.home())] if candidate == "xdg-open" else [path]
            try:
                subprocess.Popen(
                    args,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return {"ok": True, "summary": f"Opened {app_name}.", "data": {"app": candidate}}
            except OSError as exc:
                return {"ok": False, "summary": f"Failed to launch {candidate}: {exc}"}

    return {
        "ok": False,
        "summary": f"I couldn't find '{app_name}' installed on this Linux system.",
    }


def _set_volume(level_or_action: str) -> dict[str, Any]:
    raw = str(level_or_action).strip().lower()
    system = platform.system()

    numeric: int | None = None
    digits = "".join(ch for ch in raw if ch.isdigit())
    if digits and raw not in {"up", "down", "mute", "unmute"}:
        numeric = max(0, min(100, int(digits)))

    if system == "Darwin":
        if raw == "mute":
            ok, err = _run_quiet(["osascript", "-e", "set volume with output muted"])
            msg = "Muted system volume."
        elif raw == "unmute":
            ok, err = _run_quiet(["osascript", "-e", "set volume without output muted"])
            msg = "Unmuted system volume."
        elif raw == "up":
            ok, err = _run_quiet(
                ["osascript", "-e", "set volume output volume ((output volume of (get volume settings)) + 10)"]
            )
            msg = "Turned the volume up."
        elif raw == "down":
            ok, err = _run_quiet(
                ["osascript", "-e", "set volume output volume ((output volume of (get volume settings)) - 10)"]
            )
            msg = "Turned the volume down."
        elif numeric is not None:
            ok, err = _run_quiet(["osascript", "-e", f"set volume output volume {numeric}"])
            msg = f"Set volume to {numeric}%."
        else:
            return {"ok": False, "summary": "Please specify a volume level (0–100), up, down, mute, or unmute."}
        return {"ok": ok, "summary": msg if ok else f"Could not adjust volume: {err}"}

    if system == "Linux":
        if shutil.which("pactl"):
            if raw == "mute":
                ok, err = _run_quiet(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1"])
                msg = "Muted system volume."
            elif raw == "unmute":
                ok, err = _run_quiet(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
                msg = "Unmuted system volume."
            elif raw == "up":
                ok, err = _run_quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"])
                msg = "Turned the volume up."
            elif raw == "down":
                ok, err = _run_quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"])
                msg = "Turned the volume down."
            elif numeric is not None:
                ok, err = _run_quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{numeric}%"])
                msg = f"Set volume to {numeric}%."
            else:
                return {"ok": False, "summary": "Please specify a volume level (0–100), up, down, mute, or unmute."}
            return {"ok": ok, "summary": msg if ok else f"Could not adjust volume: {err}"}

        if shutil.which("amixer"):
            if raw == "mute":
                ok, err = _run_quiet(["amixer", "-q", "sset", "Master", "mute"])
                msg = "Muted system volume."
            elif raw == "unmute":
                ok, err = _run_quiet(["amixer", "-q", "sset", "Master", "unmute"])
                msg = "Unmuted system volume."
            elif raw == "up":
                ok, err = _run_quiet(["amixer", "-q", "sset", "Master", "10%+"])
                msg = "Turned the volume up."
            elif raw == "down":
                ok, err = _run_quiet(["amixer", "-q", "sset", "Master", "10%-"])
                msg = "Turned the volume down."
            elif numeric is not None:
                ok, err = _run_quiet(["amixer", "-q", "sset", "Master", f"{numeric}%"])
                msg = f"Set volume to {numeric}%."
            else:
                return {"ok": False, "summary": "Please specify a volume level (0–100), up, down, mute, or unmute."}
            return {"ok": ok, "summary": msg if ok else f"Could not adjust volume: {err}"}

        return {
            "ok": False,
            "summary": "No audio control utility (pactl or amixer) was found on this system.",
        }

    if system == "Windows":
        if raw in {"mute", "unmute"}:
            key_code = 173
            ok, err = _run_quiet(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"(New-Object -ComObject WScript.Shell).SendKeys([char]{key_code})",
                ]
            )
            return {
                "ok": ok,
                "summary": "Toggled mute on Windows." if ok else f"Could not toggle mute: {err}",
            }
        if raw == "up":
            ok, err = _run_quiet(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "1..5 | ForEach-Object { (New-Object -ComObject WScript.Shell).SendKeys([char]175) }",
                ]
            )
            return {"ok": ok, "summary": "Turned the volume up." if ok else f"Could not adjust volume: {err}"}
        if raw == "down":
            ok, err = _run_quiet(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "1..5 | ForEach-Object { (New-Object -ComObject WScript.Shell).SendKeys([char]174) }",
                ]
            )
            return {"ok": ok, "summary": "Turned the volume down." if ok else f"Could not adjust volume: {err}"}
        return {
            "ok": False,
            "summary": "On Windows, try 'volume up', 'volume down', or 'mute' (or install pycaw for exact percentages).",
        }

    return {"ok": False, "summary": f"Volume control is not supported on {system}."}


def _take_screenshot(settings: Settings, filename: str = "") -> dict[str, Any]:
    settings.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = "".join(ch for ch in Path(filename).name if ch.isalnum() or ch in "._-") if filename else f"jarvis_{stamp}.png"
    if not safe_name.lower().endswith(".png"):
        safe_name = f"{safe_name}.png"
    out_path = settings.screenshot_dir / safe_name

    # Try Pillow ImageGrab first
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab()
        img.save(out_path)
        return {
            "ok": True,
            "summary": f"Saved a screenshot to {out_path.name}.",
            "data": {"path": str(out_path)},
        }
    except Exception:  # noqa: BLE001
        pass

    system = platform.system()
    if system == "Darwin":
        ok, err = _run_quiet(["screencapture", "-x", str(out_path)])
        if ok:
            return {"ok": True, "summary": f"Saved a screenshot to {out_path.name}.", "data": {"path": str(out_path)}}
        return {"ok": False, "summary": f"Screenshot failed: {err}"}

    if system == "Linux":
        for cmd in (
            ["gnome-screenshot", "-f", str(out_path)],
            ["scrot", str(out_path)],
            ["import", "-window", "root", str(out_path)],
        ):
            if shutil.which(cmd[0]):
                ok, err = _run_quiet(cmd)
                if ok:
                    return {
                        "ok": True,
                        "summary": f"Saved a screenshot to {out_path.name}.",
                        "data": {"path": str(out_path)},
                    }
        return {
            "ok": False,
            "summary": "No display screenshot tool available right now (headless environment or missing scrot/gnome-screenshot).",
        }

    return {"ok": False, "summary": "Screenshot capture requires Pillow or a desktop display session."}


def _get_system_stats() -> dict[str, Any]:
    info: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "hostname": socket.gethostname(),
    }

    if psutil is not None:
        cpu = psutil.cpu_percent(interval=0.15)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        uptime_secs = max(0, int(time.time() - psutil.boot_time()))
        hours, rem = divmod(uptime_secs, 3600)
        mins = rem // 60
        info.update(
            {
                "cpu_percent": round(cpu, 1),
                "memory_percent": round(mem.percent, 1),
                "memory_used_gb": round(mem.used / (1024**3), 1),
                "memory_total_gb": round(mem.total / (1024**3), 1),
                "disk_percent": round(disk.percent, 1),
                "disk_free_gb": round(disk.free / (1024**3), 1),
                "uptime": f"{hours}h {mins}m",
            }
        )
        battery = None
        try:
            battery = psutil.sensors_battery()
        except Exception:  # noqa: BLE001
            battery = None
        if battery is not None:
            info["battery_percent"] = round(battery.percent, 1)
            info["battery_plugged"] = bool(battery.power_plugged)

        summary = (
            f"CPU is at {info['cpu_percent']}%, memory is at {info['memory_percent']}% "
            f"({info['memory_used_gb']} of {info['memory_total_gb']} GB), "
            f"and disk is {info['disk_percent']}% used with {info['disk_free_gb']} GB free."
        )
        if battery is not None:
            state = "charging" if battery.power_plugged else "on battery"
            summary += f" Battery is at {info['battery_percent']}% ({state})."
    else:
        total, used, free = shutil.disk_usage("/")
        info.update(
            {
                "disk_percent": round((used / total) * 100, 1),
                "disk_free_gb": round(free / (1024**3), 1),
            }
        )
        summary = f"Running {info['os']}. Disk is {info['disk_percent']}% used with {info['disk_free_gb']} GB free."

    return {"ok": True, "summary": summary, "data": info}


def _power_action(action: str) -> dict[str, Any]:
    act = action.strip().lower()
    system = platform.system()

    if act == "lock":
        if system == "Windows":
            ok, err = _run_quiet(["rundll32.exe", "user32.dll,LockWorkStation"])
        elif system == "Darwin":
            ok, err = _run_quiet(["pmset", "displaysleepnow"])
        elif system == "Linux":
            ok, err = _run_quiet(["loginctl", "lock-session"])
            if not ok and shutil.which("xdg-screensaver"):
                ok, err = _run_quiet(["xdg-screensaver", "lock"])
        else:
            return {"ok": False, "summary": f"Lock is not supported on {system}."}
        return {"ok": ok, "summary": "Screen locked." if ok else f"Could not lock screen: {err}"}

    if act == "sleep":
        if system == "Windows":
            ok, err = _run_quiet(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        elif system == "Darwin":
            ok, err = _run_quiet(["pmset", "sleepnow"])
        elif system == "Linux":
            ok, err = _run_quiet(["systemctl", "suspend"])
        else:
            return {"ok": False, "summary": f"Sleep is not supported on {system}."}
        return {"ok": ok, "summary": "Putting the system to sleep." if ok else f"Could not sleep: {err}"}

    return {"ok": False, "summary": "Supported power actions are 'lock' and 'sleep'."}


def register_system_tools(registry: ToolRegistry, settings: Settings) -> None:
    registry.register(
        ToolDefinition(
            name="open_application",
            description="Open a local desktop application such as Chrome, VS Code, Terminal, Calculator, Spotify, Notes, or Files.",
            category="system",
            parameters={
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "Name of the application to open.",
                    }
                },
                "required": ["app_name"],
            },
            handler=_open_application,
        )
    )

    registry.register(
        ToolDefinition(
            name="open_website",
            description="Open a website or well-known web shortcut (e.g., youtube, github, gmail, google, chatgpt, spotify, maps) in the default browser.",
            category="system",
            parameters={
                "type": "object",
                "properties": {
                    "url_or_name": {
                        "type": "string",
                        "description": "Shortcut name or full URL to open.",
                    }
                },
                "required": ["url_or_name"],
            },
            handler=_open_website,
        )
    )

    registry.register(
        ToolDefinition(
            name="set_volume",
            description="Adjust system audio volume: pass a percentage (0-100), 'up', 'down', 'mute', or 'unmute'.",
            category="system",
            parameters={
                "type": "object",
                "properties": {
                    "level_or_action": {
                        "type": "string",
                        "description": "Target volume percentage (0-100) or one of: up, down, mute, unmute.",
                    }
                },
                "required": ["level_or_action"],
            },
            handler=_set_volume,
        )
    )

    def _screenshot_handler(filename: str = "") -> dict[str, Any]:
        return _take_screenshot(settings, filename)

    registry.register(
        ToolDefinition(
            name="take_screenshot",
            description="Capture a screenshot of the current screen and save it to Jarvis's screenshots folder.",
            category="system",
            parameters={
                "type": "object",
                "properties": {
                    "filename": {
                        "type": "string",
                        "description": "Optional filename (defaults to timestamped PNG).",
                    }
                },
            },
            handler=_screenshot_handler,
        )
    )

    registry.register(
        ToolDefinition(
            name="get_system_stats",
            description="Check current CPU usage, memory, disk space, battery level, OS info, and uptime.",
            category="system",
            parameters={"type": "object", "properties": {}},
            handler=_get_system_stats,
        )
    )

    registry.register(
        ToolDefinition(
            name="power_action",
            description="Lock the screen or put the computer to sleep (asks for user confirmation first).",
            category="system",
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["lock", "sleep"],
                        "description": "Whether to lock the screen or sleep the machine.",
                    }
                },
                "required": ["action"],
            },
            handler=_power_action,
            requires_confirmation=True,
            confirmation_message=lambda args: f"Just to confirm, should I {args.get('action', 'lock')} your computer?",
        )
    )
