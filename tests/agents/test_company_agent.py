"""Tests for Seyal AI Company Multi-Agent Organization and Protocol."""

from __future__ import annotations

import pytest

from seyal_ai.agents.company import (
    AgentRole,
    ArchitectAgent,
    CEOAgent,
    CompanyOrchestrator,
    EngineerAgent,
    ProductManagerAgent,
    ProtocolOrchestrator,
    ProtocolPhase,
    QASecurityAgent,
)


class TestCompanyRolesAndProtocol:
    """Verifies all 5 company roles and debate/consensus protocol."""

    def test_role_pipeline_end_to_end(self):
        ceo = CEOAgent()
        pm = ProductManagerAgent()
        architect = ArchitectAgent()
        engineer = EngineerAgent()
        qa = QASecurityAgent()

        charter = ceo.evaluate_project_feasibility("Build automated invoice parser")
        assert charter.approved is True
        assert len(charter.milestones) >= 3

        prd = pm.create_prd(charter)
        assert prd.project_id == charter.project_id
        assert len(prd.functional_requirements) >= 1

        spec = architect.design_technical_spec(prd)
        assert spec.project_id == charter.project_id
        assert qa.audit_spec(spec) == []

        artifacts = engineer.produce_artifacts(spec)
        verified, issues = qa.verify_deliverables(artifacts)
        assert issues == []
        assert all(a.verified for a in verified)

    def test_protocol_deadlock_resolution_escalates_to_ceo(self):
        protocol = ProtocolOrchestrator()
        thread, consensus = protocol.run_deliberation(
            topic="Database migration rollout",
            proposals=[(AgentRole.ARCHITECT.value, "Run zero-downtime migration")],
            critiques=[(AgentRole.QA_SECURITY.value, "Missing rollback script")],
            objections=["Missing rollback script"],
        )
        assert thread.current_phase == ProtocolPhase.DEADLOCK_RESOLUTION
        assert consensus.escalated_to_ceo is True
        assert AgentRole.CEO.value in consensus.approvals

    @pytest.mark.asyncio
    async def test_company_orchestrator_runs_full_sprint(self):
        orchestrator = CompanyOrchestrator()
        result = await orchestrator.run_project("Implement unified telemetry exporter")
        assert result.charter.approved is True
        assert result.sprint_status.qa_passed is True
        assert result.consensus.reached is True
        assert len(result.artifacts) == 2
        assert len(result.transcript) >= 5
