"""
Seyal AI — Model Context Protocol (MCP) Manager.

Coordinates multiple MCP server processes (Stdio & HTTP/SSE), bridges tools
safely into Seyal AI ToolRegistry, and manages persistence in ~/.seyal_ai/mcp_servers.json.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any

from seyal_ai.core.config import get_settings
from seyal_ai.mcp.client import McpHttpClient, McpStdioClient
from seyal_ai.mcp.types import (
    McpServerConfig,
    McpServerStatus,
    McpToolSpec,
    McpTransportType,
)
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.logging import get_logger

log = get_logger("mcp.manager")

McpClientLike = McpStdioClient | McpHttpClient


class DynamicMcpTool(BaseTool):
    """Dynamic BaseTool wrapper that routes execution through an MCP Client."""

    def __init__(
        self,
        spec: McpToolSpec,
        client: McpClientLike,
        registered_name: str | None = None,
    ) -> None:
        self._spec = spec
        self._client = client
        self._registered_name = registered_name or spec.name

    @property
    def name(self) -> str:
        return self._registered_name

    @property
    def description(self) -> str:
        return self._spec.description or f"MCP tool provided by {self._spec.server_id}"

    @property
    def parameters(self) -> dict[str, Any]:
        return self._spec.parameters or {
            "type": "object",
            "properties": {},
        }

    @property
    def category(self) -> str:
        return f"mcp_{self._spec.server_id}"

    @property
    def risk_level(self) -> RiskLevel:
        name_lower = self._spec.name.lower()
        if any(w in name_lower for w in ("delete", "remove", "drop", "destroy", "format", "execute", "write")):
            return RiskLevel.HIGH
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, *args: Any, **kwargs: Any) -> ToolResult:
        try:
            output = await self._client.call_tool(self._spec.name, kwargs)
            return ToolResult.ok(output=output)
        except Exception as e:
            return ToolResult.fail(error=str(e))


class McpManager:
    """Singleton manager for Model Context Protocol servers in Seyal AI."""

    def __init__(self, storage_path: Path | None = None) -> None:
        if storage_path:
            self._path = storage_path
        else:
            settings = get_settings()
            self._path = settings.resolved_data_dir / "mcp_servers.json"

        self._clients: dict[str, McpClientLike] = {}
        self._lock = asyncio.Lock()
        self._initialized = False

    @property
    def storage_path(self) -> Path:
        return self._path

    def _create_client(self, config: McpServerConfig) -> McpClientLike:
        cmd_lower = (config.command or "").strip().lower()
        if config.transport == McpTransportType.SSE or cmd_lower.startswith(("http://", "https://")):
            config.transport = McpTransportType.SSE
            return McpHttpClient(config)
        return McpStdioClient(config)

    def _default_configs(self) -> list[McpServerConfig]:
        return [
            McpServerConfig(
                id="brave_search",
                name="Brave Real-Time Web Search",
                description="Enables live internet browsing, webpage scraping, and web fact checking.",
                icon="🌐",
                command="npx -y @modelcontextprotocol/server-brave-search",
                enabled=False,
                status=McpServerStatus.DISCONNECTED,
                tools=["brave_web_search", "brave_local_search"],
            ),
            McpServerConfig(
                id="github_tools",
                name="GitHub Developer Toolkit",
                description="Autonomous repository inspection, pull requests, issue filing, and branch code search.",
                icon="🐙",
                command="npx -y @modelcontextprotocol/server-github",
                enabled=False,
                status=McpServerStatus.DISCONNECTED,
                tools=["search_repositories", "create_issue", "create_pull_request", "get_file_contents"],
            ),
            McpServerConfig(
                id="filesystem_sandbox",
                name="Extended Filesystem Sandbox",
                description="Safe file manipulation, directory listing, and ripgrep search.",
                icon="📁",
                command=f'npx -y @modelcontextprotocol/server-filesystem "{os.path.expanduser("~")}"',
                enabled=False,
                status=McpServerStatus.DISCONNECTED,
                tools=["read_file", "write_file", "list_directory"],
            ),
            McpServerConfig(
                id="sqlite_postgres",
                name="Local Database & SQL Explorer",
                description="Query SQLite, PostgreSQL schemas and execute analytical queries.",
                icon="🗄️",
                command="npx -y @modelcontextprotocol/server-postgres",
                enabled=False,
                status=McpServerStatus.DISCONNECTED,
                tools=["query_database", "list_tables", "describe_schema"],
            ),
        ]

    def load_configs(self) -> list[McpServerConfig]:
        """Load configs from disk, seeding factory presets only when file does not exist yet."""
        if not self._path.exists():
            defaults = self._default_configs()
            self.save_configs(defaults)
            return defaults

        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return self._default_configs()
            return [McpServerConfig(**item) for item in data]
        except Exception as e:
            log.warning("Could not read MCP configs, loading defaults: %s", e)
            return self._default_configs()

    def save_configs(self, configs: list[McpServerConfig]) -> None:
        """Persist configs to disk."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump([c.model_dump() for c in configs], f, indent=2)
        except Exception as e:
            log.error("Failed to save MCP configs: %s", e)

    def sync_server_tools(self, server_id: str, registry: ToolRegistry | None) -> int:
        """Synchronize tools of *server_id* into *registry*, avoiding name collisions safely."""
        if registry is None:
            return 0
        category = f"mcp_{server_id}"
        registry.unregister_by_category(category)

        client = self._clients.get(server_id)
        if not client or not client.is_running:
            return 0

        registered_count = 0
        for spec in client._tools:
            if not spec.name:
                continue
            tool_name = spec.name
            if tool_name in registry:
                tool_name = f"mcp_{server_id}__{spec.name}"
            if tool_name in registry:
                continue
            registry.register(DynamicMcpTool(spec, client, registered_name=tool_name))
            registered_count += 1
        return registered_count

    async def initialize(self, registry: ToolRegistry | None = None) -> None:
        """Initialize and start all enabled MCP servers."""
        if self._initialized:
            return

        configs = self.load_configs()
        for cfg in configs:
            client = self._create_client(cfg)
            self._clients[cfg.id] = client
            if cfg.enabled:
                async def _boot(c: McpClientLike, sid: str) -> None:
                    ok = await c.start()
                    if ok and registry is not None:
                        self.sync_server_tools(sid, registry)

                asyncio.create_task(_boot(client, cfg.id))

        self._initialized = True

    async def get_servers(self) -> list[McpServerConfig]:
        """Return real-time state of all configured MCP servers."""
        configs = self.load_configs()
        default_icons = {d.id: d.icon for d in self._default_configs()}
        for cfg in configs:
            if not cfg.icon or cfg.icon == "🔌":
                cfg.icon = default_icons.get(cfg.id, cfg.icon or "🔌")
            if cfg.id in self._clients:
                client = self._clients[cfg.id]
                cfg.status = client.config.status
                cfg.ping_ms = client.config.ping_ms
                if client._tools:
                    cfg.tools = [t.name for t in client._tools]
                cfg.last_error = client.config.last_error
        return configs

    async def toggle_server(
        self,
        server_id: str,
        enabled: bool,
        registry: ToolRegistry | None = None,
    ) -> McpServerConfig | None:
        """Enable or disable an MCP server, persist state, and sync Brain tool registry."""
        configs = self.load_configs()
        target = next((c for c in configs if c.id == server_id), None)
        if not target:
            return None

        target.enabled = enabled
        client = self._clients.get(server_id)
        if not client:
            client = self._create_client(target)
            self._clients[server_id] = client
        else:
            client.config = target

        if enabled:
            await client.start()
        else:
            await client.stop()

        target.status = client.config.status
        target.ping_ms = client.config.ping_ms
        target.last_error = client.config.last_error
        if client._tools:
            target.tools = [t.name for t in client._tools]
        self.save_configs(configs)
        self.sync_server_tools(server_id, registry)
        return target

    async def save_server(
        self,
        config: McpServerConfig,
        connect_if_enabled: bool = True,
        registry: ToolRegistry | None = None,
    ) -> McpServerConfig:
        """Add or update an MCP server config, optionally connecting immediately if enabled."""
        if (config.command or "").strip().lower().startswith(("http://", "https://")):
            config.transport = McpTransportType.SSE

        configs = self.load_configs()
        existing_idx = next((i for i, c in enumerate(configs) if c.id == config.id), None)

        # Stop any prior client instance before replacing configuration
        old_client = self._clients.pop(config.id, None)
        if old_client is not None:
            await old_client.stop()
            if registry is not None:
                registry.unregister_by_category(f"mcp_{config.id}")

        client = self._create_client(config)
        self._clients[config.id] = client

        if config.enabled and connect_if_enabled:
            await client.start()
            config.status = client.config.status
            config.ping_ms = client.config.ping_ms
            config.last_error = client.config.last_error
            if client._tools:
                config.tools = [t.name for t in client._tools]
        elif not config.enabled:
            config.status = McpServerStatus.DISCONNECTED
            config.ping_ms = 0.0
            config.last_error = None

        if existing_idx is not None:
            configs[existing_idx] = config
        else:
            configs.append(config)

        self.save_configs(configs)
        self.sync_server_tools(config.id, registry)
        return config

    async def delete_server(
        self,
        server_id: str,
        registry: ToolRegistry | None = None,
    ) -> bool:
        """Stop an MCP server, unregister its tools, and remove it persistently from disk."""
        configs = self.load_configs()
        remaining = [c for c in configs if c.id != server_id]
        if len(remaining) == len(configs):
            return False

        client = self._clients.pop(server_id, None)
        if client is not None:
            await client.stop()
        if registry is not None:
            registry.unregister_by_category(f"mcp_{server_id}")

        self.save_configs(remaining)
        return True

    async def reset_defaults(
        self,
        registry: ToolRegistry | None = None,
    ) -> list[McpServerConfig]:
        """Stop all active MCP servers, clear registered MCP tools, and restore factory presets."""
        for sid, client in list(self._clients.items()):
            await client.stop()
            if registry is not None:
                registry.unregister_by_category(f"mcp_{sid}")
        self._clients.clear()

        defaults = self._default_configs()
        self.save_configs(defaults)
        return defaults

    async def ping_server(
        self,
        server_id: str,
        registry: ToolRegistry | None = None,
    ) -> tuple[float, McpServerConfig | None]:
        """Send live ping to an MCP server and persist updated latency/status/tools."""
        configs = self.load_configs()
        cfg = next((c for c in configs if c.id == server_id), None)
        if not cfg:
            return -1.0, None

        client = self._clients.get(server_id)
        if not client:
            client = self._create_client(cfg)
            self._clients[server_id] = client

        latency = await client.ping()
        cfg.ping_ms = client.config.ping_ms
        cfg.status = client.config.status
        cfg.last_error = client.config.last_error
        if client._tools:
            cfg.tools = [t.name for t in client._tools]
        self.save_configs(configs)
        self.sync_server_tools(server_id, registry)
        return latency, cfg

    async def register_tools(self, registry: ToolRegistry) -> int:
        """Register all tools from active MCP servers into Seyal AI ToolRegistry."""
        count = 0
        for server_id, client in self._clients.items():
            if not client.is_running:
                continue
            await client.refresh_tools()
            count += self.sync_server_tools(server_id, registry)
        return count

    async def shutdown(self) -> None:
        """Stop all running MCP servers on app termination."""
        for client in self._clients.values():
            await client.stop()
        self._clients.clear()
        self._initialized = False


# Module-level singleton keyed by storage path
_mcp_manager_instance: McpManager | None = None


def get_mcp_manager(storage_path: Path | None = None) -> McpManager:
    global _mcp_manager_instance
    target_path = storage_path or (get_settings().resolved_data_dir / "mcp_servers.json")
    if _mcp_manager_instance is None or _mcp_manager_instance.storage_path != target_path:
        _mcp_manager_instance = McpManager(storage_path=target_path)
    return _mcp_manager_instance
