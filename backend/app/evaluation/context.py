"""
VELTRIX P1.8 — Phase 4B Evaluation Context
Immutable, side-effect-free snapshot of trajectory evidence for deterministic evaluation.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set
import logging

from backend.app.schemas.p18_contracts import (
    P18EventType,
    P18ToolExecution,
    RuntimeGuardResult,
)

logger = logging.getLogger("backend.app.evaluation.context")


@dataclass(frozen=True)
class EvaluationContext:
    """
    Immutable snapshot of a completed trajectory and all its sequence-ordered events.
    Evaluators query this context exclusively without side-effects or external calls.
    """

    trajectory_id: str
    session_id: str
    turn_id: Optional[int] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    raw_input: Optional[str] = None
    normalized_input: Optional[str] = None
    interpreted_request: Optional[str] = None
    intent: Optional[str] = None
    initial_agent_key: Optional[str] = None
    final_agent_key: Optional[str] = None
    response: Optional[str] = None
    guard_status: Optional[str] = None
    guard_repair_count: int = 0
    evaluation_reference_at: Optional[datetime] = None
    events: tuple = field(default_factory=tuple)  # Tuple of event dicts for immutability
    metadata: tuple = field(default_factory=tuple)  # Tuple of (key, value) pairs

    @property
    def metadata_dict(self) -> Dict[str, Any]:
        return dict(self.metadata)

    @property
    def reference_time(self) -> Optional[datetime]:
        """
        Authoritative reference point for time-relative evaluations (e.g. freshness).
        Strictly uses trajectory runtime milestones, NEVER evaluation worker wall-clock time.
        """
        if self.evaluation_reference_at:
            return self.evaluation_reference_at
        if self.completed_at:
            return self.completed_at
        # Check for response.generated or response.delivered event timestamp
        for ev in reversed(self.events):
            ev_type = str(ev.get("event_type", "")).lower()
            if "response" in ev_type or "completed" in ev_type:
                t = ev.get("occurred_at") or ev.get("timestamp")
                if t:
                    if isinstance(t, str):
                        try:
                            return datetime.fromisoformat(t)
                        except Exception:
                            pass
                    elif isinstance(t, datetime):
                        return t
        if self.started_at:
            return self.started_at
        if self.events:
            t = self.events[-1].get("occurred_at") or self.events[-1].get("timestamp")
            if t:
                if isinstance(t, str):
                    try:
                        return datetime.fromisoformat(t)
                    except Exception:
                        pass
                elif isinstance(t, datetime):
                    return t
        return None

    def get_events_by_type(self, event_type: str) -> List[Dict[str, Any]]:
        """Return all events matching event_type in sequence order."""
        target = event_type.value if hasattr(event_type, "value") else str(event_type)
        return [
            ev for ev in self.events
            if (ev.get("event_type") == target or ev.get("type") == target)
        ]

    def has_event(self, event_type: str) -> bool:
        """Check if an event of given type exists in the trajectory."""
        return len(self.get_events_by_type(event_type)) > 0

    def get_first_event(self, event_type: str) -> Optional[Dict[str, Any]]:
        """Return first event matching event_type or None."""
        matches = self.get_events_by_type(event_type)
        return matches[0] if matches else None

    def get_last_event(self, event_type: str) -> Optional[Dict[str, Any]]:
        """Return last event matching event_type or None."""
        matches = self.get_events_by_type(event_type)
        return matches[-1] if matches else None

    @property
    def tool_executions(self) -> List[Dict[str, Any]]:
        """Extract structured tool execution records from events or metadata."""
        tools = []
        for ev in self.events:
            tool_outputs = ev.get("tool_outputs")
            if tool_outputs:
                if isinstance(tool_outputs, dict):
                    tools.append(tool_outputs)
                elif isinstance(tool_outputs, list):
                    tools.extend([t for t in tool_outputs if isinstance(t, dict)])
            # Also check tool.completed or tool.started events
            ev_type = ev.get("event_type") or ev.get("type")
            if ev_type in ("tool.completed", "TOOL_COMPLETED", "tool.started", "TOOL_STARTED", "tool.failed", "TOOL_FAILED"):
                meta = ev.get("event_metadata") or ev.get("metadata") or {}
                tool_data = {
                    "tool_name": ev.get("tool_name") or meta.get("tool_name"),
                    "status": "success" if "completed" in str(ev_type).lower() else ("failed" if "failed" in str(ev_type).lower() else "started"),
                    "parameters": ev.get("tool_arguments") or meta.get("parameters") or {},
                    "result": ev.get("tool_result") or meta.get("result"),
                    "occurred_at": ev.get("occurred_at") or ev.get("timestamp"),
                    "duration_ms": meta.get("duration_ms"),
                    "freshness_metadata": meta.get("freshness_metadata"),
                }
                if tool_data["tool_name"]:
                    tools.append(tool_data)
        return tools

    @classmethod
    def from_trajectory_record(
        cls,
        trajectory: Any,
        events: Optional[List[Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> "EvaluationContext":
        """Build immutable EvaluationContext from SQLAlchemy models or records."""
        event_dicts = []
        if events:
            for ev in events:
                if hasattr(ev, "__dict__"):
                    d = {
                        k: v for k, v in ev.__dict__.items()
                        if not k.startswith("_")
                    }
                elif isinstance(ev, dict):
                    d = dict(ev)
                else:
                    d = {"event_type": str(ev)}
                event_dicts.append(d)

        meta_tuple = tuple((metadata or {}).items())

        return cls(
            trajectory_id=getattr(trajectory, "trajectory_id", getattr(trajectory, "id", "unknown_traj")),
            session_id=getattr(trajectory, "session_id", "unknown_session"),
            turn_id=getattr(trajectory, "turn_id", None),
            started_at=getattr(trajectory, "started_at", None),
            completed_at=getattr(trajectory, "completed_at", None),
            raw_input=getattr(trajectory, "raw_input", None),
            normalized_input=getattr(trajectory, "normalized_input", None),
            interpreted_request=getattr(trajectory, "interpreted_request", None),
            intent=getattr(trajectory, "intent", None),
            initial_agent_key=getattr(trajectory, "initial_agent_key", None),
            final_agent_key=getattr(trajectory, "final_agent_key", None),
            response=getattr(trajectory, "response", None),
            guard_status=getattr(trajectory, "guard_status", None),
            guard_repair_count=getattr(trajectory, "guard_repair_count", 0),
            evaluation_reference_at=(metadata or {}).get("evaluation_reference_at") or getattr(trajectory, "completed_at", None) or getattr(trajectory, "started_at", None),
            events=tuple(event_dicts),
            metadata=meta_tuple,
        )

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EvaluationContext":
        """Build EvaluationContext directly from dictionary for isolated testing."""
        events = data.get("events", [])
        events_tuple = tuple(dict(e) for e in events) if events else tuple()
        meta = data.get("metadata", {})
        meta_tuple = tuple(meta.items()) if isinstance(meta, dict) else tuple()

        ref_at = data.get("evaluation_reference_at")
        if not ref_at and isinstance(meta, dict):
            ref_at = meta.get("evaluation_reference_at")

        return cls(
            trajectory_id=data.get("trajectory_id", "test_traj"),
            session_id=data.get("session_id", "test_session"),
            turn_id=data.get("turn_id"),
            started_at=data.get("started_at"),
            completed_at=data.get("completed_at"),
            raw_input=data.get("raw_input"),
            normalized_input=data.get("normalized_input"),
            interpreted_request=data.get("interpreted_request"),
            intent=data.get("intent"),
            initial_agent_key=data.get("initial_agent_key"),
            final_agent_key=data.get("final_agent_key"),
            response=data.get("response"),
            guard_status=data.get("guard_status"),
            guard_repair_count=data.get("guard_repair_count", 0),
            evaluation_reference_at=ref_at,
            events=events_tuple,
            metadata=meta_tuple,
        )
