from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from sqlmodel import SQLModel, Field, Column, JSON
import uuid

def generate_uuid() -> str:
    return str(uuid.uuid4())

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class User(SQLModel, table=True):
    __tablename__ = "users"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    email: str = Field(unique=True, index=True)
    password_hash: str
    display_name: Optional[str] = Field(default=None)
    plan: str = Field(default="free", index=True)  # free | pro | team | owner
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=utc_now)
    last_login_at: Optional[datetime] = Field(default=None)


class Agent(SQLModel, table=True):
    __tablename__ = "agents"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    agent_key: str = Field(unique=True, index=True) # e.g. "maya", "atlas", "phoenix", "aria"
    name: str = Field(index=True)
    role: str
    department: str = Field(index=True)
    personality: str
    system_prompt: str
    capabilities: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    tools: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    autonomy_level: int = Field(default=1) # 0 to 4
    status: str = Field(default="IDLE", index=True) # IDLE, WORKING, WAITING, RECOVERING, FAILED, PAUSED
    health: str = Field(default="HEALTHY") # HEALTHY, DEGRADED, UNHEALTHY
    current_task_id: Optional[str] = Field(default=None)
    last_active_at: datetime = Field(default_factory=utc_now)
    created_at: datetime = Field(default_factory=utc_now)

class Objective(SQLModel, table=True):
    """A goal with key results, owned by one user (the OKR tracker tool reads and writes these)."""
    __tablename__ = "objectives"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    owner: str = Field(index=True)
    title: str
    key_results: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))  # [{"text", "progress"}]
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Task(SQLModel, table=True):
    __tablename__ = "tasks"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    task_id: str = Field(unique=True, index=True) # e.g. TASK-001
    title: str = Field(index=True)
    description: str
    created_by: str = Field(default="user") # "user" or "maya" or agent_id
    assigned_to: Optional[str] = Field(default=None, index=True) # agent_key
    project_id: Optional[str] = Field(default="default_project")
    status: str = Field(default="CREATED", index=True) # CREATED, QUEUED, ASSIGNED, IN_PROGRESS, WAITING, BLOCKED, FAILED, RECOVERING, COMPLETED, CANCELLED
    priority: int = Field(default=1) # 1 (Low) to 5 (Critical)
    dependencies: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    parent_task_id: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    result: Optional[str] = Field(default=None)
    error: Optional[str] = Field(default=None)
    retry_count: int = Field(default=0)
    user_id: str = Field(default="local", index=True)  # owner; "local" is the single-user / platform owner

class Event(SQLModel, table=True):
    __tablename__ = "events"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    event_type: str = Field(index=True) # agent.started, task.created, task.failed, recovery.started, etc.
    source: str = Field(index=True) # agent_key, system, backend
    payload: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utc_now, index=True)

class AgentMemory(SQLModel, table=True):
    __tablename__ = "agent_memories"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    agent_key: str = Field(index=True)
    session_id: str = Field(index=True)
    memory_type: str = Field(default="interaction") # interaction, fact, outcome, knowledge
    content: str
    vector_id: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)
    user_id: str = Field(default="local", index=True)  # owner; "local" is the single-user / platform owner

class Meeting(SQLModel, table=True):
    __tablename__ = "meetings"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str
    meeting_type: str = Field(default="WEEKLY_COUNCIL")
    chair_agent: str = Field(default="maya")
    participants: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    transcript: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    summary: Optional[str] = Field(default=None)
    action_items: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    user_id: str = Field(default="local", index=True)  # owner; "local" is the single-user / platform owner
    created_at: datetime = Field(default_factory=utc_now)

class Report(SQLModel, table=True):
    __tablename__ = "reports"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str
    report_type: str = Field(default="DAILY_BRIEFING")
    author_agent: str = Field(default="maya")
    content: str
    sources: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    user_id: str = Field(default="local", index=True)  # owner; "local" is the single-user / platform owner
    created_at: datetime = Field(default_factory=utc_now)

class RecoveryAttempt(SQLModel, table=True):
    __tablename__ = "recovery_attempts"
    
    id: str = Field(default_factory=generate_uuid, primary_key=True)
    task_id: str = Field(index=True)
    agent_key: str = Field(index=True)
    failure_reason: str
    strategy_used: str # RETRY, RESET_CONTEXT, REPROMPT, REASSIGN, RESTART
    success: bool = Field(default=False)
    details: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=utc_now)

class KnowledgeItem(SQLModel, table=True):
    __tablename__ = "knowledge_items"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    title: str = Field(index=True)
    claim: str
    content: str
    category: str = Field(default="CURRENT", index=True) # PERMANENT, CURRENT, EXPERIENCE, USER_PREFERENCE, PROJECT, ORGANIZATIONAL
    knowledge_type: str = Field(default="ORGANIZATIONAL", index=True)
    
    # Temporal & Freshness Metadata
    created_at: datetime = Field(default_factory=utc_now, index=True)
    published_at: Optional[datetime] = Field(default=None)
    retrieved_at: datetime = Field(default_factory=utc_now)
    last_verified_at: datetime = Field(default_factory=utc_now)
    valid_from: Optional[datetime] = Field(default=None)
    valid_until: Optional[datetime] = Field(default=None)
    freshness_policy: str = Field(default="tech_news") # breaking_news, ai_models, tech_news, science, research_papers, tech_docs, tech_stable, historical
    
    # Verification & Quality
    confidence: float = Field(default=0.9, index=True) # 0.0 to 1.0
    verification_status: str = Field(default="VERIFIED", index=True) # UNVERIFIED, VERIFIED, CONTRADICTED, DEPRECATED
    source: str = Field(default="Web Search")
    source_quality: str = Field(default="LEVEL_1") # LEVEL_1 (Official/Paper), LEVEL_2 (Established), LEVEL_3 (Blogs/Github), LEVEL_4 (SEO/Unknown)
    source_url: Optional[str] = Field(default=None)
    
    # Provenance
    research_run_id: Optional[str] = Field(default=None, index=True)
    originating_agent: str = Field(default="aria", index=True)
    provenance_metadata: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    vector_id: Optional[str] = Field(default=None)
    user_id: str = Field(default="local", index=True)  # who wrote it; only PLATFORM_OWNER ("platform") items are shared

PLATFORM_OWNER = "platform"   # knowledge the platform itself produces (background routines); every account may read it.
# "local" is NOT shared: it is the single-user owner (AUTH_MODE=off), whose searches hold their private questions.

class KnowledgeGraphEdge(SQLModel, table=True):
    __tablename__ = "knowledge_graph_edges"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    subject_id: str = Field(index=True)
    subject_name: str = Field(index=True)
    predicate: str = Field(index=True) # created_by, successor_of, documented_by, contradicts, relates_to
    object_id: str = Field(index=True)
    object_name: str = Field(index=True)
    confidence: float = Field(default=1.0)
    created_at: datetime = Field(default_factory=utc_now)

class ResearchRun(SQLModel, table=True):
    __tablename__ = "research_runs"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    query: str
    mode: str = Field(default="DEEP_RESEARCH") # QUICK_SEARCH, DEEP_RESEARCH
    status: str = Field(default="COMPLETED") # RESEARCHING, SEARCHING, READING, VERIFYING, SYNTHESIZING, COMPLETED, FAILED
    originating_agent: str = Field(default="aria")
    subtasks: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    extracted_claims: List[Dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    synthesis_report: Optional[str] = Field(default=None)
    user_id: str = Field(default="local", index=True)  # owner; "local" is the single-user / platform owner
    created_at: datetime = Field(default_factory=utc_now)

class STTTelemetry(SQLModel, table=True):
    __tablename__ = "stt_telemetry"

    id: str = Field(default_factory=generate_uuid, primary_key=True)
    session_id: str = Field(index=True)
    audio_duration_seconds: float = Field(default=0.0)
    stt_latency_seconds: float = Field(default=0.0)
    raw_transcript: str
    corrected_transcript: str
    confidence_score: float = Field(default=1.0)
    correction_applied: bool = Field(default=False)
    original_entity: Optional[str] = Field(default=None)
    corrected_entity: Optional[str] = Field(default=None)
    stt_provider: str = Field(default="faster-whisper-gpu")
    created_at: datetime = Field(default_factory=utc_now)

