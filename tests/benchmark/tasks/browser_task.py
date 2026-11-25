


from dataclasses import dataclass
from typing import List, Optional
@dataclass
class BrowserTask:
    id: str = "browser_001"
    name: str = "Flight Search & Data Extraction Benchmark"
    description: str = "Navigate to a flight search website, search for prices on a dynamic date, extract table data, and download the receipt PDF."
    success_criteria: List[str] = None
    max_steps: int = 20
    timeout_seconds: int = 300
