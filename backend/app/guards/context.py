"""
VELTRIX P1.8 — Runtime Guard Context
Normalized read-only context representing evidence supplied to deterministic checks.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class GuardContext:
    """
    Read-only snapshot of turn evidence supplied to Runtime Guard checks.
    The guard evaluates ONLY supplied evidence and does not query external sources.
    """
    trajectory_id: str
    session_id: str
    active_agent_key: str
    final_response_candidate: str
    intent: Optional[str] = None
    sub_intent: Optional[str] = None
    raw_input: Optional[str] = None
    normalized_input: Optional[str] = None
    interpreted_request: Optional[str] = None
    tool_outputs: Dict[str, Any] = field(default_factory=dict)
    tool_timestamps: Dict[str, datetime] = field(default_factory=dict)
    freshness_threshold_seconds: float = 60.0
    required_tools: List[str] = field(default_factory=list)
    current_timestamp: datetime = field(default_factory=utc_now)
    repair_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
