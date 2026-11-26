"""Seyal AI — Company Multi-Agent Organization Package."""

from __future__ import annotations

import uuid

from seyal_ai.agents.company.models import (
    PRD,
    AgentMessage,
    AgentRole,
    Artifact,
    CompanyRunResult,
    ConsensusResult,
    ProjectCharter,
    SprintStatus,
    TechnicalSpec,
)
from seyal_ai.agents.company.protocol import (
    ConsensusPhase,
    CritiquePhase,
    DeadlockResolution,
    DebateThread,
    ProposalPhase,
    ProtocolOrchestrator,
    ProtocolPhase,
)
from seyal_ai.agents.company.roles import (
    ArchitectAgent,
    CEOAgent,
    EngineerAgent,
    ProductManagerAgent,
    QASecurityAgent,
)
from seyal_ai.llm.providers.base import LLMMessage, ModelTier
from seyal_ai.llm.router import ModelRouter


class CompanyOrchestrator:
    """Coordinates CEO, PM, Architect, Engineer, and QA/Security end-to-end."""

    def __init__(self, router: ModelRouter | None = None) -> None:
        self._router = router
        self.ceo = CEOAgent()
        self.pm = ProductManagerAgent()
        self.architect = ArchitectAgent()
        self.engineer = EngineerAgent()
        self.qa = QASecurityAgent()
        self.protocol = ProtocolOrchestrator()

    async def run_project(self, goal: str, budget_tier: str = "standard") -> CompanyRunResult:
        """Execute a complete 5-role planning, engineering, and QA sprint."""
        charter = self.ceo.evaluate_project_feasibility(goal, budget_tier=budget_tier)
        prd = self.pm.create_prd(charter)
        spec = self.architect.design_technical_spec(prd)

        # Optionally enrich spec summary with LLM if a live router with providers is supplied
        if self._router is not None and getattr(self._router, "available_providers", None):
            resp = await self._router.generate(
                messages=[
                    LLMMessage(
                        role="system",
                        content="Summarize architectural risks and integration steps concisely.",
                    ),
                    LLMMessage(role="user", content=f"Goal: {charter.goal}\nSpec: {spec.summary}"),
                ],
                tier=ModelTier.FAST,
                temperature=0.2,
            )
            if resp.content:
                spec = spec.model_copy(update={"summary": resp.content.strip()})

        artifacts = self.engineer.produce_artifacts(spec)
        spec_findings = self.qa.audit_spec(spec)
        verified_artifacts, artifact_issues = self.qa.verify_deliverables(artifacts)
        all_issues = spec_findings + artifact_issues

        thread, consensus = self.protocol.run_deliberation(
            topic=charter.goal,
            proposals=[
                (AgentRole.CEO.value, f"Approved charter {charter.project_id}"),
                (AgentRole.PRODUCT_MANAGER.value, f"Created PRD {prd.prd_id}"),
                (AgentRole.ARCHITECT.value, spec.summary),
                (AgentRole.ENGINEER.value, f"Produced {len(verified_artifacts)} artifacts"),
            ],
            critiques=[
                (
                    AgentRole.QA_SECURITY.value,
                    "QA audit passed with 0 findings." if not all_issues else "; ".join(all_issues),
                )
            ],
            objections=all_issues or None,
        )

        sprint = SprintStatus(
            sprint_id=f"sprint_{uuid.uuid4().hex[:8]}",
            phase="completed" if not all_issues else "needs_remediation",
            completed_milestones=list(charter.milestones),
            open_issues=all_issues,
            qa_passed=len(all_issues) == 0,
        )

        return CompanyRunResult(
            project_id=charter.project_id,
            charter=charter,
            prd=prd,
            technical_spec=spec,
            artifacts=verified_artifacts,
            consensus=consensus,
            sprint_status=sprint,
            transcript=thread.messages,
        )


__all__ = [
    "AgentMessage",
    "AgentRole",
    "ArchitectAgent",
    "Artifact",
    "CEOAgent",
    "CompanyOrchestrator",
    "CompanyRunResult",
    "ConsensusPhase",
    "ConsensusResult",
    "CritiquePhase",
    "DeadlockResolution",
    "DebateThread",
    "EngineerAgent",
    "PRD",
    "ProductManagerAgent",
    "ProjectCharter",
    "ProposalPhase",
    "ProtocolOrchestrator",
    "ProtocolPhase",
    "QASecurityAgent",
    "SprintStatus",
    "TechnicalSpec",
]
