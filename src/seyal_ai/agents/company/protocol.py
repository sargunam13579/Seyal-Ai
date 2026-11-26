"""Seyal AI — Company Multi-Agent Debate & Consensus Protocol."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from seyal_ai.agents.company.models import AgentMessage, AgentRole, ConsensusResult


class ProtocolPhase(StrEnum):
    """Lifecycle phases for structured agent deliberation."""

    PROPOSAL = "proposal"
    CRITIQUE = "critique"
    CONSENSUS = "consensus"
    DEADLOCK_RESOLUTION = "deadlock_resolution"


class DebateThread(BaseModel):
    """Tracks ordered messages across protocol phases for a single topic."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(..., min_length=1)
    current_phase: ProtocolPhase = ProtocolPhase.PROPOSAL
    messages: list[AgentMessage] = Field(default_factory=list)

    def add_message(self, sender: str, content: str, recipient: str = "broadcast") -> AgentMessage:
        """Append a message tagged with the active protocol phase."""
        msg = AgentMessage(
            sender=sender,
            recipient=recipient,
            phase=self.current_phase.value,
            content=content,
        )
        self.messages.append(msg)
        return msg


class ProposalPhase:
    """Collects initial proposals from contributing roles."""

    def submit(self, thread: DebateThread, sender: str, proposal: str) -> AgentMessage:
        thread.current_phase = ProtocolPhase.PROPOSAL
        return thread.add_message(sender=sender, content=proposal)


class CritiquePhase:
    """Collects peer critiques and risk flags against active proposals."""

    def critique(self, thread: DebateThread, reviewer: str, feedback: str) -> AgentMessage:
        thread.current_phase = ProtocolPhase.CRITIQUE
        return thread.add_message(sender=reviewer, content=feedback)


class DeadlockResolution:
    """Escalates unresolved objections to the CEO role for final tie-break."""

    def resolve(self, thread: DebateThread, topic: str, objections: list[str]) -> ConsensusResult:
        thread.current_phase = ProtocolPhase.DEADLOCK_RESOLUTION
        decision = (
            f"CEO tie-break applied for '{topic}': proceed with mitigations for "
            + "; ".join(objections)
        )
        thread.add_message(sender=AgentRole.CEO.value, content=decision)
        return ConsensusResult(
            topic=topic,
            reached=True,
            approvals=[AgentRole.CEO.value],
            objections=objections,
            resolution=decision,
            escalated_to_ceo=True,
        )


class ConsensusPhase:
    """Evaluates approvals and objections, invoking deadlock resolution when needed."""

    def __init__(self, deadlock_resolver: DeadlockResolution | None = None) -> None:
        self._deadlock = deadlock_resolver or DeadlockResolution()

    def evaluate(
        self,
        thread: DebateThread,
        approvals: list[str],
        objections: list[str] | None = None,
    ) -> ConsensusResult:
        thread.current_phase = ProtocolPhase.CONSENSUS
        clean_objections = [o.strip() for o in (objections or []) if o and o.strip()]
        if clean_objections:
            return self._deadlock.resolve(thread, thread.topic, clean_objections)

        resolution = f"Consensus reached for '{thread.topic}' with {len(approvals)} approvals."
        thread.add_message(sender="ProtocolOrchestrator", content=resolution)
        return ConsensusResult(
            topic=thread.topic,
            reached=True,
            approvals=approvals,
            objections=[],
            resolution=resolution,
            escalated_to_ceo=False,
        )


class ProtocolOrchestrator:
    """Coordinates proposal, critique, and consensus rounds on a DebateThread."""

    def __init__(self) -> None:
        self.proposal_phase = ProposalPhase()
        self.critique_phase = CritiquePhase()
        self.consensus_phase = ConsensusPhase()

    def run_deliberation(
        self,
        topic: str,
        proposals: list[tuple[str, str]],
        critiques: list[tuple[str, str]] | None = None,
        objections: list[str] | None = None,
    ) -> tuple[DebateThread, ConsensusResult]:
        """Run a complete proposal -> critique -> consensus cycle."""
        thread = DebateThread(topic=topic)
        approvals: list[str] = []

        for sender, text in proposals:
            self.proposal_phase.submit(thread, sender=sender, proposal=text)
            if sender not in approvals:
                approvals.append(sender)

        for reviewer, feedback in critiques or []:
            self.critique_phase.critique(thread, reviewer=reviewer, feedback=feedback)
            if reviewer not in approvals and not objections:
                approvals.append(reviewer)

        consensus = self.consensus_phase.evaluate(thread, approvals=approvals, objections=objections)
        return thread, consensus
