"""Seyal AI — Company Agent: System Architect Role."""

from __future__ import annotations

import uuid

from seyal_ai.agents.company.models import PRD, AgentRole, TechnicalSpec


class ArchitectAgent:
    """Designs modular components, API contracts, and security controls from a PRD."""

    role: AgentRole = AgentRole.ARCHITECT

    def design_technical_spec(self, prd: PRD) -> TechnicalSpec:
        """Create a TechnicalSpec grounded in the PRD requirements."""
        return TechnicalSpec(
            spec_id=f"spec_{uuid.uuid4().hex[:8]}",
            project_id=prd.project_id,
            components=[
                "Core Service Layer (stateless business logic)",
                "API Router & Pydantic Request/Response Schemas",
                "Persistence & Audit Logging Adapter",
            ],
            api_contracts=[
                "POST /execute -> validated request payload returning structured result",
                "GET /status/{id} -> real-time execution state",
            ],
            data_models=["RequestModel", "ResponseModel", "AuditEvent"],
            security_controls=[
                "Strict Pydantic schema validation",
                "Permission scope verification prior to execution",
                "Automatic PII/secret redaction in telemetry",
            ],
            summary=f"Modular 3-layer architecture fulfilling {prd.title}.",
        )
