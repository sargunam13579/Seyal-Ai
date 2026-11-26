"""Seyal AI — Company Agent: Product Manager Role."""

from __future__ import annotations

import uuid

from seyal_ai.agents.company.models import PRD, AgentRole, ProjectCharter


class ProductManagerAgent:
    """Translates executive charters into structured PRDs and prioritized stories."""

    role: AgentRole = AgentRole.PRODUCT_MANAGER

    def create_prd(self, charter: ProjectCharter, priority: str = "P1") -> PRD:
        """Generate a Product Requirements Document from an approved charter."""
        prd_id = f"prd_{uuid.uuid4().hex[:8]}"
        return PRD(
            prd_id=prd_id,
            project_id=charter.project_id,
            title=f"PRD: {charter.goal[:80]}",
            user_stories=[
                f"As a user, I want {charter.goal} so that my workflow is automated reliably.",
                "As a user, I want clear status visibility and safe failure recovery.",
            ],
            functional_requirements=[
                f"Support primary objective: {charter.goal}",
                "Provide structured validation and deterministic fallback behavior",
            ],
            non_functional_requirements=[
                "Enforce input validation and least-privilege permissions",
                "Maintain automated test coverage for core flows",
            ],
            acceptance_criteria=list(charter.success_criteria),
            priority=priority,
        )

    def prioritize_backlog(self, stories: list[str]) -> list[str]:
        """Deduplicate and preserve priority order for user stories."""
        seen: set[str] = set()
        ordered: list[str] = []
        for story in stories:
            cleaned = story.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                ordered.append(cleaned)
        return ordered
