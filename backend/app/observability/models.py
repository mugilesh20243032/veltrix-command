"""
VELTRIX P1.8 — Phase 5 Observability Payload Contracts
Strict data contracts representing Langfuse trace, span, generation, and score items.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import uuid

from backend.app.observability.privacy import sanitize_payload


def utc_iso(dt: Optional[datetime] = None) -> str:
    """Format datetime as UTC ISO-8601 string."""
    d = dt or datetime.now(timezone.utc)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.isoformat()


@dataclass
class LangfuseTracePayload:
    id: str
    name: str
    session_id: str
    trajectory_id: str
    turn_id: Optional[int] = None
    agent_key: Optional[str] = None
    user_id: Optional[str] = None
    release: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    input: Optional[Any] = None
    output: Optional[Any] = None
    timestamp: str = field(default_factory=utc_iso)

    def to_ingestion_dict(self) -> Dict[str, Any]:
        """Convert to Langfuse ingestion API format."""
        meta = {
            "trajectory_id": self.trajectory_id,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "agent_key": self.agent_key,
            **self.metadata,
        }
        return {
            "id": str(uuid.uuid4()),
            "type": "trace-create",
            "timestamp": self.timestamp,
            "body": {
                "id": self.id,
                "name": self.name,
                "userId": self.user_id,
                "sessionId": self.session_id,
                "release": self.release,
                "metadata": sanitize_payload(meta),
                "tags": self.tags,
                "input": sanitize_payload(self.input),
                "output": sanitize_payload(self.output),
                "timestamp": self.timestamp,
            },
        }


@dataclass
class LangfuseSpanPayload:
    id: str
    trace_id: str
    name: str
    parent_observation_id: Optional[str] = None
    start_time: str = field(default_factory=utc_iso)
    end_time: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    input: Optional[Any] = None
    output: Optional[Any] = None
    level: str = "DEFAULT"  # DEFAULT, WARNING, ERROR
    status_message: Optional[str] = None

    def to_ingestion_dict(self) -> Dict[str, Any]:
        return {
            "id": str(uuid.uuid4()),
            "type": "span-create",
            "timestamp": self.start_time,
            "body": {
                "id": self.id,
                "traceId": self.trace_id,
                "parentObservationId": self.parent_observation_id,
                "name": self.name,
                "startTime": self.start_time,
                "endTime": self.end_time or self.start_time,
                "metadata": sanitize_payload(self.metadata),
                "input": sanitize_payload(self.input),
                "output": sanitize_payload(self.output),
                "level": self.level,
                "statusMessage": self.status_message,
            },
        }


@dataclass
class LangfuseGenerationPayload:
    id: str
    trace_id: str
    name: str
    model: str
    parent_observation_id: Optional[str] = None
    start_time: str = field(default_factory=utc_iso)
    end_time: Optional[str] = None
    input: Optional[Any] = None
    output: Optional[Any] = None
    usage: Optional[Dict[str, int]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    level: str = "DEFAULT"

    def to_ingestion_dict(self) -> Dict[str, Any]:
        return {
            "id": str(uuid.uuid4()),
            "type": "generation-create",
            "timestamp": self.start_time,
            "body": {
                "id": self.id,
                "traceId": self.trace_id,
                "parentObservationId": self.parent_observation_id,
                "name": self.name,
                "model": self.model,
                "startTime": self.start_time,
                "endTime": self.end_time or self.start_time,
                "input": sanitize_payload(self.input),
                "output": sanitize_payload(self.output),
                "usage": self.usage or {},
                "metadata": sanitize_payload(self.metadata),
                "level": self.level,
            },
        }


@dataclass
class LangfuseScorePayload:
    id: str
    trace_id: str
    name: str  # metric_id
    value: float  # numeric score
    observation_id: Optional[str] = None
    comment: Optional[str] = None  # explanation
    string_value: Optional[str] = None  # PASS / FAIL / UNAVAILABLE
    data_type: str = "NUMERIC"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_ingestion_dict(self) -> Dict[str, Any]:
        return {
            "id": str(uuid.uuid4()),
            "type": "score-create",
            "timestamp": utc_iso(),
            "body": {
                "id": self.id,
                "traceId": self.trace_id,
                "observationId": self.observation_id,
                "name": self.name,
                "value": self.value,
                "comment": self.comment,
                "stringValue": self.string_value,
                "dataType": self.data_type,
                "metadata": sanitize_payload(self.metadata),
            },
        }
