"""
Seyal AI Logging System.

Provides structured, colored console output and file logging using Python's
built-in logging module enhanced with Rich for beautiful terminal output.
"""

from __future__ import annotations

import contextlib
import logging
import sys
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler
from rich.theme import Theme

if sys.platform == "win32":
    reconfig_out = getattr(sys.stdout, "reconfigure", None)
    if callable(reconfig_out):
        with contextlib.suppress(Exception):
            reconfig_out(encoding="utf-8", errors="replace")
    reconfig_err = getattr(sys.stderr, "reconfigure", None)
    if callable(reconfig_err):
        with contextlib.suppress(Exception):
            reconfig_err(encoding="utf-8", errors="replace")

SEYAL_AI_THEME = Theme(
    {
        "seyal_ai.info": "cyan",
        "seyal_ai.success": "bold green",
        "seyal_ai.warning": "bold yellow",
        "seyal_ai.error": "bold red",
        "seyal_ai.tool": "bold magenta",
        "seyal_ai.thinking": "dim italic",
        "seyal_ai.user": "bold white",
        "seyal_ai.agent": "bold cyan",
        "seyal_ai.system": "dim white",
    }
)

console = Console(theme=SEYAL_AI_THEME, safe_box=True, legacy_windows=False)

# ---------------------------------------------------------------------------
# Logger setup
# ---------------------------------------------------------------------------

_configured = False
_file_configured = False


def setup_logging(
    level: str = "INFO",
    log_file: str | Path | None = None,
) -> logging.Logger:
    """
    Configure the Seyal AI logging system.

    Args:
        level: Log level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
        log_file: Optional path to a log file for persistent logging.

    Returns:
        The root 'seyal_ai' logger instance.
    """
    global _configured, _file_configured
    log_level = getattr(logging, level.upper(), logging.INFO)
    logger = logging.getLogger("seyal_ai")

    if not _configured:
        logger.setLevel(log_level)
        logger.propagate = False

        # --- Rich console handler (beautiful terminal output) ---
        rich_handler = RichHandler(
            console=console,
            show_time=True,
            show_path=False,
            rich_tracebacks=True,
            tracebacks_show_locals=True,
            markup=True,
            log_time_format="[%H:%M:%S]",
        )
        rich_handler.setLevel(log_level)
        rich_handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(rich_handler)
        _configured = True

    # --- File handler (attach even if get_logger() initialized console earlier at import time) ---
    if log_file and not _file_configured:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
        _file_configured = True

    # Suppress noisy third-party loggers
    for noisy in ("httpx", "httpcore", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logger.debug("Seyal AI logging initialized (level=%s)", level)
    return logger


def get_logger(name: str = "seyal_ai") -> logging.Logger:
    """
    Get a child logger under the 'seyal_ai' namespace.

    Usage:
        log = get_logger(__name__)
        log.info("Something happened")
    """
    if not _configured:
        setup_logging()
    if name.startswith("seyal_ai."):
        return logging.getLogger(name)
    return logging.getLogger(f"seyal_ai.{name}")


# ---------------------------------------------------------------------------
# Pretty-print helpers used by the CLI and UI
# ---------------------------------------------------------------------------


def print_user(text: str) -> None:
    """Print a user message to the console."""
    console.print(f"[seyal_ai.user]You:[/] {text}")


def print_agent(text: str) -> None:
    """Print an agent (Seyal AI) response to the console."""
    console.print(f"[seyal_ai.agent]Seyal AI:[/] {text}")


def print_thinking(text: str) -> None:
    """Print a thinking/reasoning step (dimmed)."""
    console.print(f"[seyal_ai.thinking]  💭 {text}[/]")


def print_tool(tool_name: str, status: str = "executing") -> None:
    """Print a tool execution notification."""
    icon = "⚡" if status == "executing" else "✅" if status == "done" else "❌"
    console.print(f"[seyal_ai.tool]  {icon} Tool: {tool_name} ({status})[/]")


def print_system(text: str) -> None:
    """Print a system message (dimmed)."""
    console.print(f"[seyal_ai.system]  ℹ {text}[/]")


def print_error(text: str) -> None:
    """Print an error message."""
    console.print(f"[seyal_ai.error]  ✖ Error: {text}[/]")


def print_success(text: str) -> None:
    """Print a success message."""
    console.print(f"[seyal_ai.success]  ✔ {text}[/]")


def print_warning(text: str) -> None:
    """Print a warning message."""
    console.print(f"[seyal_ai.warning]  ⚠ {text}[/]")
