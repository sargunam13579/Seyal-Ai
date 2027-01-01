"""
Seyal AI — Phone Remote Control Web Dashboard & QR Code Pairing Server.

Starts an on-demand LAN web server (0.0.0.0:8765..8775) so the user can scan
a QR code from their phone on the same Wi-Fi and control Seyal AI remotely:
  - Live laptop vitals (CPU, RAM, Disk, Battery, Open Windows)
  - Voice/Text command execution straight into Seyal AI's 71 tools + parallel workers
  - Tactile quick actions (Vol +, Vol -, Mute, Play/Pause, Lock PC, Stop AI)
  - Live laptop screen peek (scaled JPEG)
  - Pending reminders & recent remote commands feed

Strictly 100% self-contained (zero CDN requests, works on offline Wi-Fi) and
protected with rotating URL key + 6-digit PIN + HttpOnly session cookie.
"""

from __future__ import annotations

import asyncio
import base64
import datetime
import io
import secrets
import socket
import time
from collections import deque
from typing import Any

import psutil
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from seyal_ai.utils.logging import get_logger

log = get_logger("services.phone_remote")

REMOTE_COOKIE_NAME = "seyal_remote_key"
DEFAULT_REMOTE_PORT = 8765
MAX_REMOTE_PORT = 8775


def detect_lan_ip() -> str:
    """Detect the laptop's active private LAN IPv4 address."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        try:
            sock.connect(("8.8.8.8", 80))
            ip = str(sock.getsockname()[0])
            if ip and not ip.startswith("127."):
                return ip
        finally:
            sock.close()
    except Exception:
        pass

    try:
        for addrs in psutil.net_if_addrs().values():
            for addr in addrs:
                if addr.family == socket.AF_INET:
                    ip = str(addr.address or "")
                    if ip.startswith(("192.168.", "10.")):
                        return ip
                    if ip.startswith("172."):
                        parts = ip.split(".")
                        if len(parts) == 4 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
                            return ip
    except Exception:
        pass
    return "127.0.0.1"


def _find_free_port(start_port: int = DEFAULT_REMOTE_PORT, end_port: int = MAX_REMOTE_PORT) -> int:
    for port in range(start_port, end_port + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free port available in range {start_port}-{end_port}")


def generate_qr_data_uri(payload: str) -> str:
    """Render a crisp cyan-on-obsidian SVG QR code as a base64 data URI."""
    import segno

    qr = segno.make(payload, error="m")
    buf = io.BytesIO()
    qr.save(buf, kind="svg", scale=6, border=2, dark="#00e5ff", light="#010d14")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def _capture_screen_jpeg_bytes(max_width: int = 1280) -> bytes:
    """Capture the primary display scaled cleanly to JPEG bytes."""
    from PIL import Image, ImageGrab

    img = ImageGrab.grab()
    if img.width > max_width:
        ratio = max_width / float(img.width)
        img = img.resize((max_width, max(1, int(img.height * ratio))), Image.Resampling.LANCZOS)
    if img.mode != "RGB":
        img = img.convert("RGB")
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=72, optimize=True)
    return out.getvalue()


def _render_login_html(error_msg: str = "") -> str:
    err_html = f'<p class="err">{error_msg}</p>' if error_msg else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1" />
<title>Seyal AI · Phone Remote</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:#00060a;color:#e6fbff;font-family:system-ui,-apple-system,sans-serif;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:20px}}
  .card{{width:100%;max-width:340px;background:#010d14;border:1px solid rgba(0,212,255,.35);border-radius:10px;padding:28px 22px;text-align:center;box-shadow:0 0 36px rgba(0,212,255,.15)}}
  h1{{font-size:20px;letter-spacing:.18em;text-transform:uppercase;color:#8ffcff;margin-bottom:6px}}
  .sub{{font-size:12px;color:#7ca8b5;margin-bottom:22px}}
  input{{width:100%;text-align:center;font-size:26px;letter-spacing:.35em;padding:12px;border-radius:8px;border:1px solid rgba(0,212,255,.35);background:#021622;color:#e6fbff;margin-bottom:14px;outline:none}}
  button{{width:100%;padding:12px;border:1px solid #00d4ff;background:rgba(0,212,255,.18);color:#e6fbff;border-radius:8px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;font-size:13px;cursor:pointer}}
  button:active{{transform:scale(.98)}}
  .err{{color:#ff5577;font-size:12px;margin-bottom:10px}}
</style>
</head>
<body>
  <div class="card">
    <h1>Seyal AI</h1>
    <p class="sub">Enter the 6-digit PIN shown on your laptop</p>
    {err_html}
    <form id="f">
      <input id="pin" type="tel" maxlength="6" inputmode="numeric" placeholder="000000" required autofocus />
      <button type="submit">Unlock Remote</button>
    </form>
  </div>
<script>
document.getElementById('f').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const pin = document.getElementById('pin').value.trim();
  const r = await fetch('/remote/auth', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{pin}})
  }});
  if (r.ok) location.href = '/';
  else alert('Invalid PIN — check your laptop screen.');
}});
</script>
</body>
</html>"""


def _render_dashboard_html() -> str:
    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1" />
<title>Seyal AI · Phone Remote</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:#00060a;color:#e6fbff;font-family:system-ui,-apple-system,sans-serif;padding:14px;max-width:520px;margin:0 auto}
  header{display:flex;align-items:center;justify-content:space-between;padding:10px 4px 14px;border-bottom:1px solid rgba(0,212,255,.22);margin-bottom:14px}
  h1{font-size:16px;letter-spacing:.2em;text-transform:uppercase;color:#8ffcff}
  .badge{font-size:10px;letter-spacing:.14em;padding:4px 8px;border-radius:4px;border:1px solid rgba(0,255,136,.45);color:#00ff88;background:rgba(0,255,136,.1);text-transform:uppercase}
  .panel{background:#010d14;border:1px solid rgba(0,212,255,.25);border-radius:8px;padding:12px;margin-bottom:12px}
  .ptitle{font-size:10px;letter-spacing:.18em;color:#00d4ff;text-transform:uppercase;margin-bottom:8px;display:flex;justify-content:space-between;align-items:center}
  .vitals{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;text-align:center}
  .vbox{background:#021520;border:1px solid rgba(0,212,255,.18);border-radius:6px;padding:8px 4px}
  .vval{font-size:16px;font-weight:700;color:#e6fbff}
  .vlbl{font-size:9px;letter-spacing:.14em;color:#7ca8b5;margin-top:2px;text-transform:uppercase}
  .cmdrow{display:flex;gap:8px}
  input[type=text]{flex:1;padding:11px 12px;border-radius:7px;border:1px solid rgba(0,212,255,.3);background:#021520;color:#e6fbff;font-size:14px;outline:none}
  .btn{padding:10px 12px;border-radius:7px;border:1px solid rgba(0,212,255,.4);background:rgba(0,212,255,.14);color:#e6fbff;font-size:11px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;cursor:pointer}
  .btn:active{transform:scale(.97)}
  .btn-em{border-color:rgba(0,255,136,.5);background:rgba(0,255,136,.15);color:#00ff88}
  .btn-red{border-color:rgba(255,51,85,.55);background:rgba(255,51,85,.15);color:#ff6680}
  .quick{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
  #reply{margin-top:8px;font-size:12px;color:#b8eef7;line-height:1.45;min-height:16px}
  #screenImg{width:100%;border-radius:6px;border:1px solid rgba(0,212,255,.25);display:none;margin-top:8px}
  ul{list-style:none;font-size:12px;color:#a8dce6}
  li{padding:5px 0;border-bottom:1px solid rgba(0,212,255,.1)}
  li:last-child{border-bottom:none}
  .muted{color:#6a8e99;font-size:11px}
</style>
</head>
<body>
  <header>
    <div>
      <h1>Seyal AI</h1>
      <div class="muted">Phone Remote Control</div>
    </div>
    <span class="badge" id="conn">LIVE</span>
  </header>

  <section class="panel">
    <div class="ptitle"><span>01 · Laptop Vitals</span><span id="wins">0 WIN</span></div>
    <div class="vitals">
      <div class="vbox"><div class="vval" id="cpu">--</div><div class="vlbl">CPU</div></div>
      <div class="vbox"><div class="vval" id="ram">--</div><div class="vlbl">RAM</div></div>
      <div class="vbox"><div class="vval" id="disk">--</div><div class="vlbl">Disk</div></div>
      <div class="vbox"><div class="vval" id="bat">--</div><div class="vlbl">Batt</div></div>
    </div>
  </section>

  <section class="panel">
    <div class="ptitle"><span>02 · Command Console</span><span id="busy"></span></div>
    <form class="cmdrow" id="cmdForm">
      <input type="text" id="cmdInput" placeholder="Ask Seyal AI anything..." autocomplete="off" />
      <button type="button" class="btn btn-em" id="micBtn">Mic</button>
      <button type="submit" class="btn">Send</button>
    </form>
    <div id="reply" class="muted">Ready for voice or text commands.</div>
  </section>

  <section class="panel">
    <div class="ptitle"><span>03 · Quick Controls</span></div>
    <div class="quick">
      <button class="btn" onclick="quick('vol_up')">Vol +</button>
      <button class="btn" onclick="quick('vol_down')">Vol -</button>
      <button class="btn" onclick="quick('mute')">Mute</button>
      <button class="btn" onclick="quick('play_pause')">Play/Pause</button>
      <button class="btn" onclick="quick('lock')">Lock PC</button>
      <button class="btn btn-red" onclick="quick('stop_ai')">Stop AI</button>
    </div>
  </section>

  <section class="panel">
    <div class="ptitle"><span>04 · Live Screen</span><button class="btn" onclick="refreshScreen()">Capture</button></div>
    <img id="screenImg" alt="Laptop screen preview" />
  </section>

  <section class="panel">
    <div class="ptitle"><span>05 · Reminders &amp; Recent</span></div>
    <ul id="feed"><li class="muted">Loading...</li></ul>
  </section>

<script>
async function refreshStatus() {
  try {
    const r = await fetch('/remote/status');
    if (r.status === 401) { location.href = '/'; return; }
    const d = await r.json();
    document.getElementById('conn').textContent = 'LIVE';
    document.getElementById('cpu').textContent = Math.round(d.cpu_percent || 0) + '%';
    document.getElementById('ram').textContent = Math.round(d.ram_percent || 0) + '%';
    document.getElementById('disk').textContent = Math.round(d.disk_percent || 0) + '%';
    document.getElementById('bat').textContent = d.battery_percent != null ? Math.round(d.battery_percent) + '%' : '--';
    document.getElementById('wins').textContent = (d.open_windows_count || 0) + ' WIN';
    const items = [];
    (d.pending_reminders || []).forEach(rm => items.push('<li>⏰ ' + rm.title + (rm.target_time ? ' · ' + rm.target_time : '') + '</li>'));
    (d.recent_commands || []).slice(0,5).forEach(c => items.push('<li>▸ ' + c.command + '<div class="muted">' + (c.reply || '') + '</div></li>'));
    document.getElementById('feed').innerHTML = items.length ? items.join('') : '<li class="muted">No reminders or recent commands yet.</li>';
  } catch (e) {
    document.getElementById('conn').textContent = 'RETRY';
  }
}

async function sendCmd(text) {
  if (!text.trim()) return;
  document.getElementById('busy').textContent = 'RUNNING...';
  document.getElementById('reply').textContent = 'Executing on laptop...';
  try {
    const r = await fetch('/remote/command', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({command: text.trim()})
    });
    const d = await r.json();
    document.getElementById('reply').textContent = d.reply || d.detail || 'Done.';
    refreshStatus();
  } catch (e) {
    document.getElementById('reply').textContent = 'Connection error: ' + e;
  } finally {
    document.getElementById('busy').textContent = '';
  }
}

async function quick(action) {
  const r = await fetch('/remote/quick', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({action})
  });
  const d = await r.json();
  document.getElementById('reply').textContent = d.message || d.detail || 'OK';
  refreshStatus();
}

function refreshScreen() {
  const img = document.getElementById('screenImg');
  img.style.display = 'block';
  img.src = '/remote/screen?t=' + Date.now();
}

document.getElementById('cmdForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const inp = document.getElementById('cmdInput');
  const txt = inp.value;
  inp.value = '';
  sendCmd(txt);
});

const micBtn = document.getElementById('micBtn');
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SR) {
  micBtn.addEventListener('click', () => {
    const rec = new SR();
    rec.lang = 'en-IN';
    micBtn.textContent = '...';
    rec.onresult = (ev) => {
      const t = ev.results?.[0]?.[0]?.transcript || '';
      if (t) { document.getElementById('cmdInput').value = t; sendCmd(t); }
    };
    rec.onend = () => { micBtn.textContent = 'Mic'; };
    rec.onerror = () => { micBtn.textContent = 'Mic'; };
    rec.start();
  });
} else {
  micBtn.style.display = 'none';
}

refreshStatus();
setInterval(refreshStatus, 3500);
</script>
</body>
</html>"""


class RemoteAuthRequest(BaseModel):
    pin: str = Field(..., min_length=4, max_length=12)


class RemoteCommandRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=1000)


class RemoteQuickRequest(BaseModel):
    action: str = Field(..., min_length=1, max_length=40)


class PhoneRemoteServer:
    """On-demand LAN remote control web server for Seyal AI."""

    def __init__(self) -> None:
        self._brain: Any | None = None
        self._app: FastAPI | None = None
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._running: bool = False
        self._port: int = DEFAULT_REMOTE_PORT
        self._lan_ip: str = detect_lan_ip()
        self._access_key: str = secrets.token_urlsafe(16)
        self._pin: str = f"{secrets.randbelow(900000) + 100000}"
        self._connected_clients: dict[str, dict[str, Any]] = {}
        self._recent_commands: deque[dict[str, Any]] = deque(maxlen=20)
        self._started_at: float | None = None

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def access_key(self) -> str:
        return self._access_key

    @property
    def pin(self) -> str:
        return self._pin

    def _is_authenticated(self, request: Request) -> bool:
        cookie_key = request.cookies.get(REMOTE_COOKIE_NAME, "")
        hdr_key = request.headers.get("X-Seyal-Remote-Key", "")
        if cookie_key and secrets.compare_digest(cookie_key, self._access_key):
            return True
        return bool(hdr_key and secrets.compare_digest(hdr_key, self._access_key))

    def _record_client(self, request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        ua = (request.headers.get("user-agent") or "Phone")[:60]
        self._connected_clients[ip] = {
            "ip": ip,
            "user_agent": ua,
            "last_seen": datetime.datetime.now().strftime("%H:%M:%S"),
        }

    def _require_auth(self, request: Request) -> None:
        if not self._is_authenticated(request):
            raise HTTPException(status_code=401, detail="Unauthorized remote access.")
        self._record_client(request)

    def create_remote_app(self) -> FastAPI:
        """Build the self-contained FastAPI app served over LAN."""
        remote_app = FastAPI(title="Seyal AI Phone Remote", docs_url=None, redoc_url=None)

        @remote_app.get("/", response_class=HTMLResponse)
        async def remote_home(request: Request, k: str | None = None) -> Response:
            if k and secrets.compare_digest(k, self._access_key):
                self._record_client(request)
                resp = RedirectResponse(url="/", status_code=302)
                resp.set_cookie(
                    REMOTE_COOKIE_NAME,
                    self._access_key,
                    httponly=True,
                    samesite="lax",
                    max_age=86400,
                )
                return resp
            if self._is_authenticated(request):
                self._record_client(request)
                return HTMLResponse(_render_dashboard_html())
            return HTMLResponse(_render_login_html())

        @remote_app.post("/remote/auth")
        async def remote_auth(body: RemoteAuthRequest, request: Request) -> Response:
            if not secrets.compare_digest(body.pin.strip(), self._pin):
                raise HTTPException(status_code=401, detail="Invalid PIN.")
            self._record_client(request)
            resp = JSONResponse({"success": True})
            resp.set_cookie(
                REMOTE_COOKIE_NAME,
                self._access_key,
                httponly=True,
                samesite="lax",
                max_age=86400,
            )
            return resp

        @remote_app.get("/remote/status")
        async def remote_status(request: Request) -> dict[str, Any]:
            self._require_auth(request)
            from seyal_ai.services.awareness import get_awareness_service
            from seyal_ai.services.user_knowledge_service import get_user_knowledge_service

            live = await asyncio.to_thread(get_awareness_service().get_live_telemetry)
            sys_info = live.get("system_info") or {}
            cpu = (sys_info.get("cpu") or {}).get("current_percent", 0)
            ram = (sys_info.get("ram") or {}).get("used_percent", 0)
            disk = (sys_info.get("disk") or {}).get("used_percent", 0)
            batt = sys_info.get("battery")
            batt_pct = batt.get("percent") if isinstance(batt, dict) else None

            reminders: list[dict[str, Any]] = []
            try:
                reminders = get_user_knowledge_service().get_reminders()[:5]
            except Exception:
                pass

            return {
                "cpu_percent": cpu,
                "ram_percent": ram,
                "disk_percent": disk,
                "battery_percent": batt_pct,
                "open_windows_count": live.get("open_windows_count", 0),
                "pending_reminders": [
                    {"title": r.get("title", ""), "target_time": r.get("target_time", "")}
                    for r in reminders
                ],
                "recent_commands": list(self._recent_commands),
            }

        @remote_app.post("/remote/command")
        async def remote_command(body: RemoteCommandRequest, request: Request) -> dict[str, Any]:
            self._require_auth(request)
            cmd = body.command.strip()
            t0 = time.perf_counter()
            reply = "Seyal AI task engine is not ready yet."
            ok = False

            cu_agent = getattr(self._brain, "_computer_use_agent", None) if self._brain else None
            if cu_agent is not None:
                res = await cu_agent.run_goal(cmd)
                ok = res.get("status", "completed") not in ("failed", "permission_blocked", "stopped")
                reply = str(res.get("narration") or res.get("error") or "Done.").strip()[:400]
            elif self._brain is not None and hasattr(self._brain, "process"):
                reply = str(await self._brain.process(cmd))[:400]
                ok = True

            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            entry = {
                "command": cmd[:120],
                "reply": reply,
                "success": ok,
                "elapsed_ms": elapsed_ms,
                "time": datetime.datetime.now().strftime("%H:%M:%S"),
            }
            self._recent_commands.appendleft(entry)
            return entry

        @remote_app.post("/remote/quick")
        async def remote_quick(body: RemoteQuickRequest, request: Request) -> dict[str, Any]:
            self._require_auth(request)
            action = body.action.strip().lower()
            message = f"Executed {action}"
            ok = True

            try:
                if action == "stop_ai":
                    cu = getattr(self._brain, "_computer_use_agent", None) if self._brain else None
                    if cu is not None and hasattr(cu, "request_stop"):
                        cu.request_stop()
                    message = "Stop signal sent to Seyal AI."
                elif action == "lock":
                    import ctypes

                    ctypes.windll.user32.LockWorkStation()
                    message = "Laptop locked."
                elif action in ("vol_up", "vol_down", "mute", "play_pause"):
                    from seyal_ai.services.seyal_ai_service import seyal_ai_service

                    key_map = {
                        "vol_up": "volumeup",
                        "vol_down": "volumedown",
                        "mute": "volumemute",
                        "play_pause": "playpause",
                    }
                    import pyautogui

                    pyautogui.press(key_map[action])
                    _ = seyal_ai_service
                    message = f"Triggered {action.replace('_', ' ')}."
                else:
                    ok = False
                    message = f"Unknown quick action: {action}"
            except Exception as exc:
                ok = False
                message = f"Quick action error: {exc}"

            self._recent_commands.appendleft({
                "command": f"[quick] {action}",
                "reply": message,
                "success": ok,
                "elapsed_ms": 0.0,
                "time": datetime.datetime.now().strftime("%H:%M:%S"),
            })
            return {"success": ok, "message": message}

        @remote_app.get("/remote/screen")
        async def remote_screen(request: Request) -> Response:
            self._require_auth(request)
            try:
                jpeg_bytes = await asyncio.to_thread(_capture_screen_jpeg_bytes, 1280)
                return Response(content=jpeg_bytes, media_type="image/jpeg")
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"Screen capture failed: {exc}") from exc

        return remote_app

    async def start(self, brain: Any | None = None, port: int | None = None) -> dict[str, Any]:
        """Start the LAN Phone Remote server if not already running."""
        if brain is not None:
            self._brain = brain
        if self._running:
            return self.get_status()

        self._lan_ip = detect_lan_ip()
        chosen_port = port if port is not None else _find_free_port()
        self._port = chosen_port
        self._app = self.create_remote_app()

        config = uvicorn.Config(
            app=self._app,
            host="0.0.0.0",
            port=self._port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(config=config)
        self._task = asyncio.create_task(self._server.serve())
        self._running = True
        self._started_at = time.time()

        # Brief wait so socket binds cleanly before returning status
        for _ in range(25):
            if getattr(self._server, "started", False):
                break
            await asyncio.sleep(0.05)

        log.info("Seyal AI Phone Remote started on http://%s:%d", self._lan_ip, self._port)
        return self.get_status()

    async def stop(self) -> dict[str, Any]:
        """Stop the LAN Phone Remote server cleanly."""
        if not self._running:
            return self.get_status()
        if self._server is not None:
            self._server.should_exit = True
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except Exception:
                self._task.cancel()
        self._task = None
        self._server = None
        self._running = False
        self._started_at = None
        log.info("Seyal AI Phone Remote stopped")
        return self.get_status()

    def rotate_key(self) -> dict[str, Any]:
        """Regenerate access key and 6-digit PIN, invalidating older phone sessions."""
        self._access_key = secrets.token_urlsafe(16)
        self._pin = f"{secrets.randbelow(900000) + 100000}"
        self._connected_clients.clear()
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        url = f"http://{self._lan_ip}:{self._port}"
        auth_url = f"{url}/?k={self._access_key}"
        qr_uri = ""
        if self._running:
            try:
                qr_uri = generate_qr_data_uri(auth_url)
            except Exception as exc:
                log.warning("QR generation warning: %s", exc)
        return {
            "running": self._running,
            "lan_ip": self._lan_ip,
            "port": self._port,
            "url": url,
            "auth_url": auth_url if self._running else "",
            "pin": self._pin,
            "qr_data_uri": qr_uri,
            "connected_count": len(self._connected_clients),
            "connected_clients": list(self._connected_clients.values()),
            "recent_commands": list(self._recent_commands)[:10],
            "started_at": self._started_at,
        }


_remote_server: PhoneRemoteServer | None = None


def get_phone_remote_server() -> PhoneRemoteServer:
    """Return the process-wide PhoneRemoteServer singleton."""
    global _remote_server
    if _remote_server is None:
        _remote_server = PhoneRemoteServer()
    return _remote_server
