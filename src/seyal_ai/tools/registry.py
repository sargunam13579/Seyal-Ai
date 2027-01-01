"""
Seyal AI Tool Registry.

Discovers, registers, and manages all available tools. Provides tool lookup
by name and generates schemas for the LLM's function calling interface.
"""

from __future__ import annotations

from seyal_ai.llm.providers.base import ToolSchema
from seyal_ai.tools.base import BaseTool, TargetDevice
from seyal_ai.utils.logging import get_logger

log = get_logger("tools.registry")


class ToolRegistry:
    """
    Central registry for all Seyal AI tools.

    Tools are registered at startup and looked up by name when the LLM
    requests a function call.
    """

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        """
        Register a tool in the registry.

        Raises ValueError if a tool with the same name is already registered.
        """
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool
        log.debug("Registered tool: %s (%s)", tool.name, tool.category)

    def register_many(self, tools: list[BaseTool]) -> None:
        """Register multiple tools at once."""
        for tool in tools:
            self.register(tool)

    def unregister(self, name: str) -> bool:
        """Remove a tool from the registry by name if present."""
        removed = self._tools.pop(name, None) is not None
        if removed:
            log.debug("Unregistered tool: %s", name)
        return removed

    def unregister_by_category(self, category: str) -> int:
        """Remove all tools belonging to *category* and return count removed."""
        to_remove = [name for name, tool in self._tools.items() if tool.category == category]
        for name in to_remove:
            self._tools.pop(name, None)
        if to_remove:
            log.debug("Unregistered %d tool(s) from category '%s'", len(to_remove), category)
        return len(to_remove)

    def get(self, name: str) -> BaseTool | None:
        """Look up a tool by name."""
        return self._tools.get(name)

    def get_or_raise(self, name: str) -> BaseTool:
        """Look up a tool by name, raising KeyError if not found."""
        tool = self._tools.get(name)
        if tool is None:
            raise KeyError(f"Tool '{name}' not found in registry")
        return tool

    def list_tools(
        self,
        category: str | None = None,
        categories: set[str] | list[str] | None = None,
        target_device: TargetDevice | None = None,
    ) -> list[BaseTool]:
        """
        List all registered tools, optionally filtered.

        Args:
            category: Filter by single tool category (e.g., 'system', 'files').
            categories: Filter by multiple tool categories.
            target_device: Filter by target device.
        """
        tools = list(self._tools.values())
        if category:
            tools = [t for t in tools if t.category == category]
        elif categories:
            cat_filter = set(categories)
            tools = [t for t in tools if t.category in cat_filter]
        if target_device:
            tools = [
                t
                for t in tools
                if t.target_device == target_device or t.target_device == TargetDevice.ANY
            ]
        return tools

    def get_schemas(
        self,
        category: str | None = None,
        categories: set[str] | list[str] | None = None,
        target_device: TargetDevice | None = None,
    ) -> list[ToolSchema]:
        """
        Generate LLM-compatible tool schemas for function calling.

        Args:
            category: Filter by a single category.
            categories: Filter by multiple categories.
            target_device: Filter by target device.

        Returns:
            List of ToolSchema objects ready for the LLM.
        """
        tools = self.list_tools(
            category=category,
            categories=categories,
            target_device=target_device,
        )
        return [
            ToolSchema(
                name=tool.name,
                description=tool.description,
                parameters=tool.parameters,
            )
            for tool in tools
        ]

    @property
    def tool_names(self) -> list[str]:
        """List all registered tool names."""
        return list(self._tools.keys())

    @property
    def count(self) -> int:
        """Number of registered tools."""
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __repr__(self) -> str:
        return f"<ToolRegistry(tools={self.count})>"
