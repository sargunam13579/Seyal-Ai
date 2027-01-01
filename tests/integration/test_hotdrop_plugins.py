"""
Integration tests for Seyal AI Hot-Drop Single-File Plugin Engine (Feature #7).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import plugins as plugin_routes
from seyal_ai.core.orchestrator import is_autonomous_tool_goal, resolve_relevant_categories
from seyal_ai.plugins.builtin import (
    data_analyst,
    diagram_builder,
    game_updater_hub,
    knowledge_notes,
    meeting_notes,
    project_architect,
    social_messenger,
    task_tracker,
    travel_flight_finder,
    workspace_briefing,
)
from seyal_ai.services.plugin_loader import reset_plugin_manager
from seyal_ai.tools.registry import ToolRegistry
from seyal_ai.tools.system.plugin_tools import ManagePluginsTool

EXPECTED_BUILTIN_TOOLS = {
    "send_social_message",
    "manage_meeting_notes",
    "search_flights_and_travel",
    "google_workspace_hub",
    "check_game_and_app_updates",
    "generate_hotdrop_plugin",
    "analyze_tabular_data",
    "generate_diagram",
    "manage_knowledge_vault",
    "scaffold_project_structure",
    "manage_task_board",
}


def test_builtin_plugins_discover_and_load(tmp_path: Path) -> None:
    reg = ToolRegistry()
    mgr = reset_plugin_manager(
        user_dir=tmp_path / "plugins",
        state_path=tmp_path / "plugins_state.json",
        registry=reg,
    )
    res = mgr.reload_plugins()
    assert res["loaded_plugins"] == 11
    assert EXPECTED_BUILTIN_TOOLS.issubset(set(reg.tool_names))


@pytest.mark.asyncio
async def test_user_hotdrop_plugin_syntax_isolation_and_toggle(tmp_path: Path) -> None:
    reg = ToolRegistry()
    user_dir = tmp_path / "plugins"
    user_dir.mkdir()
    state_path = tmp_path / "plugins_state.json"

    # Drop a broken plugin next to a healthy plugin
    (user_dir / "broken_demo.py").write_text("def oops(:\n    pass\n", encoding="utf-8")
    good_code = (
        'PLUGIN_META = {"id": "greet_demo", "name": "Greet Demo", "description": "Says vanakkam"}\n'
        'TOOL_SCHEMA = {"name": "vanakkam_tool", "description": "Greet user", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}}}\n'
        'def run(name="sago", **kwargs):\n'
        '    return {"success": True, "message": f"Vanakkam {name}!"}\n'
    )
    mgr = reset_plugin_manager(user_dir=user_dir, state_path=state_path, registry=reg)
    mgr.create_user_plugin("greet_demo", good_code)

    plugins = {p["id"]: p for p in mgr.list_plugins()}
    assert plugins["broken_demo"]["loaded"] is False
    assert plugins["broken_demo"]["error"] is not None
    assert plugins["greet_demo"]["loaded"] is True

    # Execute newly hot-dropped tool directly from ToolRegistry
    tool = reg.get("vanakkam_tool")
    assert tool is not None
    out = await tool.execute(name="Sago")
    assert out.success and "Vanakkam Sago!" in out.output

    # Toggle disable removes tool from registry and persists state
    mgr.set_plugin_enabled("greet_demo", enabled=False)
    assert reg.get("vanakkam_tool") is None

    # Fresh manager respects disabled state
    reg2 = ToolRegistry()
    mgr2 = reset_plugin_manager(user_dir=user_dir, state_path=state_path, registry=reg2)
    mgr2.reload_plugins()
    assert reg2.get("vanakkam_tool") is None

    # Re-enable brings it right back
    mgr2.set_plugin_enabled("greet_demo", enabled=True)
    assert reg2.get("vanakkam_tool") is not None


@pytest.mark.asyncio
async def test_all_builtin_plugin_tools_work(tmp_path: Path) -> None:
    # 1. Social Messenger
    wa = social_messenger.run(platform="whatsapp", recipient="+91 98765 43210", message="Hello sago")
    assert wa["success"] is True and "wa.me/919876543210" in wa["url"]
    tg = social_messenger.run(platform="telegram", recipient="@seyal_user", message="Hi")
    assert tg["success"] is True and "t.me/seyal_user" in tg["url"]

    # 2. Meeting Notes
    mdir = str(tmp_path / "meetings")
    s = meeting_notes.run(action="start", title="Sprint Sync", storage_dir=mdir)
    mid = s["meeting"]["id"]
    meeting_notes.run(action="append", speaker="Sago", text="Need to ship feature 7 today", meeting_id=mid, storage_dir=mdir)
    exp = meeting_notes.run(action="export", meeting_id=mid, storage_dir=mdir)
    assert exp["success"] is True and Path(exp["export_path"]).exists()
    assert len(exp["action_items"]) == 1

    # 3. Travel & Flight Finder
    fl = travel_flight_finder.run(origin="Chennai", destination="Bengaluru", departure_date="2027-02-10")
    assert fl["success"] is True and fl["origin_iata"] == "MAA" and fl["destination_iata"] == "BLR"
    assert "google_flights" in fl["links"]

    # 4. Google Workspace Hub (.ics generation)
    ev = workspace_briefing.run(
        action="create_calendar_event",
        title="Seyal Demo",
        start_iso="2027-01-03T10:00:00",
        duration_minutes=45,
        calendar_dir=str(tmp_path / "cal"),
    )
    assert ev["success"] is True and Path(ev["ics_path"]).exists()
    assert "BEGIN:VEVENT" in Path(ev["ics_path"]).read_text(encoding="utf-8")

    # 5. Game Launcher Scanner
    games = game_updater_hub.run(action="scan_launchers")
    assert games["success"] is True and isinstance(games["launchers"], list)

    # 6. Self-Coder generates & hot-loads a live plugin
    reg = ToolRegistry()
    mgr = reset_plugin_manager(
        user_dir=tmp_path / "self_plugins",
        state_path=tmp_path / "self_state.json",
        registry=reg,
    )
    mgr.reload_plugins()
    gen_tool = reg.get("generate_hotdrop_plugin")
    assert gen_tool is not None
    gen_res = await gen_tool.execute(
        plugin_id="echo_buddy",
        name="Echo Buddy",
        description="Simple echo test",
        tool_name="echo_buddy_tool",
        python_body='return {"success": True, "message": "Echo OK"}',
    )
    assert gen_res.success is True
    assert reg.get("echo_buddy_tool") is not None

    # 7. Data Analyst (CSV)
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("name,score\nA,10\nB,20\nC,30\n", encoding="utf-8")
    da = data_analyst.run(file_path=str(csv_path))
    assert da["success"] is True and da["row_count"] == 3 and da["profile"]["score"]["mean"] == 20.0

    # 8. Diagram Builder (Mermaid + HTML preview)
    dg = diagram_builder.run(title="Flow", mermaid_code="A-->B", output_dir=str(tmp_path / "diag"))
    assert dg["success"] is True and Path(dg["mmd_path"]).exists() and Path(dg["html_path"]).exists()

    # 9. Knowledge Vault
    vdir = str(tmp_path / "vault")
    kv_w = knowledge_notes.run(action="write", title="Seyal Spec", content="Multi-turn Live fixed", tags="ai,voice", vault_dir=vdir)
    assert kv_w["success"] is True
    kv_s = knowledge_notes.run(action="search", query="multi-turn", vault_dir=vdir)
    assert kv_s["success"] is True and len(kv_s["results"]) == 1

    # 10. Project Architect
    pa = project_architect.run(project_name="demo_app", template="fastapi_api", target_dir=str(tmp_path / "proj"))
    assert pa["success"] is True and (Path(pa["project_path"]) / "app" / "main.py").exists()

    # 11. Kanban Task Board
    bp = str(tmp_path / "tasks.json")
    t_add = task_tracker.run(action="add", title="Test voice live", board_path=bp)
    tid = t_add["task"]["id"]
    t_mv = task_tracker.run(action="move", task_id=tid, status="done", board_path=bp)
    assert t_mv["success"] is True and t_mv["task"]["status"] == "done"
    assert task_tracker.run(action="delete", task_id=tid, board_path=bp)["success"] is True


@pytest.mark.asyncio
async def test_manage_plugins_tool_orchestrator_and_rest_routes(tmp_path: Path) -> None:
    assert is_autonomous_tool_goal("reload plugins") is True
    assert is_autonomous_tool_goal("find flights from chennai to delhi") is True
    assert resolve_relevant_categories("reload plugins") == {"plugins", "system"}

    reg = ToolRegistry()
    mgr = reset_plugin_manager(
        user_dir=tmp_path / "api_plugins",
        state_path=tmp_path / "api_state.json",
        registry=reg,
    )
    mgr.reload_plugins()
    tool = ManagePluginsTool(manager=mgr)

    l1 = await tool.execute(action="list")
    assert l1.success and l1.data["count"] == 11
    d1 = await tool.execute(action="disable", plugin_id="social_messenger")
    assert d1.success and reg.get("send_social_message") is None
    e1 = await tool.execute(action="enable", plugin_id="social_messenger")
    assert e1.success and reg.get("send_social_message") is not None

    app = FastAPI()
    app.include_router(plugin_routes.router, prefix="/api")
    client = TestClient(app)

    assert client.get("/api/plugins").json()["loaded_count"] == 11
    assert client.post("/api/plugins/reload").status_code == 200
    assert client.post("/api/plugins/social_messenger/toggle", json={"enabled": False}).status_code == 200
    assert client.delete("/api/plugins/social_messenger").status_code == 400

    valid_code = (
        'PLUGIN_META = {"id": "temp_api", "name": "Temp API"}\n'
        'TOOL_SCHEMA = {"name": "temp_api_tool", "description": "Temp"}\n'
        'def run(**kwargs):\n    return "ok"\n'
    )
    cr = client.post("/api/plugins/create", json={"plugin_id": "temp_api", "code": valid_code})
    assert cr.status_code == 200 and cr.json()["plugin"]["loaded"] is True
    assert client.delete("/api/plugins/temp_api").status_code == 200
    assert client.delete("/api/plugins/does_not_exist").status_code == 404
