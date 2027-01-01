"""
Seyal AI Universal Undo Tool.

Lets voice and agent workflows revert the last reversible file/system change
or inspect recent undoable actions.
"""

from __future__ import annotations

from typing import Any

from seyal_ai.services.undo_stack import get_undo_stack
from seyal_ai.tools.base import BaseTool, RiskLevel, TargetDevice, ToolResult


class UndoLastActionTool(BaseTool):
    """Revert the most recent reversible Seyal AI file or system action."""

    @property
    def name(self) -> str:
        return "undo_last_action"

    @property
    def description(self) -> str:
        return (
            "Undo the most recent reversible file or system action performed by Seyal AI "
            "(file create, edit, rename, move, copy, folder create, file delete, volume, or brightness change), "
            "or list recent actions that can be undone."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["undo", "list"],
                    "description": "Use 'undo' to revert the last action or 'list' to view recent undoable actions.",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "Maximum number of actions to show when action='list' (default: 5).",
                },
            },
            "required": [],
        }

    @property
    def category(self) -> str:
        return "system"

    @property
    def risk_level(self) -> RiskLevel:
        return RiskLevel.LOW

    @property
    def target_device(self) -> TargetDevice:
        return TargetDevice.LAPTOP

    async def execute(
        self,
        action: str = "undo",
        limit: int = 5,
        **kwargs: Any,
    ) -> ToolResult:
        stack = get_undo_stack()
        normalized = (action or "undo").strip().lower()

        if normalized == "list":
            safe_limit = max(1, min(20, int(limit or 5)))
            actions = stack.list_actions(limit=safe_limit)
            if not actions:
                return ToolResult.ok(
                    "There are no recent reversible actions to undo.",
                    actions=[],
                    count=0,
                )
            lines = [f"{idx}. {item['label']}" for idx, item in enumerate(actions, start=1)]
            return ToolResult.ok(
                "Recent reversible actions:\n" + "\n".join(lines),
                actions=actions,
                count=len(actions),
            )

        res = await stack.undo_last()
        return ToolResult.ok(str(res.get("message", "Done.")), **res)
