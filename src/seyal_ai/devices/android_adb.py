"""
Seyal AI Android ADB Phone Control Engine.

Uses local Android Debug Bridge (adb.exe) via safe asyncio.create_subprocess_exec
(NEVER shell=True) with strict argument validation for:
- USB & Wi-Fi ADB device discovery and pairing
- Live phone screen mirroring (PNG -> downscaled JPEG base64)
- Tap, swipe, key events, and safe text input
- Battery, model, Android version, resolution, and foreground app telemetry
- App listing, friendly alias launch, URL opening, and file push/pull
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from seyal_ai.utils.logging import get_logger

log = get_logger("devices.android_adb")

_SERIAL_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,128}$")
_PKG_RE = re.compile(r"^[A-Za-z0-9._]{2,128}$")
_CONTROL_RE = re.compile(r"[\r\n\x00-\x1f]")

APP_ALIASES: dict[str, str] = {
    "youtube": "com.google.android.youtube",
    "whatsapp": "com.whatsapp",
    "chrome": "com.android.chrome",
    "camera": "com.android.camera",
    "settings": "com.android.settings",
    "phone": "com.google.android.dialer",
    "dialer": "com.google.android.dialer",
    "messages": "com.google.android.apps.messaging",
    "maps": "com.google.android.apps.maps",
    "spotify": "com.spotify.music",
    "instagram": "com.instagram.android",
    "gmail": "com.google.android.gm",
    "clock": "com.google.android.deskclock",
    "calculator": "com.google.android.calculator",
}

KEYCODE_MAP: dict[str, str] = {
    "home": "KEYCODE_HOME",
    "back": "KEYCODE_BACK",
    "recents": "KEYCODE_APP_SWITCH",
    "app_switch": "KEYCODE_APP_SWITCH",
    "power": "KEYCODE_POWER",
    "wake": "KEYCODE_WAKEUP",
    "sleep": "KEYCODE_SLEEP",
    "volume_up": "KEYCODE_VOLUME_UP",
    "volume_down": "KEYCODE_VOLUME_DOWN",
    "mute": "KEYCODE_VOLUME_MUTE",
    "enter": "KEYCODE_ENTER",
    "play_pause": "KEYCODE_MEDIA_PLAY_PAUSE",
    "camera": "KEYCODE_CAMERA",
    "screenshot": "KEYCODE_SYSRQ",
    "tab": "KEYCODE_TAB",
    "del": "KEYCODE_DEL",
}


def find_adb_executable() -> str | None:
    """Locate adb.exe from settings, PATH, Android SDK env vars, or standard Windows paths."""
    try:
        from seyal_ai.core.config import get_settings

        cfg_path = getattr(getattr(get_settings(), "android_agent", None), "adb_path", "") or ""
        if cfg_path and os.path.isabs(cfg_path) and Path(cfg_path).is_file():
            return cfg_path
    except Exception:
        pass

    which_adb = shutil.which("adb")
    if which_adb:
        return which_adb

    candidates: list[Path] = []
    for env_key in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(env_key, "").strip()
        if root:
            candidates.append(Path(root) / "platform-tools" / "adb.exe")

    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        candidates.append(Path(local_app) / "Android" / "Sdk" / "platform-tools" / "adb.exe")
    candidates.extend(
        [
            Path("C:/platform-tools/adb.exe"),
            Path.home() / ".seyal_ai" / "tools" / "platform-tools" / "adb.exe",
        ]
    )

    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _validate_serial(serial: str) -> str:
    clean = (serial or "").strip()
    if not _SERIAL_RE.fullmatch(clean):
        raise ValueError(f"Invalid ADB device serial: '{serial}'")
    return clean


def _validate_host(host: str) -> str:
    clean = (host or "").strip()
    if not _HOST_RE.fullmatch(clean) or clean.startswith("-") or ".." in clean:
        raise ValueError(f"Invalid host/IP address: '{host}'")
    return clean


def _validate_package(pkg: str) -> str:
    clean = (pkg or "").strip()
    if not _PKG_RE.fullmatch(clean):
        raise ValueError(f"Invalid Android package name: '{pkg}'")
    return clean


def _validate_url(url: str) -> str:
    clean = (url or "").strip()
    if not clean.startswith(("http://", "https://", "tel:")):
        raise ValueError("URL must start with http://, https://, or tel:")
    if any(ch.isspace() for ch in clean) or _CONTROL_RE.search(clean):
        raise ValueError("URL contains invalid whitespace or control characters.")
    return clean


def _escape_android_input_text(text: str) -> str:
    """Safely escape text for `adb shell input text`."""
    if _CONTROL_RE.search(text):
        raise ValueError("Input text cannot contain newline or control characters.")
    # Escape characters interpreted by Android's /system/bin/sh
    escaped_chars: list[str] = []
    special = set("\\\"'`$&|;<>(){}[]*?~!#")
    for ch in text:
        if ch == " ":
            escaped_chars.append("%s")
        elif ch in special:
            escaped_chars.append(f"\\{ch}")
        else:
            escaped_chars.append(ch)
    return "".join(escaped_chars)


@dataclass
class AndroidDeviceInfo:
    serial: str
    state: str  # device | offline | unauthorized | ...
    model: str = ""
    product: str = ""
    device: str = ""
    transport_id: str = ""
    is_wifi: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "serial": self.serial,
            "state": self.state,
            "model": self.model,
            "product": self.product,
            "device": self.device,
            "transport_id": self.transport_id,
            "is_wifi": self.is_wifi,
        }


def parse_adb_devices_output(stdout: str) -> list[AndroidDeviceInfo]:
    """Parse `adb devices -l` text output into structured AndroidDeviceInfo objects."""
    devices: list[AndroidDeviceInfo] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        meta: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                k, v = token.split(":", 1)
                meta[k] = v
        devices.append(
            AndroidDeviceInfo(
                serial=serial,
                state=state,
                model=meta.get("model", "").replace("_", " "),
                product=meta.get("product", ""),
                device=meta.get("device", ""),
                transport_id=meta.get("transport_id", ""),
                is_wifi=":" in serial,
            )
        )
    return devices


def parse_battery_output(stdout: str) -> dict[str, Any]:
    """Parse `adb shell dumpsys battery` output."""
    info: dict[str, Any] = {
        "level": None,
        "status": "unknown",
        "plugged": "none",
        "temperature_c": None,
        "is_charging": False,
    }
    status_map = {
        "1": "unknown",
        "2": "charging",
        "3": "discharging",
        "4": "not_charging",
        "5": "full",
    }
    ac = usb = wireless = False
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if ":" not in line:
            continue
        key, val = (p.strip() for p in line.split(":", 1))
        low_k = key.lower()
        if low_k == "level" and val.isdigit():
            info["level"] = int(val)
        elif low_k == "status":
            info["status"] = status_map.get(val, val)
            info["is_charging"] = val in ("2", "5")
        elif low_k == "temperature" and val.isdigit():
            info["temperature_c"] = round(int(val) / 10.0, 1)
        elif low_k == "ac powered":
            ac = val.lower() == "true"
        elif low_k == "usb powered":
            usb = val.lower() == "true"
        elif low_k == "wireless powered":
            wireless = val.lower() == "true"

    sources = [name for name, flag in (("AC", ac), ("USB", usb), ("Wireless", wireless)) if flag]
    if sources:
        info["plugged"] = ", ".join(sources)
        info["is_charging"] = True
    return info


class AndroidADBController:
    """Async controller wrapping local adb.exe safely without shell invocation."""

    def __init__(self, pull_dir: str | Path | None = None) -> None:
        self.pull_dir = (
            Path(pull_dir)
            if pull_dir is not None
            else Path.home() / "Documents" / "Seyal_AI_Phone"
        )
        self.pull_dir.mkdir(parents=True, exist_ok=True)
        self._cached_version: str | None = None

    def get_adb_path(self) -> str | None:
        return find_adb_executable()

    async def _run_adb(
        self,
        args: list[str],
        *,
        serial: str | None = None,
        timeout: float = 12.0,
        binary: bool = False,
    ) -> tuple[int, bytes | str, str]:
        adb_exe = self.get_adb_path()
        if not adb_exe:
            raise RuntimeError("ADB executable not found on this laptop.")

        cmd: list[str] = [adb_exe]
        if serial:
            cmd.extend(["-s", _validate_serial(serial)])
        cmd.extend(args)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except TimeoutError:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
            raise RuntimeError(f"ADB command timed out after {timeout:.0f}s.") from None

        err_str = stderr_b.decode("utf-8", errors="replace").strip()
        if binary:
            return int(proc.returncode or 0), stdout_b, err_str
        return int(proc.returncode or 0), stdout_b.decode("utf-8", errors="replace"), err_str

    async def get_status(self) -> dict[str, Any]:
        adb_exe = self.get_adb_path()
        if not adb_exe:
            return {
                "adb_installed": False,
                "adb_path": None,
                "adb_version": "",
                "devices": [],
                "online_count": 0,
                "pull_dir": str(self.pull_dir),
            }

        if self._cached_version is None:
            try:
                rc, out, _ = await self._run_adb(["version"], timeout=6.0)
                if rc == 0 and isinstance(out, str):
                    self._cached_version = out.splitlines()[0].strip() if out.strip() else "unknown"
            except Exception:
                self._cached_version = ""

        devices: list[AndroidDeviceInfo] = []
        try:
            devices = await self.list_devices()
        except Exception as exc:
            log.debug("ADB list_devices notice: %s", exc)

        online_count = sum(1 for d in devices if d.state == "device")
        return {
            "adb_installed": True,
            "adb_path": adb_exe,
            "adb_version": self._cached_version or "",
            "devices": [d.to_dict() for d in devices],
            "online_count": online_count,
            "pull_dir": str(self.pull_dir),
        }

    async def list_devices(self) -> list[AndroidDeviceInfo]:
        rc, out, err = await self._run_adb(["devices", "-l"], timeout=12.0)
        if rc != 0:
            raise RuntimeError(err or "Failed to list ADB devices.")
        return parse_adb_devices_output(str(out))

    async def _resolve_serial(self, serial: str | None) -> str:
        if serial and serial.strip():
            return _validate_serial(serial)
        devices = await self.list_devices()
        online = [d for d in devices if d.state == "device"]
        if not online:
            raise RuntimeError(
                "No authorized Android device connected. Enable USB Debugging and connect via USB or Wi-Fi ADB."
            )
        return online[0].serial

    async def connect_wifi(self, host: str, port: int = 5555) -> dict[str, Any]:
        clean_host = _validate_host(host)
        safe_port = max(1, min(65535, int(port)))
        target = f"{clean_host}:{safe_port}"
        rc, out, err = await self._run_adb(["connect", target], timeout=12.0)
        msg = (str(out).strip() or err).strip()
        ok = rc == 0 and ("connected to" in msg.lower() or "already connected" in msg.lower())
        return {"success": ok, "target": target, "message": msg}

    async def disconnect_wifi(self, target: str | None = None) -> dict[str, Any]:
        args = ["disconnect"]
        if target and target.strip():
            args.append(_validate_serial(target))
        rc, out, err = await self._run_adb(args, timeout=8.0)
        return {"success": rc == 0, "message": (str(out).strip() or err).strip()}

    async def enable_tcpip(self, serial: str | None = None, port: int = 5555) -> dict[str, Any]:
        dev = await self._resolve_serial(serial)
        safe_port = max(1, min(65535, int(port)))
        rc, out, err = await self._run_adb(["tcpip", str(safe_port)], serial=dev, timeout=10.0)
        if rc != 0:
            return {"success": False, "serial": dev, "message": err or str(out).strip()}

        phone_ip = ""
        try:
            ip_rc, ip_out, _ = await self._run_adb(
                ["shell", "ip", "-f", "inet", "addr", "show", "wlan0"], serial=dev, timeout=6.0
            )
            if ip_rc == 0:
                m = re.search(r"inet\s+(\d+\.\d+\.\d+\.\d+)", str(ip_out))
                if m:
                    phone_ip = m.group(1)
        except Exception:
            pass

        return {
            "success": True,
            "serial": dev,
            "port": safe_port,
            "phone_ip": phone_ip,
            "message": str(out).strip() or f"TCP/IP enabled on port {safe_port}.",
        }

    async def get_telemetry(self, serial: str | None = None) -> dict[str, Any]:
        dev = await self._resolve_serial(serial)
        _, model_out, _ = await self._run_adb(
            ["shell", "getprop", "ro.product.model"], serial=dev, timeout=6.0
        )
        _, ver_out, _ = await self._run_adb(
            ["shell", "getprop", "ro.build.version.release"], serial=dev, timeout=6.0
        )
        _, bat_out, _ = await self._run_adb(
            ["shell", "dumpsys", "battery"], serial=dev, timeout=8.0
        )
        _, size_out, _ = await self._run_adb(
            ["shell", "wm", "size"], serial=dev, timeout=6.0
        )
        _, win_out, _ = await self._run_adb(
            ["shell", "dumpsys", "window"], serial=dev, timeout=8.0
        )

        width = height = 0
        size_m = re.search(r"(\d+)x(\d+)", str(size_out))
        if size_m:
            width, height = int(size_m.group(1)), int(size_m.group(2))

        fg_app = ""
        fg_m = re.search(r"mCurrentFocus=Window\{[^\}]*\s([^\s\}]+)\}", str(win_out))
        if fg_m:
            fg_app = fg_m.group(1)

        return {
            "serial": dev,
            "model": str(model_out).strip(),
            "android_version": str(ver_out).strip(),
            "battery": parse_battery_output(str(bat_out)),
            "screen_width": width,
            "screen_height": height,
            "foreground_app": fg_app,
        }

    async def capture_screen_base64(
        self, serial: str | None = None, max_height: int = 960
    ) -> dict[str, Any]:
        dev = await self._resolve_serial(serial)
        rc, raw_png, err = await self._run_adb(
            ["exec-out", "screencap", "-p"], serial=dev, timeout=15.0, binary=True
        )
        if rc != 0 or not isinstance(raw_png, (bytes, bytearray)) or not raw_png:
            raise RuntimeError(err or "Failed to capture Android screen.")

        img = Image.open(io.BytesIO(bytes(raw_png))).convert("RGB")
        orig_w, orig_h = img.size
        if orig_h > max_height:
            scale = max_height / float(orig_h)
            img = img.resize((max(1, int(orig_w * scale)), max_height), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=76)
        return {
            "serial": dev,
            "mime": "image/jpeg",
            "image_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
            "width": img.width,
            "height": img.height,
            "original_width": orig_w,
            "original_height": orig_h,
        }

    async def tap(self, x: int, y: int, serial: str | None = None) -> dict[str, Any]:
        dev = await self._resolve_serial(serial)
        sx, sy = max(0, int(x)), max(0, int(y))
        rc, _, err = await self._run_adb(
            ["shell", "input", "tap", str(sx), str(sy)], serial=dev, timeout=8.0
        )
        if rc != 0:
            raise RuntimeError(err or "Tap failed.")
        return {"success": True, "serial": dev, "x": sx, "y": sy}

    async def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 300,
        serial: str | None = None,
    ) -> dict[str, Any]:
        dev = await self._resolve_serial(serial)
        dur = max(50, min(5000, int(duration_ms)))
        rc, _, err = await self._run_adb(
            [
                "shell",
                "input",
                "swipe",
                str(max(0, int(x1))),
                str(max(0, int(y1))),
                str(max(0, int(x2))),
                str(max(0, int(y2))),
                str(dur),
            ],
            serial=dev,
            timeout=10.0,
        )
        if rc != 0:
            raise RuntimeError(err or "Swipe failed.")
        return {"success": True, "serial": dev}

    async def input_text(
        self, text: str, press_enter: bool = False, serial: str | None = None
    ) -> dict[str, Any]:
        if not text:
            raise ValueError("Text cannot be empty.")
        dev = await self._resolve_serial(serial)
        escaped = _escape_android_input_text(text)
        rc, _, err = await self._run_adb(
            ["shell", "input", "text", escaped], serial=dev, timeout=10.0
        )
        if rc != 0:
            raise RuntimeError(err or "Text input failed.")
        if press_enter:
            await self._run_adb(["shell", "input", "keyevent", "KEYCODE_ENTER"], serial=dev, timeout=6.0)
        return {"success": True, "serial": dev, "length": len(text)}

    async def press_key(self, key: str, serial: str | None = None) -> dict[str, Any]:
        raw = (key or "").strip().lower()
        if raw in KEYCODE_MAP:
            code = KEYCODE_MAP[raw]
        elif raw.startswith("keycode_") and raw.replace("_", "").isalnum():
            code = raw.upper()
        elif raw.isdigit() and 0 <= int(raw) <= 300:
            code = raw
        else:
            raise ValueError(f"Unsupported key '{key}'.")
        dev = await self._resolve_serial(serial)
        rc, _, err = await self._run_adb(
            ["shell", "input", "keyevent", code], serial=dev, timeout=8.0
        )
        if rc != 0:
            raise RuntimeError(err or "Key event failed.")
        return {"success": True, "serial": dev, "key": code}

    async def list_packages(
        self, serial: str | None = None, third_party_only: bool = True
    ) -> list[str]:
        dev = await self._resolve_serial(serial)
        args = ["shell", "pm", "list", "packages"]
        if third_party_only:
            args.append("-3")
        rc, out, err = await self._run_adb(args, serial=dev, timeout=12.0)
        if rc != 0:
            raise RuntimeError(err or "Failed to list packages.")
        pkgs = [
            line.replace("package:", "", 1).strip()
            for line in str(out).splitlines()
            if line.startswith("package:")
        ]
        pkgs.sort()
        return pkgs

    async def launch_app(self, app: str, serial: str | None = None) -> dict[str, Any]:
        clean = (app or "").strip().lower()
        pkg = APP_ALIASES.get(clean, app.strip())
        pkg = _validate_package(pkg)
        dev = await self._resolve_serial(serial)
        rc, out, err = await self._run_adb(
            ["shell", "monkey", "-p", pkg, "-c", "android.intent.category.LAUNCHER", "1"],
            serial=dev,
            timeout=10.0,
        )
        if rc != 0:
            raise RuntimeError(err or str(out).strip() or f"Failed to launch '{pkg}'.")
        return {"success": True, "serial": dev, "package": pkg}

    async def open_url(self, url: str, serial: str | None = None) -> dict[str, Any]:
        clean_url = _validate_url(url)
        dev = await self._resolve_serial(serial)
        rc, _, err = await self._run_adb(
            ["shell", "am", "start", "-a", "android.intent.action.VIEW", "-d", clean_url],
            serial=dev,
            timeout=10.0,
        )
        if rc != 0:
            raise RuntimeError(err or "Failed to open URL on phone.")
        return {"success": True, "serial": dev, "url": clean_url}

    async def push_file(
        self, local_path: str, remote_dir: str = "/sdcard/Download/", serial: str | None = None
    ) -> dict[str, Any]:
        src = Path(local_path).expanduser()
        if not src.is_file():
            raise FileNotFoundError(f"Local file not found: {src}")
        target_dir = (remote_dir or "/sdcard/Download/").strip()
        if not target_dir.startswith("/sdcard/"):
            raise ValueError("Remote directory must be under /sdcard/.")
        dev = await self._resolve_serial(serial)
        rc, out, err = await self._run_adb(
            ["push", str(src), target_dir], serial=dev, timeout=30.0
        )
        if rc != 0:
            raise RuntimeError(err or str(out).strip() or "File push failed.")
        return {"success": True, "serial": dev, "remote_dir": target_dir, "filename": src.name}

    async def pull_file(self, remote_path: str, serial: str | None = None) -> dict[str, Any]:
        clean_remote = (remote_path or "").strip()
        if not clean_remote.startswith("/sdcard/") or ".." in clean_remote:
            raise ValueError("Remote path must be a valid path under /sdcard/.")
        dev = await self._resolve_serial(serial)
        self.pull_dir.mkdir(parents=True, exist_ok=True)
        dest = self.pull_dir / Path(clean_remote).name
        rc, out, err = await self._run_adb(
            ["pull", clean_remote, str(dest)], serial=dev, timeout=30.0
        )
        if rc != 0:
            raise RuntimeError(err or str(out).strip() or "File pull failed.")
        return {"success": True, "serial": dev, "local_path": str(dest), "filename": dest.name}


_android_ctrl: AndroidADBController | None = None
_android_lock = threading.Lock()


def get_android_adb_controller() -> AndroidADBController:
    """Return the process-wide shared AndroidADBController instance."""
    global _android_ctrl
    if _android_ctrl is None:
        with _android_lock:
            if _android_ctrl is None:
                _android_ctrl = AndroidADBController()
    return _android_ctrl
