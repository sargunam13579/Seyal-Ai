"""Seyal AI — Company Multi-Agent Organization Data Models."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentRole(StrEnum):
    """Canonical roles within the autonomous AI software organization."""

    CEO = "CEO"
    PRODUCT_MANAGER = "ProductManager"
    ARCHITECT = "Architect"
    ENGINEER = "Engineer"
    QA_SECURITY = "QASecurity"


class ProjectCharter(BaseModel):
    """Executive charter approving project scope, milestones, and constraints."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(..., min_length=1)
    goal: str = Field(..., min_length=1)
    feasible: bool = True
    approved: bool = True
    budget_tier: str = "standard"
    milestones: list[str] = Field(default_factory=list)
    success_criteria: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("goal")
    @classmethod
    def _validate_goal(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Project goal must not be empty")
        return cleaned


class PRD(BaseModel):
    """Product Requirements Document produced by the Product Manager role."""

    model_config = ConfigDict(extra="forbid")

    prd_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    user_stories: list[str] = Field(default_factory=list)
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    priority: str = "P1"


class TechnicalSpec(BaseModel):
    """System architecture and API specification produced by the Architect role."""

    model_config = ConfigDict(extra="forbid")

    spec_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    components: list[str] = Field(default_factory=list)
    api_contracts: list[str] = Field(default_factory=list)
    data_models: list[str] = Field(default_factory=list)
    security_controls: list[str] = Field(default_factory=list)
    summary: str = ""


class Artifact(BaseModel):
    """Deliverable produced during engineering or QA execution."""

    model_config = ConfigDict(extra="forbid")

    artifact_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    artifact_type: str = "code"
    owner_role: str = AgentRole.ENGINEER.value
    content: str = ""
    verified: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentMessage(BaseModel):
    """Structured message exchanged within a multi-role debate thread."""

    model_config = ConfigDict(extra="forbid")

    sender: str = Field(..., min_length=1)
    recipient: str = "broadcast"
    phase: str = "proposal"
    content: str = Field(..., min_length=1)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ConsensusResult(BaseModel):
    """Outcome of a proposal-critique-consensus round."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=1)
    reached: bool = True
    approvals: list[str] = Field(default_factory=list)
    objections: list[str] = Field(default_factory=list)
    resolution: str = ""
    escalated_to_ceo: bool = False


class SprintStatus(BaseModel):
    """Execution progress tracker for a company agent sprint."""

    model_config = ConfigDict(extra="forbid")

    sprint_id: str = Field(..., min_length=1)
    phase: str = "completed"
    completed_milestones: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    qa_passed: bool = True


class CompanyRunResult(BaseModel):
    """End-to-end result of running the CompanyOrchestrator on a project goal."""

    model_config = ConfigDict(extra="forbid")

    project_id: str
    charter: ProjectCharter
    prd: PRD
    technical_spec: TechnicalSpec
    artifacts: list[Artifact] = Field(default_factory=list)
    consensus: ConsensusResult
    sprint_status: SprintStatus
    transcript: list[AgentMessage] = Field(default_factory=list)
