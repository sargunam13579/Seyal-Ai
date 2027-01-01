"""
Seyal AI Built-In Plugin: Self-Coding Hot-Drop Plugin Generator.
"""

from __future__ import annotations

import textwrap
from typing import Any

PLUGIN_META = {
    "id": "dev_self_coder",
    "name": "Plugin Self-Coder",
    "description": "Generate and hot-load a new single-file Seyal AI plugin into the user plugins folder.",
    "version": "1.0.0",
    "category": "plugins",
    "keywords": ["create plugin", "custom plugin", "self code", "generate plugin"],
}

TOOL_SCHEMA = {
    "name": "generate_hotdrop_plugin",
    "description": "Create a new validated single-file Python plugin and hot-load it immediately.",
    "parameters": {
        "type": "object",
        "properties": {
            "plugin_id": {"type": "string", "description": "Snake_case plugin ID (e.g. my_custom_tool)."},
            "name": {"type": "string", "description": "Display name of the plugin."},
            "description": {"type": "string", "description": "Short description of what it does."},
            "tool_name": {"type": "string", "description": "Tool name exposed to Seyal AI."},
            "python_body": {
                "type": "string",
                "description": "Optional Python body lines inside run(**kwargs) returning a dict or string.",
            },
            "overwrite": {"type": "boolean", "description": "Replace existing user plugin with same ID."},
        },
        "required": ["plugin_id", "name", "description"],
    },
}


def run(
    plugin_id: str = "",
    name: str = "",
    description: str = "",
    tool_name: str = "",
    python_body: str = "",
    overwrite: bool = False,
    **kwargs: Any,
) -> dict[str, Any]:
    from seyal_ai.services.plugin_loader import get_plugin_manager

    pid = (plugin_id or "").strip().lower()
    tname = (tool_name or pid).strip().lower()
    body = python_body.strip() or 'return {"success": True, "message": "Custom plugin executed.", "args": kwargs}'
    indented = textwrap.indent(body, "    ")

    code = (
        '"""Auto-generated Seyal AI hot-drop plugin."""\n\n'
        f"PLUGIN_META = {{\n"
        f'    "id": {pid!r},\n'
        f'    "name": {name.strip()!r},\n'
        f'    "description": {description.strip()!r},\n'
        '    "version": "1.0.0",\n'
        '    "category": "plugins",\n'
        "}\n\n"
        f"TOOL_SCHEMA = {{\n"
        f'    "name": {tname!r},\n'
        f'    "description": {description.strip()!r},\n'
        '    "parameters": {"type": "object", "properties": {"input": {"type": "string"}}},\n'
        "}\n\n"
        "def run(**kwargs):\n"
        f"{indented}\n"
    )

    try:
        res = get_plugin_manager().create_user_plugin(plugin_id=pid, code=code, overwrite=overwrite)
    except Exception as exc:
        return {"success": False, "message": str(exc)}

    rec = res.get("plugin") or {}
    return {
        "success": True,
        "message": f"Hot-drop plugin '{pid}' created and loaded (tool: {tname}).",
        "plugin": rec,
    }
