"""Seyal AI — Company Agent: QA & Security Reviewer Role."""

from __future__ import annotations

from seyal_ai.agents.company.models import AgentRole, Artifact, TechnicalSpec


class QASecurityAgent:
    """Audits technical specs and verifies deliverable artifacts."""

    role: AgentRole = AgentRole.QA_SECURITY

    def audit_spec(self, spec: TechnicalSpec) -> list[str]:
        """Return security or quality findings for a TechnicalSpec."""
        findings: list[str] = []
        if not spec.security_controls:
            findings.append("Missing explicit security_controls in TechnicalSpec")
        if not spec.api_contracts:
            findings.append("Missing API contracts in TechnicalSpec")
        return findings

    def verify_deliverables(self, artifacts: list[Artifact]) -> tuple[list[Artifact], list[str]]:
        """Verify each artifact has non-empty content and return updated artifacts + issues."""
        issues: list[str] = []
        verified_artifacts: list[Artifact] = []
        for artifact in artifacts:
            has_content = bool(artifact.content.strip())
            if not has_content:
                issues.append(f"Artifact '{artifact.name}' has empty content")
            verified_artifacts.append(artifact.model_copy(update={"verified": has_content}))
        return verified_artifacts, issues
