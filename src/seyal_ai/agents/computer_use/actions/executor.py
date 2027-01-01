"""
Seyal AI Computer-Use Action Executor.
Dispatches atomic computer actions on Windows OS with safety boundaries.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from seyal_ai.agents.computer_use.control_config import (
    get_active_computer_control_config,
)
from seyal_ai.agents.computer_use.protocol import ActionType, ComputerAction
from seyal_ai.utils.logging import get_logger

from .geometry import (
    clamp_coordinates,
    enable_windows_dpi_awareness,
    get_screen_bounds,
)
from .keyboard import (
    execute_clipboard_paste,
    execute_hotkey,
    execute_key_press,
    execute_type_text,
)
from .mouse import (
    execute_click,
    execute_double_click,
    execute_middle_click,
    execute_mouse_drag,
    execute_mouse_move,
    execute_mouse_scroll,
    execute_right_click,
)
from .windows import (
    bring_window_to_foreground,
    execute_focus_window,
    execute_open_app,
    execute_screenshot,
    execute_switch_window,
    execute_window_close,
    execute_window_maximize,
    execute_window_minimize,
)

log = get_logger("agents.computer_use.actions.executor")


class ComputerActionExecutor:
    """Executes atomic computer actions on Windows OS with safety boundaries."""

    def __init__(
        self,
        smooth_mouse: bool = False,
        control_config: dict[str, Any] | None = None,
    ) -> None:
        self._smooth_mouse = smooth_mouse
        self._control_config: dict[str, Any] = dict(control_config) if control_config else get_active_computer_control_config()
        self._last_ai_cursor_pos: tuple[int, int] | None = None
        self._screen_min_x = 0
        self._screen_min_y = 0
        self._screen_width = 1920
        self._screen_height = 1080
        enable_windows_dpi_awareness()
        self._refresh_screen_geometry()

    @property
    def control_config(self) -> dict[str, Any]:
        return dict(self._control_config)

    def apply_control_config(self, config: dict[str, Any]) -> None:
        """Apply live computer-control settings (cursor speed, keystroke delay, takeover guard)."""
        self._control_config.update(config)
        speed = str(self._control_config.get("cursorGlideSpeed", "natural")).lower()
        self._smooth_mouse = speed != "instant"

    def _effective_control_config(self) -> dict[str, Any]:
        live = get_active_computer_control_config()
        merged = {**live, **self._control_config}
        # Always pick up latest updates pushed through settings API
        merged.update(live)
        return merged

    def reset_takeover_tracker(self) -> None:
        """Clear tracked cursor position at the start of a new autonomous task."""
        self._last_ai_cursor_pos = None

    def _get_physical_cursor_pos(self) -> tuple[int, int] | None:
        try:
            import ctypes
            import platform

            if platform.system() == "Windows":
                from ctypes import wintypes

                pt = wintypes.POINT()
                if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                    return (int(pt.x), int(pt.y))
        except Exception:
            pass
        try:
            import pyautogui

            pos = pyautogui.position()
            return (int(pos.x), int(pos.y))
        except Exception:
            return None

    def check_user_mouse_takeover(self, threshold_px: int = 80) -> bool:
        """Return True if the physical mouse moved significantly since the last AI cursor move."""
        cfg = self._effective_control_config()
        if not cfg.get("autoPauseOnUserMouseMove", True):
            return False
        if self._last_ai_cursor_pos is None:
            return False
        current = self._get_physical_cursor_pos()
        if current is None:
            return False
        dx = abs(current[0] - self._last_ai_cursor_pos[0])
        dy = abs(current[1] - self._last_ai_cursor_pos[1])
        if (dx * dx + dy * dy) >= (threshold_px * threshold_px):
            log.warning(
                "Physical mouse takeover detected: AI placed cursor at %s, now at %s",
                self._last_ai_cursor_pos,
                current,
            )
            return True
        return False

    def _refresh_screen_geometry(self) -> None:
        """Update cached screen dimensions, supporting virtual desktop bounds on Windows."""
        vx, vy, w, h = get_screen_bounds()
        self._screen_min_x = vx
        self._screen_min_y = vy
        self._screen_width = w
        self._screen_height = h

    @property
    def screen_dimensions(self) -> tuple[int, int]:
        return (self._screen_width, self._screen_height)

    @property
    def virtual_screen_bounds(self) -> tuple[int, int, int, int]:
        return (self._screen_min_x, self._screen_min_y, self._screen_width, self._screen_height)

    def _clamp_coordinates(
        self,
        x: int | None,
        y: int | None,
        min_x: int | None = None,
        min_y: int | None = None,
    ) -> tuple[int, int]:
        """Ensure coordinates fall strictly within screen bounds."""
        self._refresh_screen_geometry()
        effective_min_x = (
            min_x
            if min_x is not None
            else (self._screen_min_x if (x is not None and x < 0 and self._screen_min_x < 0) else 0)
        )
        effective_min_y = (
            min_y
            if min_y is not None
            else (self._screen_min_y if (y is not None and y < 0 and self._screen_min_y < 0) else 0)
        )
        return clamp_coordinates(
            x, y, self._screen_width, self._screen_height, min_x=effective_min_x, min_y=effective_min_y
        )

    async def execute(self, action: ComputerAction) -> dict[str, Any]:
        """Execute a ComputerAction asynchronously."""
        log.info("Executing computer action: %s", action.action_type)
        start_time = time.perf_counter()
        res: dict[str, Any]

        try:
            # Enforce Safety Guardrails (Protected apps, blacklisted paths, self-kill prevention)
            from seyal_ai.security.guardrails import get_safety_guardrails
            is_safe, safety_reason = get_safety_guardrails().check_action_safety(action)
            if not is_safe:
                log.warning("Action '%s' blocked by safety guardrail: %s", action.action_type, safety_reason)
                return {
                    "success": False,
                    "error": safety_reason,
                    "action": str(action.action_type),
                    "blocked_by_safety": True,
                    "elapsed_seconds": 0.0,
                }

            match action.action_type:
                case ActionType.CLICK:
                    res = await self._click(action)
                case ActionType.DOUBLE_CLICK:
                    res = await self._double_click(action)
                case ActionType.RIGHT_CLICK:
                    res = await self._right_click(action)
                case ActionType.MIDDLE_CLICK:
                    res = await self._middle_click(action)
                case ActionType.MOUSE_MOVE:
                    res = await self._mouse_move(action)
                case ActionType.MOUSE_DRAG:
                    res = await self._mouse_drag(action)
                case ActionType.MOUSE_SCROLL:
                    res = await self._mouse_scroll(action)
                case ActionType.TYPE_TEXT:
                    res = await self._type_text(action)
                case ActionType.CLIPBOARD_PASTE:
                    res = await self._clipboard_paste(action)
                case ActionType.KEY_PRESS:
                    res = await self._key_press(action)
                case ActionType.HOTKEY:
                    res = await self._hotkey(action)
                case ActionType.OPEN_APP:
                    res = await self._open_app(action)
                case ActionType.FOCUS_WINDOW:
                    res = await self._focus_window(action)
                case ActionType.SWITCH_WINDOW:
                    res = await self._switch_window(action)
                case ActionType.WINDOW_MINIMIZE:
                    res = await self._window_minimize(action)
                case ActionType.WINDOW_MAXIMIZE:
                    res = await self._window_maximize(action)
                case ActionType.WINDOW_CLOSE:
                    res = await self._window_close(action)
                case ActionType.WAIT:
                    await asyncio.sleep(max(0.1, min(action.seconds, 30.0)))
                    res = {"status": "waited", "seconds": action.seconds}
                case ActionType.INSPECT_SCREEN | ActionType.SCREENSHOT:
                    res = await self._screenshot(action)
                case ActionType.ASK_USER | ActionType.FINISH:
                    res = {"status": str(action.action_type)}
                case _:
                    res = {"status": "unsupported", "action": str(action.action_type)}

            elapsed = time.perf_counter() - start_time
            res["elapsed_seconds"] = round(elapsed, 3)
            res.setdefault("success", True)

            # Record last AI cursor position after successful pointer movement for takeover detection
            if res.get("success") and action.action_type in (
                ActionType.CLICK,
                ActionType.DOUBLE_CLICK,
                ActionType.RIGHT_CLICK,
                ActionType.MIDDLE_CLICK,
                ActionType.MOUSE_MOVE,
                ActionType.MOUSE_DRAG,
            ):
                if "x" in res and "y" in res:
                    self._last_ai_cursor_pos = (int(res["x"]), int(res["y"]))
                elif "to" in res and isinstance(res["to"], tuple) and len(res["to"]) == 2:
                    self._last_ai_cursor_pos = (int(res["to"][0]), int(res["to"][1]))

            return res

        except Exception as err:
            log.exception("Failed executing action %s: %s", action.action_type, err)
            elapsed = time.perf_counter() - start_time
            return {
                "success": False,
                "error": str(err),
                "action": str(action.action_type),
                "elapsed_seconds": round(elapsed, 3),
            }

    # Backward-compatible convenience delegates
    async def _click(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_click(action, self._clamp_coordinates, self._smooth_mouse, cursor_glide_speed=speed)

    async def _double_click(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_double_click(action, self._clamp_coordinates, cursor_glide_speed=speed)

    async def _right_click(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_right_click(action, self._clamp_coordinates, cursor_glide_speed=speed)

    async def _middle_click(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_middle_click(action, self._clamp_coordinates, cursor_glide_speed=speed)

    async def _mouse_move(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_mouse_move(action, self._clamp_coordinates, self._smooth_mouse, cursor_glide_speed=speed)

    async def _mouse_drag(self, action: ComputerAction) -> dict[str, Any]:
        speed = str(self._effective_control_config().get("cursorGlideSpeed", "natural"))
        return await execute_mouse_drag(action, self._clamp_coordinates, cursor_glide_speed=speed)

    async def _mouse_scroll(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_mouse_scroll(action, self._clamp_coordinates)

    async def _type_text(self, action: ComputerAction) -> dict[str, Any]:
        delay_ms = int(self._effective_control_config().get("keystrokeDelayMs", 35))
        return await execute_type_text(action, keystroke_delay_ms=delay_ms)

    async def _key_press(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_key_press(action)

    async def _hotkey(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_hotkey(action)

    async def _clipboard_paste(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_clipboard_paste(action)

    async def _open_app(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_open_app(action)

    async def _bring_window_to_foreground(self, query: str) -> bool:
        return await bring_window_to_foreground(query)

    async def _focus_window(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_focus_window(action)

    async def _switch_window(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_switch_window(action)

    async def _window_minimize(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_window_minimize(action)

    async def _window_maximize(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_window_maximize(action)

    async def _window_close(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_window_close(action)

    async def _screenshot(self, action: ComputerAction) -> dict[str, Any]:
        return await execute_screenshot(action)
