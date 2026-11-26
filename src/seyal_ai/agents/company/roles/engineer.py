"""Seyal AI — Company Agent: Lead Engineer Role."""

from __future__ import annotations

import uuid

from seyal_ai.agents.company.models import AgentRole, Artifact, TechnicalSpec


class EngineerAgent:
    """Produces implementation artifacts aligned with the TechnicalSpec."""

    role: AgentRole = AgentRole.ENGINEER

    def produce_artifacts(self, spec: TechnicalSpec) -> list[Artifact]:
        """Generate implementation and test artifacts from a TechnicalSpec."""
        impl_summary = "\n".join(f"- {c}" for c in spec.components)
        test_summary = "\n".join(f"- Verify contract: {c}" for c in spec.api_contracts)

        return [
            Artifact(
                artifact_id=f"art_{uuid.uuid4().hex[:8]}",
                name="implementation_plan.md",
                artifact_type="implementation",
                owner_role=self.role.value,
                content=f"# Implementation for {spec.spec_id}\n{impl_summary}",
                verified=False,
            ),
            Artifact(
                artifact_id=f"art_{uuid.uuid4().hex[:8]}",
                name="verification_suite.md",
                artifact_type="test",
                owner_role=self.role.value,
                content=f"# Verification Plan for {spec.spec_id}\n{test_summary}",
                verified=False,
            ),
        ]
