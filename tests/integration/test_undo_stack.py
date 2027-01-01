"""
Integration tests for Seyal AI Universal Undo Stack (Feature #4).
"""

from __future__ import annotations

import platform
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seyal_ai.api.routes import undo as undo_routes
from seyal_ai.core.orchestrator import is_autonomous_tool_goal, resolve_relevant_categories
from seyal_ai.services.telemetry.hardware import HardwareTelemetryMixin
from seyal_ai.services.undo_stack import reset_undo_stack
from seyal_ai.tools.system.files.delete import DeletePathTool
from seyal_ai.tools.system.files.operations import (
    CopyFileTool,
    CreateFolderTool,
    MoveFileTool,
    RenameFileTool,
)
from seyal_ai.tools.system.files.read_write import CreateFileTool, EditFileTool
from seyal_ai.tools.system.os_control.audio_power import VolumeControlTool
from seyal_ai.tools.system.undo_tools import UndoLastActionTool
from seyal_ai.voice.live_engine import execute_live_tool


@pytest.fixture(autouse=True)
def _isolated_undo_stack(tmp_path: Path):
    stack = reset_undo_stack(backup_dir=tmp_path / "undo_backups")
    yield stack
    stack.clear()


@pytest.mark.asyncio
async def test_create_file_and_overwrite_undo(tmp_path: Path) -> None:
    tool = CreateFileTool()
    undo_tool = UndoLastActionTool()
    target = tmp_path / "hello.txt"

    res = await tool.execute(path=str(target), content="v1")
    assert res.success and target.exists() and target.read_text() == "v1"

    # Undo brand-new create deletes the file
    undone = await undo_tool.execute(action="undo")
    assert undone.success and undone.data["success"] is True
    assert not target.exists()

    # Recreate, overwrite, then undo restores previous content
    await tool.execute(path=str(target), content="original text")
    await tool.execute(path=str(target), content="overwritten text", overwrite=True)
    assert target.read_text() == "overwritten text"

    undone_overwrite = await undo_tool.execute(action="undo")
    assert undone_overwrite.success and undone_overwrite.data["success"] is True
    assert target.read_text() == "original text"


@pytest.mark.asyncio
async def test_edit_file_modes_undo(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha beta", encoding="utf-8")

    edit = EditFileTool()
    undo_tool = UndoLastActionTool()

    await edit.execute(path=str(target), mode="append", content="gamma")
    assert "gamma" in target.read_text()
    await edit.execute(path=str(target), mode="replace", target_text="beta", content="BETA")
    assert "BETA" in target.read_text()
    await edit.execute(path=str(target), mode="overwrite", content="fresh")
    assert target.read_text() == "fresh"

    await undo_tool.execute(action="undo")
    assert "BETA" in target.read_text() and "gamma" in target.read_text()

    await undo_tool.execute(action="undo")
    assert "beta" in target.read_text() and "gamma" in target.read_text()

    await undo_tool.execute(action="undo")
    assert target.read_text() == "alpha beta"


@pytest.mark.asyncio
async def test_rename_move_copy_undo(tmp_path: Path) -> None:
    src = tmp_path / "report.txt"
    src.write_text("data", encoding="utf-8")
    dest_dir = tmp_path / "archive"
    dest_dir.mkdir()

    rename = RenameFileTool()
    move = MoveFileTool()
    copy = CopyFileTool()
    undo_tool = UndoLastActionTool()

    # Rename -> undo
    r1 = await rename.execute(source_path=str(src), new_name="report_v2.txt")
    renamed = tmp_path / "report_v2.txt"
    assert r1.success and renamed.exists() and not src.exists()
    await undo_tool.execute(action="undo")
    assert src.exists() and not renamed.exists()

    # Move into existing dir -> undo moves back
    r2 = await move.execute(source_path=str(src), destination_path=str(dest_dir))
    moved = dest_dir / "report.txt"
    assert r2.success and moved.exists() and not src.exists()
    await undo_tool.execute(action="undo")
    assert src.exists() and not moved.exists()

    # Copy file -> undo removes copy, preserves source
    copied_file = tmp_path / "report_copy.txt"
    r3 = await copy.execute(source_path=str(src), destination_path=str(copied_file))
    assert r3.success and copied_file.exists() and src.exists()
    await undo_tool.execute(action="undo")
    assert src.exists() and not copied_file.exists()

    # Copy folder -> undo removes copied folder tree, preserves source folder
    src_dir = tmp_path / "proj"
    src_dir.mkdir()
    (src_dir / "a.txt").write_text("inside", encoding="utf-8")
    copied_dir = tmp_path / "proj_copy"
    r4 = await copy.execute(source_path=str(src_dir), destination_path=str(copied_dir))
    assert r4.success and (copied_dir / "a.txt").exists()
    await undo_tool.execute(action="undo")
    assert (src_dir / "a.txt").exists() and not copied_dir.exists()


@pytest.mark.asyncio
async def test_create_folder_nested_and_non_empty_guard(tmp_path: Path) -> None:
    mkdir_tool = CreateFolderTool()
    undo_tool = UndoLastActionTool()

    nested = tmp_path / "a" / "b" / "c"
    res = await mkdir_tool.execute(path=str(nested))
    assert res.success and nested.is_dir()

    u1 = await undo_tool.execute(action="undo")
    assert u1.data["success"] is True
    assert not (tmp_path / "a").exists()
    assert tmp_path.exists()

    # Non-empty folder refusal
    non_empty = tmp_path / "keep_me"
    await mkdir_tool.execute(path=str(non_empty))
    (non_empty / "child.txt").write_text("do not delete", encoding="utf-8")
    u2 = await undo_tool.execute(action="undo")
    assert u2.data["success"] is False
    assert "not empty" in u2.data["message"].lower()
    assert (non_empty / "child.txt").exists()


@pytest.mark.asyncio
async def test_delete_file_undo_restores_content(tmp_path: Path) -> None:
    target = tmp_path / "important.txt"
    target.write_text("restore me", encoding="utf-8")
    del_tool = DeletePathTool()
    undo_tool = UndoLastActionTool()

    # Also bypass send2trash so this stays fast & completely deterministic in temp dir
    with (
        patch("subprocess.run", return_value=MagicMock(returncode=1)),
        patch("importlib.import_module", side_effect=ImportError("no send2trash")),
    ):
        res = await del_tool.execute(path=str(target), confirmed=True)

    assert res.success and not target.exists()
    undone = await undo_tool.execute(action="undo")
    assert undone.data["success"] is True
    assert target.exists() and target.read_text() == "restore me"


@pytest.mark.asyncio
async def test_volume_and_brightness_undo_without_recursion(_isolated_undo_stack) -> None:
    vol_tool = VolumeControlTool()
    undo_tool = UndoLastActionTool()

    with patch.object(platform, "system", return_value="Linux"):
        await vol_tool.execute(action="set", level=40)
        await vol_tool.execute(action="set", level=80)
        await vol_tool.execute(action="mute")
        await vol_tool.execute(action="step_up", step=10)

        assert len(_isolated_undo_stack.list_actions(limit=10)) == 4

        # Undo step_up -> must NOT push another undo entry
        u1 = await undo_tool.execute(action="undo")
        assert u1.data["success"] is True and "step up" in u1.data["message"].lower()
        assert len(_isolated_undo_stack.list_actions(limit=10)) == 3

        # Undo mute -> unmute
        u2 = await undo_tool.execute(action="undo")
        assert u2.data["success"] is True and "unmute" in u2.data["message"].lower()
        assert len(_isolated_undo_stack.list_actions(limit=10)) == 2

        # Undo set 80 -> restores 40
        u3 = await undo_tool.execute(action="undo")
        assert u3.data["success"] is True and "40%" in u3.data["message"]
        assert len(_isolated_undo_stack.list_actions(limit=10)) == 1

        # Undo first set 40 (no previous level tracked) -> graceful failure
        u4 = await undo_tool.execute(action="undo")
        assert u4.data["success"] is False

    # Brightness change & undo (mocked WMI calls)
    hw = HardwareTelemetryMixin()
    with (
        patch.object(hw, "get_screen_brightness", return_value=75),
        patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="")),
    ):
        ok, _ = hw.set_screen_brightness(30)
        assert ok is True

    assert len(_isolated_undo_stack.list_actions(limit=10)) == 1
    with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="")) as run_mock:
        ub = await undo_tool.execute(action="undo")
        assert ub.data["success"] is True and "75%" in ub.data["message"]
        assert run_mock.called
    assert len(_isolated_undo_stack.list_actions(limit=10)) == 0


@pytest.mark.asyncio
async def test_tool_list_empty_and_live_fallback(tmp_path: Path) -> None:
    undo_tool = UndoLastActionTool()
    empty_list = await undo_tool.execute(action="list")
    assert empty_list.success and empty_list.data["count"] == 0

    empty_undo = await undo_tool.execute(action="undo")
    assert empty_undo.success and empty_undo.data["success"] is False

    target = tmp_path / "live_test.txt"
    await CreateFileTool().execute(path=str(target), content="abc")

    listed = await undo_tool.execute(action="list")
    assert listed.data["count"] == 1 and "live_test.txt" in listed.output

    # Standalone Live tool fallback
    ok, msg = await execute_live_tool("undo_last_action", {"action": "undo"}, brain=None)
    assert ok is True and "live_test.txt" in msg
    assert not target.exists()


def test_orchestrator_intent_and_rest_routes(tmp_path: Path) -> None:
    assert is_autonomous_tool_goal("undo pannu") is True
    assert is_autonomous_tool_goal("what can be undone") is True
    assert resolve_relevant_categories("undo pannu") == {"system"}

    stack = reset_undo_stack(backup_dir=tmp_path / "rest_backups")
    f = tmp_path / "api_undo.txt"
    f.write_text("hi", encoding="utf-8")
    stack.record(
        action_type="create_file",
        label="Created file 'api_undo.txt'",
        payload={"path": str(f), "existed_before": False, "backup_path": None},
    )

    app = FastAPI()
    app.include_router(undo_routes.router, prefix="/api")
    client = TestClient(app)

    h = client.get("/api/undo/history?limit=5")
    assert h.status_code == 200
    assert h.json()["count"] == 1

    u = client.post("/api/undo/last")
    assert u.status_code == 200
    assert u.json()["success"] is True
    assert not f.exists()

    stack.record("create_file", "Dummy", {"path": str(tmp_path / "missing.txt")})
    c = client.post("/api/undo/clear")
    assert c.status_code == 200
    assert c.json()["cleared"] == 1
    assert client.get("/api/undo/history").json()["count"] == 0
