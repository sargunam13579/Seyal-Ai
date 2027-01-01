"""
Seyal AI — Model Context Protocol (MCP) Clients (Stdio & HTTP/SSE).

Executes and manages external MCP server processes over standard I/O (stdio)
and remote MCP servers over HTTP/SSE using JSON-RPC 2.0 framing.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import time
from typing import Any

import httpx

from seyal_ai.mcp.types import McpServerConfig, McpServerStatus, McpToolSpec
from seyal_ai.utils.logging import get_logger

log = get_logger("mcp.client")


def _parse_command_parts(command: str) -> list[str]:
    """Parse a command string safely across Windows and POSIX without breaking quoted args."""
    raw = (command or "").strip()
    if not raw:
        return []
    try:
        parts = shlex.split(raw, posix=(os.name != "nt"))
    except ValueError:
        parts = raw.split()
    cleaned: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ('"', "'"):
            cleaned.append(part[1:-1])
        else:
            cleaned.append(part)
    return cleaned


class McpStdioClient:
    """Asynchronous JSON-RPC 2.0 Stdio Client for Model Context Protocol."""

    def __init__(self, config: McpServerConfig) -> None:
        self.config = config
        self._process: asyncio.subprocess.Process | None = None
        self._request_id = 0
        self._pending_requests: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._stderr_tail: list[str] = []
        self._lock = asyncio.Lock()
        self._tools: list[McpToolSpec] = []

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.returncode is None

    async def start(self) -> bool:
        """Launch the external MCP server process and perform initialize handshake."""
        async with self._lock:
            if self.is_running:
                return True

            cmd_parts = _parse_command_parts(self.config.command)
            if not cmd_parts:
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = "Empty command configured"
                return False

            executable = cmd_parts[0]
            resolved = shutil.which(executable)
            if not resolved and executable.lower() == "npx":
                resolved = shutil.which("npx.cmd") or "npx"

            if not resolved and not os.path.exists(executable):
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = f"Executable '{executable}' not found in PATH."
                self.config.ping_ms = 0.0
                return False

            env = {**os.environ, **self.config.env}
            self._stderr_tail.clear()

            try:
                start_time = time.perf_counter()
                cmd = [resolved or executable] + cmd_parts[1:] + list(self.config.args)

                is_win = os.name == "nt"
                exe_lower = cmd[0].lower()
                if is_win and (exe_lower.endswith((".cmd", ".bat")) or exe_lower == "npx"):
                    self._process = await asyncio.create_subprocess_shell(
                        subprocess.list2cmdline(cmd),
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                        env=env,
                    )
                else:
                    self._process = await asyncio.create_subprocess_exec(
                        cmd[0],
                        *cmd[1:],
                        stdin=asyncio.subprocess.PIPE,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                        env=env,
                    )

                self._reader_task = asyncio.create_task(self._listen_stdout())
                self._stderr_task = asyncio.create_task(self._listen_stderr())

                # Initialize Handshake
                init_res = await self._send_request(
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"roots": {"listChanged": True}},
                        "clientInfo": {"name": "Seyal AI", "version": "0.1.7"},
                    },
                    timeout=8.0,
                )

                if "error" in init_res:
                    raise RuntimeError(f"MCP Initialize error: {init_res['error']}")

                # Send initialized notification
                await self._send_notification("notifications/initialized", {})

                # Query initial tools list
                await self.refresh_tools()

                latency = (time.perf_counter() - start_time) * 1000
                self.config.status = McpServerStatus.CONNECTED
                self.config.ping_ms = round(latency, 1)
                self.config.last_error = None
                log.info(
                    "Connected MCP server '%s' (%d tools, %.1fms)",
                    self.config.id,
                    len(self._tools),
                    latency,
                )
                return True

            except Exception as e:
                stderr_hint = " | ".join(self._stderr_tail[-3:]).strip()
                err_msg = f"{e}" if not stderr_hint else f"{e} ({stderr_hint[:240]})"
                log.warning("Failed to start MCP server '%s': %s", self.config.id, err_msg)
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = err_msg
                self.config.ping_ms = 0.0
                await self._stop_unlocked(preserve_error=True)
                return False

    async def _stop_unlocked(self, preserve_error: bool = False) -> None:
        """Stop process and background tasks (caller may hold or not hold lock)."""
        for task_attr in ("_reader_task", "_stderr_task"):
            task = getattr(self, task_attr)
            if task and not task.done():
                task.cancel()
            setattr(self, task_attr, None)

        if self._process:
            try:
                if self._process.returncode is None:
                    self._process.terminate()
                    await asyncio.wait_for(self._process.wait(), timeout=2.0)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
            self._process = None

        for fut in self._pending_requests.values():
            if not fut.done():
                fut.cancel()
        self._pending_requests.clear()
        self._tools = []
        if not preserve_error:
            self.config.status = McpServerStatus.DISCONNECTED
            self.config.ping_ms = 0.0
            self.config.last_error = None

    async def stop(self, preserve_error: bool = False) -> None:
        """Gracefully stop the server process."""
        async with self._lock:
            await self._stop_unlocked(preserve_error=preserve_error)

    async def ping(self) -> float:
        """Measure round-trip ping latency to server."""
        if not self.is_running:
            ok = await self.start()
            if not ok:
                return -1.0

        start = time.perf_counter()
        try:
            res = await self._send_request("ping", {}, timeout=3.0)
            if "error" in res:
                raise RuntimeError(str(res["error"]))
            latency = (time.perf_counter() - start) * 1000
            self.config.ping_ms = round(latency, 1)
            self.config.status = McpServerStatus.CONNECTED
            self.config.last_error = None
            return self.config.ping_ms
        except Exception:
            # Fallback to tools/list ping (some MCP servers don't implement `ping`)
            try:
                await self.refresh_tools()
                latency = (time.perf_counter() - start) * 1000
                self.config.ping_ms = round(latency, 1)
                self.config.status = McpServerStatus.CONNECTED
                self.config.last_error = None
                return self.config.ping_ms
            except Exception as e:
                log.debug("MCP Ping failed for '%s': %s", self.config.id, e)
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = str(e) or "Ping timed out"
                self.config.ping_ms = 0.0
                return -1.0

    async def refresh_tools(self) -> list[McpToolSpec]:
        """Query tools/list from server and update local tools catalog."""
        res = await self._send_request("tools/list", {}, timeout=5.0)
        if "error" in res:
            raise RuntimeError(f"tools/list error: {res['error']}")
        tools_list: list[McpToolSpec] = []
        result = res.get("result", {})
        raw_tools = result.get("tools", []) if isinstance(result, dict) else []

        for t in raw_tools:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            spec = McpToolSpec(
                server_id=self.config.id,
                name=str(t.get("name", "")),
                description=str(t.get("description", "")),
                parameters=t.get("inputSchema", {}) if isinstance(t.get("inputSchema"), dict) else {},
            )
            tools_list.append(spec)

        self._tools = tools_list
        self.config.tools = [t.name for t in tools_list]
        return self._tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Call a tool on the MCP server and return text content."""
        if not self.is_running:
            ok = await self.start()
            if not ok:
                raise RuntimeError(
                    f"MCP server '{self.config.id}' is offline: {self.config.last_error}"
                )

        res = await self._send_request(
            "tools/call",
            {"name": name, "arguments": arguments},
            timeout=30.0,
        )

        if "error" in res:
            raise RuntimeError(f"MCP Tool '{name}' error: {res['error']}")

        result = res.get("result", {})
        content_items = result.get("content", []) if isinstance(result, dict) else []
        output_chunks = []
        for item in content_items:
            if isinstance(item, dict) and "text" in item:
                output_chunks.append(str(item["text"]))
            else:
                output_chunks.append(str(item))

        return "\n".join(output_chunks) if output_chunks else json.dumps(result)

    async def _send_request(
        self, method: str, params: dict[str, Any], timeout: float = 10.0
    ) -> dict[str, Any]:
        """Send JSON-RPC request and wait for matched response ID."""
        if not self._process or not self._process.stdin:
            raise RuntimeError("Process stdin not available")
        if self._process.returncode is not None:
            raise RuntimeError(f"MCP process exited prematurely (code {self._process.returncode})")

        self._request_id += 1
        req_id = self._request_id

        payload = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": method,
            "params": params,
        }

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending_requests[req_id] = fut

        line = json.dumps(payload) + "\n"
        self._process.stdin.write(line.encode("utf-8"))
        await self._process.stdin.drain()

        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending_requests.pop(req_id, None)

    async def _send_notification(self, method: str, params: dict[str, Any]) -> None:
        """Send JSON-RPC notification (no response expected)."""
        if not self._process or not self._process.stdin:
            return

        payload = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params,
        }
        line = json.dumps(payload) + "\n"
        self._process.stdin.write(line.encode("utf-8"))
        await self._process.stdin.drain()

    async def _listen_stdout(self) -> None:
        """Listen to server process stdout for JSON-RPC messages."""
        if not self._process or not self._process.stdout:
            return

        try:
            while not self._process.stdout.at_eof():
                line = await self._process.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue

                try:
                    data = json.loads(text)
                    msg_id = data.get("id")
                    if msg_id in self._pending_requests:
                        fut = self._pending_requests[msg_id]
                        if not fut.done():
                            fut.set_result(data)
                except Exception:
                    # Ignore non-json debug lines output by tools
                    pass
        except asyncio.CancelledError:
            pass
        except Exception as e:
            log.debug("MCP stdout listener closed for '%s': %s", self.config.id, e)
        finally:
            # Fail any still-pending futures immediately instead of waiting for full timeout
            for fut in list(self._pending_requests.values()):
                if not fut.done():
                    fut.set_exception(RuntimeError("MCP server closed stdout unexpectedly"))

    async def _listen_stderr(self) -> None:
        """Capture recent stderr lines for actionable diagnostics on failure."""
        if not self._process or not self._process.stderr:
            return
        try:
            while not self._process.stderr.at_eof():
                line = await self._process.stderr.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if text:
                    self._stderr_tail.append(text)
                    if len(self._stderr_tail) > 10:
                        self._stderr_tail.pop(0)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass


class McpHttpClient:
    """Asynchronous HTTP/SSE JSON-RPC 2.0 Client for remote MCP servers."""

    def __init__(self, config: McpServerConfig) -> None:
        self.config = config
        self._request_id = 0
        self._connected = False
        self._tools: list[McpToolSpec] = []
        self._lock = asyncio.Lock()

    @property
    def is_running(self) -> bool:
        return self._connected

    def _endpoint_url(self) -> str:
        return self.config.command.strip()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        # Optional auth header support via env dict (e.g. AUTHORIZATION or MCP_API_KEY)
        auth = self.config.env.get("AUTHORIZATION") or self.config.env.get("Authorization")
        api_key = self.config.env.get("MCP_API_KEY") or self.config.env.get("API_KEY")
        if auth:
            headers["Authorization"] = auth
        elif api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    async def _rpc_call(
        self, method: str, params: dict[str, Any], timeout: float = 8.0
    ) -> dict[str, Any]:
        url = self._endpoint_url()
        if not url.lower().startswith(("http://", "https://")):
            raise RuntimeError(f"Invalid HTTP/SSE MCP URL: '{url}'")

        self._request_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params,
        }

        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers())
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")

            ctype = (resp.headers.get("content-type") or "").lower()
            if "text/event-stream" in ctype:
                for line in resp.text.splitlines():
                    if line.startswith("data:"):
                        chunk = line[5:].strip()
                        if chunk:
                            parsed = json.loads(chunk)
                            if isinstance(parsed, dict):
                                return parsed
                return {"result": {}}
            data = resp.json()
            return data if isinstance(data, dict) else {"result": {}}

    async def start(self) -> bool:
        """Connect to remote HTTP/SSE MCP server and discover available tools."""
        async with self._lock:
            url = self._endpoint_url()
            if not url.lower().startswith(("http://", "https://")):
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = f"Invalid HTTP/SSE URL: '{url}'"
                self.config.ping_ms = 0.0
                self._connected = False
                return False

            start_time = time.perf_counter()
            try:
                init_res = await self._rpc_call(
                    "initialize",
                    {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "Seyal AI", "version": "0.1.7"},
                    },
                    timeout=6.0,
                )
                if "error" in init_res:
                    raise RuntimeError(f"MCP Initialize error: {init_res['error']}")

                try:
                    await self.refresh_tools()
                except Exception as tool_err:
                    log.debug("HTTP MCP tools/list notice for '%s': %s", self.config.id, tool_err)

                latency = (time.perf_counter() - start_time) * 1000
                self._connected = True
                self.config.status = McpServerStatus.CONNECTED
                self.config.ping_ms = round(latency, 1)
                self.config.last_error = None
                return True
            except Exception as e:
                self._connected = False
                self.config.status = McpServerStatus.ERROR
                self.config.last_error = str(e)
                self.config.ping_ms = 0.0
                return False

    async def stop(self, preserve_error: bool = False) -> None:
        async with self._lock:
            self._connected = False
            self._tools = []
            if not preserve_error:
                self.config.status = McpServerStatus.DISCONNECTED
                self.config.ping_ms = 0.0
                self.config.last_error = None

    async def ping(self) -> float:
        if not self._connected:
            ok = await self.start()
            return self.config.ping_ms if ok else -1.0

        start = time.perf_counter()
        try:
            res = await self._rpc_call("ping", {}, timeout=4.0)
            if "error" in res:
                await self.refresh_tools()
            latency = (time.perf_counter() - start) * 1000
            self.config.ping_ms = round(latency, 1)
            self.config.status = McpServerStatus.CONNECTED
            self.config.last_error = None
            return self.config.ping_ms
        except Exception as e:
            self._connected = False
            self.config.status = McpServerStatus.ERROR
            self.config.last_error = str(e)
            self.config.ping_ms = 0.0
            return -1.0

    async def refresh_tools(self) -> list[McpToolSpec]:
        res = await self._rpc_call("tools/list", {}, timeout=6.0)
        if "error" in res:
            raise RuntimeError(f"tools/list error: {res['error']}")
        result = res.get("result", {})
        raw_tools = result.get("tools", []) if isinstance(result, dict) else []
        tools_list: list[McpToolSpec] = []
        for t in raw_tools:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            tools_list.append(
                McpToolSpec(
                    server_id=self.config.id,
                    name=str(t.get("name", "")),
                    description=str(t.get("description", "")),
                    parameters=t.get("inputSchema", {}) if isinstance(t.get("inputSchema"), dict) else {},
                )
            )
        self._tools = tools_list
        self.config.tools = [t.name for t in tools_list]
        return self._tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        if not self._connected:
            ok = await self.start()
            if not ok:
                raise RuntimeError(
                    f"MCP HTTP server '{self.config.id}' is offline: {self.config.last_error}"
                )
        res = await self._rpc_call("tools/call", {"name": name, "arguments": arguments}, timeout=30.0)
        if "error" in res:
            raise RuntimeError(f"MCP Tool '{name}' error: {res['error']}")
        result = res.get("result", {})
        content_items = result.get("content", []) if isinstance(result, dict) else []
        chunks = [
            str(item["text"]) if isinstance(item, dict) and "text" in item else str(item)
            for item in content_items
        ]
        return "\n".join(chunks) if chunks else json.dumps(result)
