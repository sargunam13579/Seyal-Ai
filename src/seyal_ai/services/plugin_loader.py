"""
Seyal AI — Single-File Hot-Drop Plugin Engine.

Drops any single ``.py`` file into ``~/.seyal_ai/plugins/`` (or the built-in
``plugins/builtin/`` directory) and hot-loads its tools directly into
``ToolRegistry`` with zero restarts.

Supported plugin contracts (checked in order):
1. ``get_tools() -> list[BaseTool]``
2. ``TOOLS = [{"schema": {...}, "handler": fn}, ...]``
3. ``TOOL_SCHEMA = {...}`` + ``run(**kwargs)``
4. Any ``BaseTool`` subclass defined in the module
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import inspect
import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.utils.logging import get_logger

log = get_logger("services.plugin_loader")

BUILTIN_PLUGINS_DIR = Path(__file__).resolve().parent.parent / "plugins" / "builtin"
DEFAULT_USER_PLUGINS_DIR = Path.home() / ".seyal_ai" / "plugins"
DEFAULT_STATE_PATH = Path.home() / ".seyal_ai" / "plugins_state.json"

_PLUGIN_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_DANGEROUS_SNIPPETS: tuple[str, ...] = (
    "format c:",
    "rm -rf /",
    "rmtree('/')",
    'rmtree("/")',
    "rmtree('c:\\')",
    'rmtree("c:\\")',
)
_RELOAD_COUNTER = 0


def _validate_plugin_source(code: str) -> None:
    """Syntax-check plugin code and reject blatantly destructive patterns."""
    if not code or not code.strip():
        raise ValueError("Plugin source code cannot be empty.")
    lowered = code.lower()
    for pattern in _DANGEROUS_SNIPPETS:
        if pattern in lowered:
            raise ValueError(f"Plugin code rejected by safety check (contains '{pattern}').")
    try:
        ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"Plugin syntax error on line {exc.lineno}: {exc.msg}") from exc


class FunctionPluginTool(BaseTool):
    """Adapts a simple schema dict + sync/async callable into a BaseTool."""

    def __init__(
        self,
        schema: dict[str, Any],
        handler: Callable[..., Any],
        category: str = "plugins",
        risk_level: RiskLevel = RiskLevel.LOW,
    ) -> None:
        self._name = str(schema.get("name") or "").strip()
        if not self._name:
            raise ValueError("Plugin tool schema must define a non-empty 'name'.")
        self._description = str(schema.get("description") or f"Plugin tool {self._name}.").strip()
        params = schema.get("parameters")
        self._parameters: dict[str, Any] = (
            dict(params) if isinstance(params, dict) else {"type": "object", "properties": {}}
        )
        self._handler = handler
        self._category = category or "plugins"
        self._risk_level = risk_level

    @property
    def name(self) -> str:
        return self._name

    @property
    def description(self) -> str:
        return self._description

    @property
    def parameters(self) -> dict[str, Any]:
        return self._parameters

    @property
    def category(self) -> str:
        return self._category

    @property
    def risk_level(self) -> RiskLevel:
        return self._risk_level

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(self, **kwargs: Any) -> ToolResult:
        try:
            raw = self._handler(**kwargs)
            if inspect.isawaitable(raw):
                raw = await raw
            if isinstance(raw, ToolResult):
                return raw
            if isinstance(raw, dict):
                msg = str(raw.get("message") or raw.get("output") or raw)
                ok = bool(raw.get("success", True))
                if ok:
                    return ToolResult.ok(msg, **raw)
                return ToolResult.fail(msg, **raw)
            return ToolResult.ok(str(raw))
        except Exception as exc:
            log.warning("Plugin tool '%s' error: %s", self._name, exc)
            return ToolResult.fail(f"Plugin '{self._name}' failed: {exc}")


@dataclass
class PluginRecord:
    """Metadata and runtime load state for one single-file plugin."""

    id: str
    name: str
    description: str
    version: str
    category: str
    source: str  # "builtin" | "user"
    path: str
    enabled: bool
    loaded: bool
    tools: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "category": self.category,
            "source": self.source,
            "path": self.path,
            "enabled": self.enabled,
            "loaded": self.loaded,
            "tools": list(self.tools),
            "keywords": list(self.keywords),
            "error": self.error,
        }


def _load_module_from_path(py_path: Path) -> Any:
    global _RELOAD_COUNTER
    _RELOAD_COUNTER += 1
    mod_name = f"seyal_hotdrop_{py_path.stem}_{_RELOAD_COUNTER}"
    spec = importlib.util.spec_from_file_location(mod_name, str(py_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not create import spec for '{py_path}'.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _extract_tools(module: Any, category: str) -> list[BaseTool]:
    """Discover tools exported by a single-file plugin module."""
    get_tools_fn = getattr(module, "get_tools", None)
    if callable(get_tools_fn):
        items = get_tools_fn()
        return [t for t in items if isinstance(t, BaseTool)]

    tools_list = getattr(module, "TOOLS", None)
    if isinstance(tools_list, list) and tools_list:
        out: list[BaseTool] = []
        for item in tools_list:
            if isinstance(item, BaseTool):
                out.append(item)
            elif isinstance(item, dict) and isinstance(item.get("schema"), dict) and callable(item.get("handler")):
                out.append(
                    FunctionPluginTool(
                        schema=item["schema"],
                        handler=item["handler"],
                        category=str(item.get("category") or category),
                    )
                )
        if out:
            return out

    tool_schema = getattr(module, "TOOL_SCHEMA", None)
    run_fn = getattr(module, "run", None)
    if isinstance(tool_schema, dict) and callable(run_fn):
        return [FunctionPluginTool(schema=tool_schema, handler=run_fn, category=category)]

    discovered: list[BaseTool] = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if (
            obj.__module__ == module.__name__
            and issubclass(obj, BaseTool)
            and obj is not BaseTool
            and obj is not FunctionPluginTool
        ):
            with contextlib.suppress(Exception):
                discovered.append(obj())
    return discovered


class HotDropPluginManager:
    """Discovers, validates, hot-reloads, toggles, and creates single-file plugins."""

    def __init__(
        self,
        builtin_dir: Path | None = None,
        user_dir: Path | None = None,
        state_path: Path | None = None,
        registry: ToolRegistry | None = None,
    ) -> None:
        self._builtin_dir = Path(builtin_dir) if builtin_dir is not None else BUILTIN_PLUGINS_DIR
        self._user_dir = Path(user_dir) if user_dir is not None else DEFAULT_USER_PLUGINS_DIR
        self._state_path = Path(state_path) if state_path is not None else DEFAULT_STATE_PATH
        self._registry = registry
        self._lock = threading.Lock()
        self._records: dict[str, PluginRecord] = {}
        self._registered_tool_names: set[str] = set()
        self._disabled_ids: set[str] = set()
        self._load_state()

    @property
    def user_dir(self) -> Path:
        return self._user_dir

    @property
    def builtin_dir(self) -> Path:
        return self._builtin_dir

    def attach_registry(self, registry: ToolRegistry) -> None:
        """Bind a live ToolRegistry for dynamic hot-load/unregister."""
        self._registry = registry

    def _load_state(self) -> None:
        if not self._state_path.exists():
            return
        try:
            raw = json.loads(self._state_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("disabled"), list):
                self._disabled_ids = {str(item) for item in raw["disabled"] if item}
        except Exception as exc:
            log.debug("Could not load plugin state: %s", exc)

    def _save_state(self) -> None:
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._state_path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"disabled": sorted(self._disabled_ids)}, indent=2),
                encoding="utf-8",
            )
            tmp.replace(self._state_path)
        except Exception as exc:
            log.debug("Could not save plugin state: %s", exc)

    def reload_plugins(self) -> dict[str, Any]:
        """Scan built-in and user plugin directories and sync tools into ToolRegistry."""
        with self._lock:
            if self._registry is not None:
                for old_tool_name in list(self._registered_tool_names):
                    self._registry.unregister(old_tool_name)
            self._registered_tool_names.clear()
            self._records.clear()

            sources: list[tuple[str, Path]] = []
            if self._builtin_dir.is_dir():
                sources.extend(
                    ("builtin", p)
                    for p in sorted(self._builtin_dir.glob("*.py"))
                    if not p.name.startswith("_")
                )
            if self._user_dir.is_dir():
                sources.extend(
                    ("user", p)
                    for p in sorted(self._user_dir.glob("*.py"))
                    if not p.name.startswith("_")
                )

            for source, py_path in sources:
                default_id = py_path.stem
                record = PluginRecord(
                    id=default_id,
                    name=default_id.replace("_", " ").title(),
                    description="",
                    version="1.0.0",
                    category="plugins",
                    source=source,
                    path=str(py_path),
                    enabled=default_id not in self._disabled_ids,
                    loaded=False,
                )
                try:
                    module = _load_module_from_path(py_path)
                    meta = getattr(module, "PLUGIN_META", None)
                    if isinstance(meta, dict):
                        pid = str(meta.get("id") or default_id).strip()
                        record.id = pid
                        record.name = str(meta.get("name") or record.name).strip()
                        record.description = str(meta.get("description") or "").strip()
                        record.version = str(meta.get("version") or "1.0.0").strip()
                        record.category = str(meta.get("category") or "plugins").strip()
                        kws = meta.get("keywords")
                        if isinstance(kws, list):
                            record.keywords = [str(k) for k in kws]

                    record.enabled = record.id not in self._disabled_ids
                    tools = _extract_tools(module, category=record.category)
                    record.tools = [t.name for t in tools]

                    if record.enabled:
                        for tool in tools:
                            if self._registry is not None:
                                if tool.name in self._registry:
                                    log.warning(
                                        "Skipping plugin tool '%s' from '%s' (name collision).",
                                        tool.name,
                                        record.id,
                                    )
                                    continue
                                self._registry.register(tool)
                            self._registered_tool_names.add(tool.name)
                        record.loaded = True
                except Exception as exc:
                    record.error = str(exc)
                    record.loaded = False
                    log.warning("Failed to load plugin '%s': %s", py_path.name, exc)

                self._records[record.id] = record

            loaded_count = sum(1 for r in self._records.values() if r.loaded)
            return {
                "loaded_plugins": loaded_count,
                "total_plugins": len(self._records),
                "registered_tools": sorted(self._registered_tool_names),
                "plugins": [r.to_dict() for r in self._records.values()],
            }

    def list_plugins(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in self._records.values()]

    def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable a plugin, persist state, and hot-reload."""
        if not plugin_id:
            raise ValueError("plugin_id is required.")
        with self._lock:
            if enabled:
                self._disabled_ids.discard(plugin_id)
            else:
                self._disabled_ids.add(plugin_id)
            self._save_state()
        return self.reload_plugins()

    def create_user_plugin(
        self,
        plugin_id: str,
        code: str,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Validate, save, and immediately hot-load a single-file user plugin."""
        pid = (plugin_id or "").strip().lower()
        if not _PLUGIN_ID_RE.match(pid):
            raise ValueError(
                "Invalid plugin_id. Use lowercase letters, digits, and underscores (2-41 chars, starting with a letter)."
            )
        _validate_plugin_source(code)

        self._user_dir.mkdir(parents=True, exist_ok=True)
        target = self._user_dir / f"{pid}.py"
        if target.exists() and not overwrite:
            raise ValueError(f"Plugin '{pid}' already exists. Pass overwrite=True to replace it.")
        target.write_text(code, encoding="utf-8")
        res = self.reload_plugins()
        record = next((p for p in res["plugins"] if p["id"] == pid), None)
        return {"plugin": record, "reload": res}

    def delete_user_plugin(self, plugin_id: str) -> dict[str, Any]:
        """Delete a user plugin file (refuses deleting built-in plugins) and hot-reload."""
        pid = (plugin_id or "").strip()
        with self._lock:
            rec = self._records.get(pid)
            if rec is not None and rec.source == "builtin":
                raise ValueError(f"Built-in plugin '{pid}' cannot be deleted (disable it instead).")
        target = self._user_dir / f"{pid}.py"
        if not target.exists():
            raise FileNotFoundError(f"User plugin '{pid}' not found.")
        target.unlink()
        with self._lock:
            self._disabled_ids.discard(pid)
            self._save_state()
        return self.reload_plugins()


_manager_lock = threading.Lock()
_manager_instance: HotDropPluginManager | None = None


def get_plugin_manager(
    builtin_dir: Path | None = None,
    user_dir: Path | None = None,
    state_path: Path | None = None,
    registry: ToolRegistry | None = None,
) -> HotDropPluginManager:
    """Return the global HotDropPluginManager singleton."""
    global _manager_instance
    with _manager_lock:
        if _manager_instance is None:
            _manager_instance = HotDropPluginManager(
                builtin_dir=builtin_dir,
                user_dir=user_dir,
                state_path=state_path,
                registry=registry,
            )
        else:
            if user_dir is not None:
                _manager_instance._user_dir = Path(user_dir)
            if state_path is not None:
                _manager_instance._state_path = Path(state_path)
                _manager_instance._load_state()
            if builtin_dir is not None:
                _manager_instance._builtin_dir = Path(builtin_dir)
            if registry is not None:
                _manager_instance.attach_registry(registry)
        return _manager_instance


def reset_plugin_manager(
    builtin_dir: Path | None = None,
    user_dir: Path | None = None,
    state_path: Path | None = None,
    registry: ToolRegistry | None = None,
) -> HotDropPluginManager:
    """Replace and return a fresh HotDropPluginManager singleton (useful for tests)."""
    global _manager_instance
    with _manager_lock:
        _manager_instance = HotDropPluginManager(
            builtin_dir=builtin_dir,
            user_dir=user_dir,
            state_path=state_path,
            registry=registry,
        )
        return _manager_instance
