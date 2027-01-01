"""Tests for MemoryConnector persistence, Life OS disk vault, scraper, Android bridge, and offline LLM fallback."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from seyal_ai.agents.personal.memory_connector import MemoryConnector
from seyal_ai.agents.research.scraper import extract_clean_text, fetch_and_extract
from seyal_ai.api.app import create_app
from seyal_ai.core.config import SeyalAiSettings
from seyal_ai.devices.manager import UnifiedDeviceManager
from seyal_ai.devices.types import DeviceNode, DeviceStatusEnum, DeviceType
from seyal_ai.features.life_os.manager import LifeOSManager
from seyal_ai.features.life_os.models import VaultRecord
from seyal_ai.llm.providers.base import LLMMessage
from seyal_ai.llm.router import ModelRouter


class TestPersistenceAndBridges:
    """Verifies newly implemented persistence, scraping, Android command bridge, and zero-config LLM."""

    def test_memory_connector_persists_and_retrieves_bm25(self, tmp_path: Path):
        store = tmp_path / "personal_memory.json"
        conn1 = MemoryConnector(storage_path=store)
        conn1.commit("Save monthly invoices in D:/Invoices", memory_type="preference")
        conn1.commit("Prefer Tamil voice feedback with English code", memory_type="preference")

        conn2 = MemoryConnector(storage_path=store)
        hits = conn2.retrieve("Where should I save invoices?", top_k=2)
        assert len(hits) >= 1
        assert "Invoices" in hits[0].user_input

    def test_life_os_vault_persists_across_manager_instances(self, tmp_path: Path):
        vault_file = tmp_path / "life_os_vault.json"
        mgr1 = LifeOSManager(vault_pin="135790", vault_storage_path=vault_file)
        mgr1.store_vault_record(
            VaultRecord(
                record_id="bank_1",
                encrypted_data="",
                encryption_key_id="",
                record_type="financial",
                category="financial",
                sensitive_data={"pin_hint": "test-bank"},
                description="",
                requires_master_unlock=True,
            ),
            master_key="unit-test-master-key-32bytes!",
        )

        mgr2 = LifeOSManager(vault_pin="135790", vault_storage_path=vault_file)
        assert mgr2.check_vault_access("bank_1", pin="000000", master_key="unit-test-master-key-32bytes!") is None
        unlocked = mgr2.check_vault_access("bank_1", pin="135790", master_key="unit-test-master-key-32bytes!")
        assert unlocked is not None
        assert unlocked.sensitive_data["pin_hint"] == "test-bank"

    @pytest.mark.asyncio
    async def test_scraper_extracts_text_and_blocks_localhost_ssrf(self):
        cleaned = extract_clean_text("<html><script>bad()</script><body><h1>Hello</h1><p>Seyal AI</p></body></html>")
        assert cleaned == "Hello Seyal AI"
        with pytest.raises(ValueError, match="Blocked unsafe host"):
            await fetch_and_extract("http://127.0.0.1:8000/secret")

    @pytest.mark.asyncio
    async def test_android_companion_two_way_command_bridge_and_ack(self):
        mgr = UnifiedDeviceManager()
        phone = DeviceNode(
            device_id="pixel_bridge_1",
            name="Pixel Bridge",
            device_type=DeviceType.PHONE,
            status=DeviceStatusEnum.ONLINE,
            capabilities=["companion_bridge", "flashlight", "notifications"],
        )
        await mgr.register_device(phone)

        dispatch = await mgr.execute_cross_device_command(
            target_text_or_id="pixel_bridge_1",
            command_type="flashlight",
            parameters={"enabled": "true"},
        )
        assert dispatch["success"] is True
        assert dispatch["queued"] is True
        cmd_id = dispatch["command_id"]

        polled = mgr.pop_pending_commands("pixel_bridge_1")
        assert len(polled) == 1
        assert polled[0]["command_id"] == cmd_id

        mgr.ack_device_command("pixel_bridge_1", cmd_id, True, "Flashlight enabled")
        result = mgr.get_command_result(cmd_id)
        assert result is not None
        assert result["success"] is True
        assert result["message"] == "Flashlight enabled"

    @pytest.mark.asyncio
    async def test_devices_rest_two_way_endpoints(self):
        app = create_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            await client.post(
                "/api/devices/register",
                json={
                    "device_id": "android_test_1",
                    "name": "Android Test",
                    "device_type": "phone",
                    "capabilities": ["companion_bridge", "notifications"],
                },
            )
            enq = await client.post(
                "/api/devices/commands/enqueue",
                json={
                    "device_id": "android_test_1",
                    "command_type": "notify",
                    "parameters": {"title": "Hi", "message": "Test"},
                },
            )
            assert enq.status_code == 200
            cmd_id = enq.json()["command"]["command_id"]

            polled = await client.get("/api/devices/commands/android_test_1")
            assert polled.status_code == 200
            assert polled.json()["count"] == 1

            ack = await client.post(
                "/api/devices/commands/android_test_1/ack",
                json={"command_id": cmd_id, "success": True, "message": "Notification dispatched"},
            )
            assert ack.status_code == 200

            res = await client.get(f"/api/devices/commands/result/{cmd_id}")
            assert res.status_code == 200
            assert res.json()["result"]["success"] is True

    @pytest.mark.asyncio
    async def test_zero_config_llm_fallback_and_diagnostics(self, monkeypatch: pytest.MonkeyPatch):
        settings = SeyalAiSettings(gemini_api_key="", openai_api_key="", anthropic_api_key="")
        router = ModelRouter(settings=settings)
        # Force Ollama check to appear offline
        from seyal_ai.platform.llm.providers.ollama import OllamaProvider

        async def _offline_ollama(self) -> bool:
            return False

        monkeypatch.setattr(OllamaProvider, "check_availability", _offline_ollama)
        await router.initialize()

        diag = router.get_diagnostics()
        assert diag["zero_config_fallback_active"] is True
        resp = await router.generate(messages=[LLMMessage(role="user", content="check time")])
        assert resp.model == "local-zero-config"
        assert resp.content
