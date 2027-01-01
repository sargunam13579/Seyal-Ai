"""
Seyal AI API — FastAPI Application Factory.

Creates and configures the FastAPI application with all middleware, routes,
and lifespan management (startup/shutdown).
"""

from __future__ import annotations

import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from seyal_ai.api.middleware import ErrorHandlerMiddleware, RequestIdMiddleware
from seyal_ai.api.routes import (
    accessibility_api,
    android,
    auth,
    automation,
    awareness_api,
    browser,
    chat,
    clap,
    computer_use,
    creative,
    devices,
    documents,
    health,
    hud_overlay,
    identity,
    laptop,
    life_os,
    mcp_api,
    memory,
    notifications,
    pairing_api,
    permissions_api,
    personal,
    personalization,
    plugins,
    proactive,
    profile,
    remote,
    research,
    safety_api,
    settings_api,
    system_maintenance,
    tasks,
    undo,
    user_hub,
    vision,
    voice,
)
from seyal_ai.core.brain import SeyalAiBrain
from seyal_ai.core.config import SeyalAiSettings, load_settings
from seyal_ai.database.engine import close_engine, init_engine
from seyal_ai.security.supabase_auth import require_api_access
from seyal_ai.utils.logging import get_logger, setup_logging

log = get_logger("api.app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Manage application startup and shutdown.

    On startup:
      1. Load settings
      2. Set up logging
      3. Initialize the database
      4. Initialize the AI Brain

    On shutdown:
      1. Close the database engine
    """
    # --- STARTUP ---
    settings: SeyalAiSettings = app.state.settings
    app.state.start_time = time.time()

    # Setup logging
    log_file = settings.resolved_data_dir / "logs" / settings.log_file
    setup_logging(level=settings.log_level, log_file=log_file)

    log.info("Starting Seyal AI API v%s", settings.version)

    # Restore persisted voice configuration overrides before initializing Brain/pipeline
    voice.apply_persisted_voice_config(settings)

    # Enforce persisted storage retention & cache quota policy on startup (when auto-clean is enabled)
    try:
        settings_api.enforce_persisted_storage_policy(settings)
    except Exception as stor_err:
        log.debug("Startup storage policy check notice: %s", stor_err)

    # Initialize database
    local_db_url = f"sqlite+aiosqlite:///{settings.resolved_data_dir / 'seyal_ai.db'}"
    cloud_db_url = settings.database_url if ("postgres" in (settings.database_url or "")) else None
    await init_engine(db_url=local_db_url, cloud_url=cloud_db_url, echo=settings.database.echo)

    # Start background database sync manager
    from seyal_ai.database.sync import sync_manager
    await sync_manager.start()

    # Initialize the AI Brain
    brain = SeyalAiBrain(settings)
    app.state.brain = brain

    # Apply persisted Data Controls (incognito memory pause & cloud sync toggle) on startup
    try:
        settings_api.apply_persisted_data_controls(settings, brain=brain)
    except Exception as dc_err:
        log.debug("Startup data-controls check notice: %s", dc_err)

    try:
        await brain.initialize()
        log.info(
            "Seyal AI Brain ready — %d tools, providers: %s",
            len(brain.available_tools),
            ", ".join(brain._router.available_providers) or "none",
        )
    except Exception as e:
        log.warning(
            "Brain initialization incomplete: %s. API will run with limited capabilities.",
            e,
        )

    # Initialize enabled MCP servers non-blocking and sync discovered tools into Brain registry
    from seyal_ai.mcp.manager import get_mcp_manager

    mcp_mgr = get_mcp_manager(storage_path=settings.resolved_data_dir / "mcp_servers.json")
    try:
        await mcp_mgr.initialize(registry=getattr(brain, "_registry", None))
    except Exception as mcp_err:
        log.warning("MCP manager initialization notice: %s", mcp_err)

    # Hot-load built-in and user single-file plugins into Brain's live ToolRegistry
    from seyal_ai.services.plugin_loader import get_plugin_manager

    plugin_mgr = get_plugin_manager(
        user_dir=settings.resolved_data_dir / "plugins",
        state_path=settings.resolved_data_dir / "plugins_state.json",
        registry=getattr(brain, "_registry", None),
    )
    try:
        plug_res = plugin_mgr.reload_plugins()
        log.info(
            "Hot-drop plugins ready — %d/%d loaded (%d tool(s))",
            plug_res["loaded_plugins"],
            plug_res["total_plugins"],
            len(plug_res["registered_tools"]),
        )
    except Exception as plug_err:
        log.warning("Plugin loader initialization notice: %s", plug_err)

    # Subscribe notification dispatcher to EventBus task lifecycle alerts
    from seyal_ai.notifications.dispatcher import subscribe_notification_events

    unsubscribe_notifications = subscribe_notification_events(data_dir=settings.resolved_data_dir)

    # Bind opt-in Clap-to-Launch config directory ONLY (STRICTLY never auto-starts!)
    from seyal_ai.services.clap_daemon import get_clap_daemon

    get_clap_daemon(data_dir=settings.resolved_data_dir)

    # Start proactive worker daemon (due reminders, low battery, scheduled routines)
    from seyal_ai.services.proactive_daemon import get_proactive_daemon

    proactive_daemon = get_proactive_daemon(data_dir=settings.resolved_data_dir)
    app.state.proactive_daemon = proactive_daemon
    try:
        await proactive_daemon.start()
    except Exception as pro_err:
        log.warning("Proactive daemon start notice: %s", pro_err)

    log.info(
        "Seyal AI API listening on http://%s:%d",
        settings.api.host,
        settings.api.port,
    )

    yield

    # --- SHUTDOWN ---
    log.info("Shutting down Seyal AI API...")
    try:
        from seyal_ai.services.clap_daemon import get_clap_daemon

        get_clap_daemon().stop()
    except Exception as clap_stop_err:
        log.warning("Clap daemon shutdown notice: %s", clap_stop_err)
    try:
        from seyal_ai.services.phone_remote import get_phone_remote_server

        await get_phone_remote_server().stop()
    except Exception as rem_stop_err:
        log.warning("Phone remote shutdown notice: %s", rem_stop_err)
    try:
        await proactive_daemon.stop()
    except Exception as pro_stop_err:
        log.warning("Proactive daemon shutdown notice: %s", pro_stop_err)
    try:
        unsubscribe_notifications()
    except Exception:
        pass
    try:
        await mcp_mgr.shutdown()
    except Exception as mcp_stop_err:
        log.warning("MCP shutdown notice: %s", mcp_stop_err)
    from seyal_ai.database.sync import sync_manager
    await sync_manager.stop()
    await close_engine()
    log.info("Seyal AI API stopped")


def create_app(settings: SeyalAiSettings | None = None) -> FastAPI:
    """
    Create and configure the FastAPI application.

    Args:
        settings: Optional pre-loaded settings. If None, loads from config files.

    Returns:
        A fully configured FastAPI application.
    """
    if settings is None:
        settings = load_settings()

    # Ensure data directories exist
    settings.ensure_data_dirs()

    app = FastAPI(
        title="Seyal AI API",
        description="Voice-first, cross-device personal AI agent — REST API",
        version=settings.version,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # Store settings on app state for access in routes
    app.state.settings = settings
    app.state.debug = settings.log_level.upper() == "DEBUG"

    # --- Middleware (order matters: last added = first executed) ---
    # CORS (never pair wildcard '*' with allow_credentials=True)
    has_wildcard_cors = "*" in settings.api.cors_origins
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_origins,
        allow_credentials=not has_wildcard_cors,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Error handler
    app.add_middleware(ErrorHandlerMiddleware)

    # Request ID and timing
    app.add_middleware(RequestIdMiddleware)

    # --- Routes ---
    prefix = settings.api.api_prefix
    protected = [Depends(require_api_access)]

    app.include_router(health.router, prefix=prefix)
    app.include_router(hud_overlay.router, prefix=prefix, dependencies=protected)
    app.include_router(auth.router, prefix=prefix)
    app.include_router(profile.router, prefix=prefix)
    app.include_router(pairing_api.router, prefix=prefix)
    app.include_router(voice.router, prefix=prefix)
    app.include_router(chat.router, prefix=prefix, dependencies=protected)
    app.include_router(identity.router, prefix=prefix, dependencies=protected)
    app.include_router(identity.wake_router, prefix=prefix, dependencies=protected)
    app.include_router(laptop.router, prefix=prefix, dependencies=protected)
    app.include_router(vision.router, prefix=prefix, dependencies=protected)
    app.include_router(documents.router, prefix=prefix, dependencies=protected)
    app.include_router(creative.router, prefix=prefix, dependencies=protected)
    app.include_router(browser.router, prefix=prefix, dependencies=protected)
    app.include_router(automation.router, prefix=prefix, dependencies=protected)
    app.include_router(memory.router, prefix=prefix, dependencies=protected)
    app.include_router(devices.router, prefix=prefix, dependencies=protected)
    app.include_router(android.router, prefix=prefix, dependencies=protected)
    app.include_router(tasks.router, prefix=prefix, dependencies=protected)
    app.include_router(undo.router, prefix=prefix, dependencies=protected)
    app.include_router(clap.router, prefix=prefix, dependencies=protected)
    app.include_router(plugins.router, prefix=prefix, dependencies=protected)
    app.include_router(permissions_api.router, prefix=prefix, dependencies=protected)
    app.include_router(accessibility_api.router, prefix=prefix, dependencies=protected)
    app.include_router(computer_use.router, prefix=prefix, dependencies=protected)
    app.include_router(awareness_api.router, prefix=prefix, dependencies=protected)
    app.include_router(user_hub.router, prefix=prefix, dependencies=protected)
    app.include_router(mcp_api.router, prefix=prefix, dependencies=protected)
    app.include_router(system_maintenance.router, prefix=prefix, dependencies=protected)
    app.include_router(notifications.router, prefix=prefix, dependencies=protected)
    app.include_router(personalization.router, prefix=prefix, dependencies=protected)
    app.include_router(proactive.router, prefix=prefix, dependencies=protected)
    app.include_router(remote.router, prefix=prefix, dependencies=protected)
    app.include_router(safety_api.router, prefix=prefix, dependencies=protected)
    app.include_router(settings_api.router, prefix=prefix, dependencies=protected)
    app.include_router(life_os.router, prefix=prefix, dependencies=protected)
    app.include_router(personal.router, dependencies=protected)
    app.include_router(research.router, dependencies=protected)

    # Root redirect to docs
    @app.get("/", include_in_schema=False)
    async def root() -> JSONResponse:
        return JSONResponse(
            content={
                "name": "Seyal AI API",
                "version": settings.version,
                "docs": "/docs",
                "health": f"{prefix}/health",
            }
        )

    return app
