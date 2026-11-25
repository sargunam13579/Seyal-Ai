from __future__ import annotations
from typing import Any, Dict, List, Optional
from seyal_ai.agents.company.models import (
    ProjectCharter, PRD, TechnicalSpec, AgentMessage, ConsensusResult,
    SprintStatus, Artifact
)
from seyal_ai.agents.company.protocol import (
    ProtocolPhase, DebateThread, ProposalPhase,
    CritiquePhase, ConsensusPhase, DeadlockResolution,
    ProtocolOrchestrator
)
class CEOAgent:
    " \CEOAgent: Strategy milestone approvals and budget allocation.\\
    def evaluate_project_feasibility(self, goal: str) -> ProjectCharter:\n        " \Evaluate project feasibility and return a charter.\\
