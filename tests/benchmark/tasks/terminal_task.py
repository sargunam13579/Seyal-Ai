

from dataclasses import dataclass
from typing import List, Optional
@dataclass
class TerminalTask:
    id: str = "terminal_001"
    name: str = "Developer Workflow Benchmark"
    description: str = "Clone a repository, install dependencies, run the test suite, and parse any error traces from failures."
    success_criteria: List[str] = None
    max_steps: int = 10
    timeout_seconds: int = 120

    def __post_init__(self):
        if self.success_criteria is None:
            self.success_criteria = [
                "Repository cloned successfully",
                "Dependencies installed without errors",
                "Test suite executed",
                "Error traces parsed and categorized",
            ]
