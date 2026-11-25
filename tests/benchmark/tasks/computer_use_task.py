


from dataclasses import dataclass
from typing import List, Optional
@dataclass
class ComputerUseTask:
    id: str = "computer_001"
    name: str = "Application Automation Benchmark"
    description: str = "Launch a target application, navigate to a specific menu item, type predefined document text, and save the result."
    success_criteria: List[str] = None
    max_steps: int = 15
    timeout_seconds: int = 180
