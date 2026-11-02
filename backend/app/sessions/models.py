from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
import uuid

def generate_uuid() -> str:
    return str(uuid.uuid4())

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class PendingHandoffStatus:
    PENDING = "PENDING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"

class AgentSessionStatus:
    DISCOVERED = "DISCOVERED"
    RECOMMENDED = "RECOMMENDED"
    AWAITING_USER_ACCEPTANCE = "AWAITING_USER_ACCEPTANCE"
    ACCEPTED = "ACCEPTED"
    ACTIVE = "ACTIVE"
    AWAITING_CLARIFICATION = "AWAITING_CLARIFICATION"
    READY_TO_EXECUTE = "READY_TO_EXECUTE"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    PAUSED = "PAUSED"

class PendingHandoff(BaseModel):
    """
    Represents a pending specialist recommendation awaiting human confirmation.
    Holds the original task and Maya's interpretation so context survives handoff.
    """
    handoff_id: str = Field(default_factory=generate_uuid)
    session_id: str
    source_agent: str = "maya"
    target_agent: str
    original_user_request: str
    maya_interpretation: Any = Field(default_factory=dict)
    proposed_task: str
    relevant_context: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime = Field(default_factory=lambda: utc_now() + timedelta(seconds=300))
    status: str = PendingHandoffStatus.PENDING

    def is_expired(self) -> bool:
        return utc_now() > self.expires_at

class ToolExecutionRecord(BaseModel):
    """
    Structured record of a domain tool execution associated with an AgentSession.
    """
    record_id: str = Field(default_factory=generate_uuid)
    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    result: Dict[str, Any] = Field(default_factory=dict)
    status: str = "SUCCESS"  # SUCCESS, FAILED, PARTIAL
    is_volatile: bool = False  # True for hardware telemetry that can change rapidly
    timestamp: datetime = Field(default_factory=utc_now)
    execution_duration_ms: float = 0.0

class AgentSession(BaseModel):
    """
    Formal persistent Specialist Session abstraction representing what the specialist
    is currently accomplishing for the user.
    """
    session_id: str
    specialist_session_id: str = Field(default_factory=generate_uuid)
    agent_key: str
    task_id: Optional[str] = None
    original_request: str
    task_objective: str
    maya_interpretation: Any = Field(default_factory=dict)
    status: str = AgentSessionStatus.ACTIVE
    clarification_question: Optional[str] = None
    unresolved_questions: List[str] = Field(default_factory=list)
    conversation_context: List[Dict[str, str]] = Field(default_factory=list)
    tool_history: List[ToolExecutionRecord] = Field(default_factory=list)
    latest_findings: Dict[str, Any] = Field(default_factory=dict)
    debrief: Optional[Dict[str, Any]] = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

class TrajectoryEvent(BaseModel):
    """
    Lightweight structured execution trace event for future reflection,
    evaluators, self-play, and RL training.
    """
    event_id: str = Field(default_factory=generate_uuid)
    session_id: str
    turn_id: int = 1
    agent_key: str
    event_type: str  # HANDOFF_RECOMMENDED, HANDOFF_ACCEPTED, SESSION_CREATED, SESSION_ACTIVATED, CLARIFICATION_REQUESTED, CLARIFICATION_RECEIVED, TOOL_STARTED, TOOL_COMPLETED, TOOL_FAILED, SPECIALIST_RESPONSE, SESSION_PAUSED, MAYA_RESUMED
    timestamp: datetime = Field(default_factory=utc_now)
    input_text: Optional[str] = None
    raw_input: Optional[str] = None
    normalized_input: Optional[str] = None
    interpreted_request: Optional[str] = None
    intent: Optional[str] = None
    action: Optional[str] = None
    observation: Optional[Dict[str, Any]] = None
    tool_name: Optional[str] = None
    tool_arguments: Optional[Dict[str, Any]] = None
    tool_result: Optional[Dict[str, Any]] = None
    outcome: Optional[str] = None
