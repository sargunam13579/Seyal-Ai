from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from pydantic import Field, validator


class AgentRole:
    CEO = 'CEO'
    PRODUCT_MANAGER = 'ProductManager'
    ARCHITECT = 'Architect'
    ENGINEER = 'Engineer'
    QA_SECURITY = 'QASecurity'
