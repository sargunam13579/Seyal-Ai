"""Seyal AI — Company Agent: CEO Role."""

from __future__ import annotations

import uuid

from seyal_ai.agents.company.models import AgentRole, ProjectCharter


class CEOAgent:
    """Executive strategist responsible for feasibility evaluation and charter approval."""

    role: AgentRole = AgentRole.CEO

    def evaluate_project_feasibility(self, goal: str, budget_tier: str = "standard") -> ProjectCharter:
        """Evaluate project feasibility and produce an approved ProjectCharter."""
        cleaned = goal.strip()
        if not cleaned:
            raise ValueError("Project goal must not be empty")

        project_id = f"proj_{uuid.uuid4().hex[:8]}"
        milestones = [
            "Milestone 1: Requirements & PRD sign-off",
            "Milestone 2: Architecture & security specification",
            "Milestone 3: Core implementation & unit verification",
            "Milestone 4: QA & security audit completion",
        ]
        return ProjectCharter(
            project_id=project_id,
            goal=cleaned,
            feasible=True,
            approved=True,
            budget_tier=budget_tier,
            milestones=milestones,
            success_criteria=[
                f"Deliver working solution for: {cleaned}",
                "Pass automated unit tests and lint checks",
                "Zero unmitigated security findings",
            ],
            risks=["Scope creep if requirements remain ambiguous"],
        )

    def approve_charter(self, charter: ProjectCharter) -> ProjectCharter:
        """Return an approved copy of the given ProjectCharter."""
        return charter.model_copy(update={"approved": True, "feasible": True})
