from dataclasses import dataclass


@dataclass
class ResearchTask:
    id: str = "research_001"
    name: str = "Technical Topic Synthesis Benchmark"
    description: str = "Synthesize a multi-source research report on a complex technical topic, including verified citations, structured sections, and proper formatting."
    success_criteria: list[str] = None
    max_steps: int = 30
    timeout_seconds: int = 600
