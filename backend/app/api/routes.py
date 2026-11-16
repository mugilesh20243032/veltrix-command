import logging
import json
import os
from backend.app.events.run_events import run_scope
from backend.app.security.dependencies import LOCAL_OWNER, Principal, current_principal, require_admin
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form, Body, WebSocket, WebSocketDisconnect, Response
from typing import List, Dict, Any, Optional
from sqlmodel import Session, select
from backend.app.config import settings
from backend.app.models.entities import Agent, Task, Event, RecoveryAttempt, Meeting, Report, AgentMemory
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.runtime import AgentRuntime
from backend.app.services.llm_provider import global_llm_provider
from backend.app.tasks.manager import global_task_manager
from backend.app.events.bus import global_event_bus
from backend.app.memory.manager import global_memory_manager
from backend.app.voice.engine import global_voice_engine
from backend.app.voice.livekit_service import global_livekit_vad_service
from backend.app.meetings.council import global_council_engine

logger = logging.getLogger(__name__)

def get_session():
    from backend.app.main import get_db_session
    with get_db_session() as session:
        yield session

# Router initialization
agents_router = APIRouter(prefix="/agents", tags=["Agents"])
tasks_router = APIRouter(prefix="/tasks", tags=["Tasks"])
events_router = APIRouter(prefix="/events", tags=["Events"])
system_router = APIRouter(prefix="/system", tags=["System"])
conversations_router = APIRouter(prefix="/conversations", tags=["Conversations"])
council_router = APIRouter(prefix="/council", tags=["Council & Meetings"])
reports_router = APIRouter(prefix="/reports", tags=["Reports"])
voice_router = APIRouter(prefix="/voice", tags=["Voice Engine"])
memory_router = APIRouter(prefix="/memory", tags=["Memory"])

# --- Agents API ---
@agents_router.get("", response_model=List[Agent])
def list_agents(session: Session = Depends(get_session)):
    agents = session.exec(select(Agent)).all()
    if not agents:
        global_agent_registry.sync_to_db(session)
        agents = session.exec(select(Agent)).all()
    return agents

@agents_router.get("/{agent_key}")
def get_agent(agent_key: str, session: Session = Depends(get_session)):
    agent = session.exec(select(Agent).where(Agent.agent_key == agent_key.lower())).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    definition = global_agent_registry.get_agent_definition(agent_key)
    return {"agent": agent, "definition": definition}

@agents_router.get("/{agent_key}/health")
def get_agent_health(agent_key: str, session: Session = Depends(get_session)):
    agent = session.exec(select(Agent).where(Agent.agent_key == agent_key.lower())).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "agent_key": agent.agent_key,
        "name": agent.name,
        "health": agent.health,
        "status": agent.status,
        "last_active_at": agent.last_active_at
    }

# --- Tasks API ---
@tasks_router.get("", response_model=List[Task])
def list_tasks(session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    return session.exec(select(Task).where(Task.user_id == _run_owner(principal)).order_by(Task.created_at.desc())).all()

@tasks_router.post("")
async def create_task(payload: Dict[str, Any], session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    title = payload.get("title", "New Task")
    description = payload.get("description", "")
    assigned_to = payload.get("assigned_to")
    task = await global_task_manager.create_task(
        session=session,
        title=title,
        description=description,
        assigned_to=assigned_to,
        user_id=_run_owner(principal)
    )
    return task

@tasks_router.get("/{task_id}")
def get_task(task_id: str, session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    task = session.exec(select(Task).where(Task.task_id == task_id, Task.user_id == _run_owner(principal))).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task

@tasks_router.delete("")
async def clear_all_tasks(session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    count = await global_task_manager.clear_all_tasks(session, user_id=_run_owner(principal))
    return {"status": "success", "message": f"Cleared all {count} tasks", "deleted_count": count}

@tasks_router.delete("/{task_id}")
async def delete_task(task_id: str, session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    success = await global_task_manager.delete_task(session, task_id, user_id=_run_owner(principal))
    if not success:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "success", "message": f"Task {task_id} deleted successfully", "task_id": task_id}

# --- Events API ---
@events_router.get("", dependencies=[Depends(require_admin)])      # the platform event log has no owner column and carries every user's activity
def list_events(limit: int = 50, session: Session = Depends(get_session)):
    events = session.exec(select(Event).order_by(Event.created_at.desc()).limit(limit)).all()
    if not events:
        events = [e.dict() for e in global_event_bus.history[-limit:]]
    return events

# --- System API ---
@system_router.get("/health")
def system_health():
    return {"status": "HEALTHY", "version": settings.VERSION, "organization": settings.ORGANIZATION_NAME}

@system_router.get("/telemetry")
def system_telemetry():
    return global_llm_provider.get_telemetry()

# --- Global Session Memory & Sticky Connection State backed by SessionManager ---
from backend.app.sessions import global_session_manager
SESSION_CONNECTED_AGENTS = global_session_manager.connected_agents_view
SESSION_CONVERSATION_HISTORY = global_session_manager.conversation_history_view

# --- Conversations Router using LangGraph Workflow ---
def _own_session(session_id: str, principal) -> None:
    """A conversation session belongs to whoever started it. Anyone else gets the same answer as for a session that does not
    exist, so session ids cannot be probed."""
    if not global_session_manager.claim(session_id, _run_owner(principal)):
        raise HTTPException(status_code=404, detail="Session not found")


@conversations_router.post("/reset")
def reset_conversation_session(payload: Dict[str, Any] = Body(...), principal: Principal = Depends(current_principal)):
    """Explicitly resets conversation state, active specialist session, and pending handoffs for a specific session."""
    old_session_id = payload.get("session_id")
    if old_session_id:
        old_session_id = str(old_session_id).strip()
        _own_session(old_session_id, principal)
        global_session_manager.reset_session(old_session_id)

    import uuid
    new_session_id = f"sess_{uuid.uuid4().hex}"
    logger.info(f"🔄 [SESSION RESET] Session '{old_session_id}' state purged. Initialized fresh session '{new_session_id}' with Maya.")
    return {
        "status": "SUCCESS",
        "current_agent": "maya",
        "old_session_id": old_session_id,
        "new_session_id": new_session_id,
        "message": f"Session '{old_session_id}' state successfully reset to Maya."
    }

@conversations_router.get("/handoff/pending")
def get_pending_handoff(session_id: str, principal: Principal = Depends(current_principal)):
    """Retrieves authoritative server-side pending handoff for a session."""
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id required")
    _own_session(session_id.strip(), principal)
    pending = global_session_manager.get_pending_handoff(session_id.strip())
    return {
        "session_id": session_id,
        "pending_handoff": pending.dict() if pending else None
    }

def _approved_tools(payload) -> list:
    """Tool names the user approved for this request. Only strings, bounded, from the request body."""
    raw = payload.get("approved_tools") if isinstance(payload, dict) else None
    return [t for t in raw if isinstance(t, str) and len(t) < 64][:10] if isinstance(raw, list) else []


def _approvals_required(tool_outputs) -> list:
    """Tools that did not run because they need the user's approval first."""
    if not isinstance(tool_outputs, dict):
        return []
    from backend.app.tools.registry import get_spec
    out = []
    for name, result in tool_outputs.items():
        if isinstance(result, dict) and result.get("status") == "approval_required":
            spec = get_spec(name)
            out.append({"tool": name, "label": spec.label if spec else name, "kind": spec.kind if spec else "write",
                        "prompt": result.get("approval_prompt", ""), "preview": result.get("preview", "")})
    return out


def _split_tool_outputs(tool_outputs):
    """(tools that really ran, tools that were requested but unavailable). An unavailable tool did not run."""
    if not isinstance(tool_outputs, dict):
        return [], []
    ran, unavailable = [], []
    for name, result in tool_outputs.items():
        (unavailable if isinstance(result, dict) and result.get("status") in ("unavailable", "approval_required", "needs_input", "blocked") else ran).append(name)
    return ran, unavailable


def _is_admin(principal) -> bool:
    """Direct calls (no HTTP) act as the local owner, who is the administrator of a local install."""
    return principal.is_local_owner or principal.plan == "owner" if isinstance(principal, Principal) else True


def _run_owner(principal) -> str:
    """Who owns a run's events. Code that calls a route function directly (no HTTP, so no dependency injection)
    acts as the local owner."""
    return principal.user_id if isinstance(principal, Principal) else LOCAL_OWNER.user_id


@conversations_router.post("/handoff/accept")
async def accept_specialist_handoff(payload: Dict[str, Any], principal: Principal = Depends(current_principal)):
    """
    Authoritative server-side validation and acceptance of a pending specialist handoff.
    Consumes pending handoff, activates AgentSession, executes specialist intro and initial task.
    """
    session_id = str(payload.get("session_id", "")).strip()
    handoff_id = payload.get("handoff_id")
    target_agent = str(payload.get("target_agent", "")).strip().lower()

    if not session_id:
        raise HTTPException(status_code=400, detail="session_id required")
    _own_session(session_id, principal)

    pending = global_session_manager.get_pending_handoff(session_id)
    if not pending:
        # Check if already active
        active_sess = global_session_manager.get_active_specialist_session(session_id)
        if active_sess and (not target_agent or active_sess.agent_key == target_agent):
            return {
                "status": "ALREADY_ACTIVE",
                "session_id": session_id,
                "agent_key": active_sess.agent_key,
                "message": f"Specialist session for {active_sess.agent_key} is already active."
            }
        raise HTTPException(status_code=404, detail="No pending handoff found or handoff already consumed.")

    if target_agent and pending.target_agent != target_agent:
        raise HTTPException(status_code=400, detail=f"Target agent mismatch: expected {pending.target_agent}, got {target_agent}")

    if handoff_id and pending.handoff_id != handoff_id:
        raise HTTPException(status_code=400, detail="Handoff ID mismatch or expired.")

    # Consume pending handoff and create active specialist session
    agent_session = global_session_manager.accept_pending_handoff(pending.handoff_id)
    SESSION_CONNECTED_AGENTS[session_id] = agent_session.agent_key

    # Execute specialist intro turn via LangGraph
    from backend.app.agents.graph import langgraph_agentic_workflow
    history = SESSION_CONVERSATION_HISTORY.get(session_id, [])

    initial_state = {
        "session_id": session_id,
        "user_input": f"Connect me to {agent_session.agent_key.capitalize()}.",
        "current_agent": agent_session.agent_key,
        "target_agent": agent_session.agent_key,
        "intent": "EXPLICIT_HANDOFF",
        "maya_intro": f"Connecting you with {agent_session.agent_key.capitalize()} right now.",
        "agent_response": "",
        "tool_outputs": {},
        "maya_silent_audit": None,
        "recommended_agents": [],
        "conversation_history": history,
        "inherited_task": agent_session.original_request,
        "maya_interpretation": agent_session.maya_interpretation,
        "is_handoff_intro": True
    }

    with run_scope(_run_owner(principal), session_id, payload.get("run_id"), agent=agent_session.agent_key,
                   summary=f"Connect to {agent_session.agent_key}", approved=_approved_tools(payload), is_admin=_is_admin(principal)) as run:
        final_state = await langgraph_agentic_workflow.ainvoke(initial_state)
        run.agent = str(final_state.get("current_agent") or agent_session.agent_key).lower()

    active_agent = final_state.get("current_agent", agent_session.agent_key).lower()
    target_def = global_agent_registry.get_agent_definition(active_agent)
    agent_name = target_def.get("name", active_agent.capitalize()) if target_def else active_agent.capitalize()
    agent_response = final_state.get("agent_response", "")

    # Update conversation history
    SESSION_CONVERSATION_HISTORY[session_id].append({"speaker": "User", "role": "user", "message": f"Connect me to {agent_name}."})
    SESSION_CONVERSATION_HISTORY[session_id].append({"speaker": agent_name, "role": "assistant", "message": agent_response})
    if len(SESSION_CONVERSATION_HISTORY[session_id]) > 20:
        SESSION_CONVERSATION_HISTORY[session_id] = SESSION_CONVERSATION_HISTORY[session_id][-20:]

    tool_outputs = final_state.get("tool_outputs", {})
    tools_ran, tools_unavailable = _split_tool_outputs(tool_outputs)

    return {
        "status": "ACCEPTED",
        "run_id": run.run_id,
        "session_id": session_id,
        "speaker": agent_name,
        "speaker_key": active_agent,
        "message": agent_response,
        "routed_to": active_agent,
        "emotion": final_state.get("emotion", "warm_empathic"),
        "maya_intro": final_state.get("maya_intro"),
        "tool_outputs": tool_outputs,
        "tools_ran": tools_ran,
        "tools_executed": tools_ran,
        "tools_unavailable": tools_unavailable,
        "approvals_required": _approvals_required(tool_outputs),
        "agent_thinking": final_state.get("agent_thinking", f"Activated specialist session for {agent_name}."),
        "agent_session_id": agent_session.session_id,
        "inherited_task": agent_session.original_request
    }

@conversations_router.post("")
async def converse_with_maya(payload: Dict[str, Any], session: Session = Depends(get_session),
                             principal: Principal = Depends(current_principal)):
    raw_transcript = payload.get("raw_transcript") or payload.get("message", "").strip()
    user_input = payload.get("message", "").strip()
    session_id = payload.get("session_id")
    if not session_id or not str(session_id).strip():
        import uuid
        session_id = f"sess_{uuid.uuid4().hex}"
    else:
        session_id = str(session_id).strip()

    if not user_input:
        raise HTTPException(status_code=400, detail="Message required")
    _own_session(session_id, principal)

    from backend.app.agents.graph import langgraph_agentic_workflow

    connected_agent_override = None
    inherited_task = None
    maya_interpretation = None
    is_handoff_intro = False

    if payload.get("action") == "accept_handoff":
        pending = global_session_manager.get_pending_handoff(session_id)
        if pending:
            agent_session = global_session_manager.accept_pending_handoff(pending.handoff_id)
            connected_agent_override = agent_session.agent_key
            user_input = f"Connect me to {agent_session.agent_key.capitalize()}."
            inherited_task = agent_session.original_request
            maya_interpretation = agent_session.maya_interpretation
            is_handoff_intro = True

    if not is_handoff_intro and payload.get("connected_agent"):
        connected_agent_override = payload.get("connected_agent")

    if connected_agent_override and str(connected_agent_override).strip():
        SESSION_CONNECTED_AGENTS[session_id] = str(connected_agent_override).strip().lower()

    current_connected = SESSION_CONNECTED_AGENTS.get(session_id, "maya")
    history = SESSION_CONVERSATION_HISTORY.get(session_id, [])

    initial_state = {
        "session_id": session_id,
        "user_input": user_input,
        "raw_user_input": raw_transcript,
        "normalized_user_input": None,
        "current_agent": connected_agent_override if is_handoff_intro else current_connected,
        "target_agent": connected_agent_override if is_handoff_intro else "maya",
        "intent": "EXPLICIT_HANDOFF" if is_handoff_intro else "RECOMMENDATION",
        "inherited_task": inherited_task,
        "maya_interpretation": maya_interpretation,
        "is_handoff_intro": is_handoff_intro,
        "maya_intro": None,
        "agent_response": "",
        "tool_outputs": {},
        "maya_silent_audit": None,
        "recommended_agents": [],
        "conversation_history": history
    }

    with run_scope(_run_owner(principal), session_id, payload.get("run_id"), agent=current_connected,
                   summary=user_input, approved=_approved_tools(payload), is_admin=_is_admin(principal)) as run:
        final_state = await langgraph_agentic_workflow.ainvoke(initial_state)
        run.agent = str(final_state.get("current_agent") or current_connected).lower()

    # Persist active connected agent in session state for STICKY session handoff
    active_agent = final_state.get("current_agent", "maya").lower()
    SESSION_CONNECTED_AGENTS[session_id] = active_agent

    target_def = global_agent_registry.get_agent_definition(active_agent)
    agent_name = target_def.get("name", active_agent.capitalize()) if target_def else active_agent.capitalize()
    agent_response = final_state.get("agent_response", "")

    # Persist turn in conversation history (keep last 10 turns) using normalized text for coherent context
    stored_user_msg = final_state.get("normalized_user_input") or user_input
    if session_id not in SESSION_CONVERSATION_HISTORY:
        SESSION_CONVERSATION_HISTORY[session_id] = []
    SESSION_CONVERSATION_HISTORY[session_id].append({"speaker": "User", "role": "user", "message": stored_user_msg})
    SESSION_CONVERSATION_HISTORY[session_id].append({"speaker": agent_name, "role": "assistant", "message": agent_response})
    if len(SESSION_CONVERSATION_HISTORY[session_id]) > 20:
        SESSION_CONVERSATION_HISTORY[session_id] = SESSION_CONVERSATION_HISTORY[session_id][-20:]

    tool_outputs = final_state.get("tool_outputs", {})
    tools_ran, tools_unavailable = _split_tool_outputs(tool_outputs)

    active_agent_session = global_session_manager.get_active_specialist_session(session_id)
    pending_handoff = global_session_manager.get_pending_handoff(session_id)

    target_agent_routed = final_state.get("target_agent") or active_agent

    return {
        "run_id": run.run_id,
        "session_id": session_id,
        "speaker": agent_name,
        "speaker_key": active_agent,       # who actually wrote this reply; routed_to may be a specialist Maya is only recommending
        "message": agent_response,
        "routed_to": str(target_agent_routed).lower(),
        "raw_transcript": final_state.get("raw_user_input") or raw_transcript,
        "normalized_transcript": final_state.get("normalized_user_input") or user_input,
        "interpreted_request": final_state.get("interpreted_request"),
        "conversational_intent": (final_state.get("conversational_intent_data") or {}).get("intent"),
        "emotion": final_state.get("emotion", "warm_empathic"),
        "maya_intro": final_state.get("maya_intro"),
        "maya_silent_audit": final_state.get("maya_silent_audit"),
        "recommended_agents": final_state.get("recommended_agents", []),
        "tool_outputs": tool_outputs,
        "tools_ran": tools_ran,
        "tools_executed": tools_ran,
        "tools_unavailable": tools_unavailable,
        "approvals_required": _approvals_required(tool_outputs),
        "agent_thinking": final_state.get("agent_thinking", "Analyzing domain context and evaluating conversation memory."),
        "pending_handoff": pending_handoff.model_dump() if pending_handoff else None,
        "agent_session_id": active_agent_session.session_id if active_agent_session else None,
        "specialist_debrief": final_state.get("maya_debrief"),
        "execution_steps": [
            "🔍 Intent Classification & Domain Handoff",
            "🧠 Memory Graph & Knowledge Retrieval",
            f"🌐 3-Query Paraphrased Web Search ({', '.join(tools_ran) if tools_ran else 'Neural Inference'})",
            "✨ Synthesizing Spoken Domain Response"
        ]
    }

@conversations_router.post("/agent")
async def sync_connected_agent(payload: Dict[str, Any], principal: Principal = Depends(current_principal)):
    session_id = str(payload.get("session_id", "")).strip()
    agent_key = str(payload.get("connected_agent", "maya")).strip().lower()
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id required")
    _own_session(session_id, principal)
    SESSION_CONNECTED_AGENTS[session_id] = agent_key
    logger.info(f"[SESSION SYNC] Session '{session_id}' connected agent synced to: {agent_key}")
    return {"status": "success", "session_id": session_id, "connected_agent": agent_key}

# --- Council & Meetings API ---
@council_router.get("/meetings", response_model=List[Meeting])
def list_meetings(session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    return session.exec(select(Meeting).where(Meeting.user_id == _run_owner(principal)).order_by(Meeting.created_at.desc())).all()

@council_router.post("/conduct")
async def conduct_council_meeting(payload: Dict[str, Any], session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    topic = payload.get("topic", "VELTRIX Strategic Alignment")
    meeting = await global_council_engine.conduct_weekly_council(session, topic=topic, user_id=_run_owner(principal))
    return meeting

# --- Reports API ---
@reports_router.get("/daily", response_model=List[Report])
def list_daily_reports(session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    return session.exec(select(Report).where(Report.user_id == _run_owner(principal)).order_by(Report.created_at.desc())).all()

@reports_router.post("/daily/generate")
async def generate_daily_report(session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    report = await global_council_engine.generate_daily_briefing(session, user_id=_run_owner(principal))
    return report

# --- Voice Engine & STT/TTS API ---
@voice_router.post("/synthesize")
async def synthesize_voice_endpoint(payload: Dict[str, Any]):
    text = payload.get("text", "").strip()
    agent_key = payload.get("agent_key", "maya").strip().lower()
    emotion = payload.get("emotion")
    if not text:
        raise HTTPException(status_code=400, detail="Text is required for voice synthesis")
    from backend.app.voice.tts_service import global_tts_service
    audio_bytes = await global_tts_service.synthesize_speech_audio(text, agent_key=agent_key, emotion=emotion)
    if audio_bytes:
        media_type = "audio/wav" if audio_bytes[:4] == b"RIFF" else "audio/mpeg"
        return Response(content=audio_bytes, media_type=media_type)
    return {"status": "fallback", "detail": "Neural audio unavailable, fallback to browser"}

@voice_router.post("/transcribe")
async def transcribe_audio(file: UploadFile = File(...), session_id: Optional[str] = Form(None)):
    audio_bytes = await file.read()
    from backend.app.voice.stt_service import global_stt_service
    res = await global_stt_service.transcribe_audio_file(
        audio_bytes,
        filename=file.filename or "voice.wav",
        session_id=session_id or "voice_session"
    )
    return res

@voice_router.websocket("/stream")
async def voice_stream_websocket(websocket: WebSocket):
    await websocket.accept()
    from backend.app.voice.stt_service import global_stt_service
    audio_buffer = bytearray()
    session_id = "ws_voice_session"

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if "bytes" in message and message["bytes"]:
                audio_buffer.extend(message["bytes"])
            elif "text" in message and message["text"]:
                try:
                    data = json.loads(message["text"])
                    action = data.get("action", "")
                    if "session_id" in data:
                        session_id = data["session_id"]
                    
                    if action == "finalize":
                        if len(audio_buffer) > 0:
                            try:
                                res = await global_stt_service.transcribe_audio_file(
                                    bytes(audio_buffer),
                                    filename="stream.wav",
                                    session_id=session_id
                                )
                                await websocket.send_json({
                                    "type": "final_transcript",
                                    "status": res.get("status", "success"),
                                    "reason": res.get("reason", ""),
                                    "raw_transcript": res.get("raw_transcript", ""),
                                    "normalized_transcript": res.get("normalized_transcript", ""),
                                    "language": res.get("language", "en"),
                                    "processing_ms": res.get("processing_ms", 0),
                                    "model": res.get("model", ""),
                                    "device": res.get("device", ""),
                                    "compute_type": res.get("compute_type", ""),
                                    "confidence_score": res.get("confidence_score", 1.0)
                                })
                            except Exception as stt_err:
                                logger.error(f"[VOICE WS] STT transcription failed: {stt_err}")
                                await websocket.send_json({
                                    "type": "error",
                                    "message": f"STT failed: {stt_err}"
                                })
                            audio_buffer.clear()
                        else:
                            model_info = getattr(global_stt_service, "_loaded_model_info", {})
                            await websocket.send_json({
                                "type": "final_transcript",
                                "raw_transcript": "",
                                "normalized_transcript": "",
                                "language": "en",
                                "processing_ms": 0,
                                "model": model_info.get("model", getattr(global_stt_service, "model_name", "Systran/faster-distil-whisper-medium.en")),
                                "device": model_info.get("device", getattr(global_stt_service, "device", "cpu")),
                                "compute_type": model_info.get("compute_type", getattr(global_stt_service, "compute_type", "int8")),
                                "confidence_score": 0.0
                            })
                    elif action == "reset":
                        audio_buffer.clear()
                        await websocket.send_json({"type": "status", "status": "buffer_cleared"})
                except json.JSONDecodeError:
                    pass
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.warning(f"[VOICE WS] Error in stream: {e}")



# --- Search & Research Gateway API ---
search_router = APIRouter(prefix="/search", tags=["Search"])
research_router = APIRouter(prefix="/research", tags=["Research"])
documents_router = APIRouter(prefix="/documents", tags=["Documents"])

@search_router.get("")
def search_gateway(q: str = Query(...), category: str = "general", limit: int = 10):
    from backend.app.services.search_service import global_search_service
    results = global_search_service.search(q, category=category, max_results=limit)
    return {"query": q, "category": category, "count": len(results), "results": results}

@research_router.get("/academic")
def academic_search_gateway(q: str = Query(...), limit: int = 5):
    from backend.app.services.academic_service import global_academic_service
    papers = global_academic_service.search_academic(q, max_results=limit)
    return {"query": q, "count": len(papers), "papers": papers}

@documents_router.post("/parse")
def parse_document_gateway(payload: Dict[str, Any], principal: Principal = Depends(current_principal)):
    """Parse a file the caller put in their own workspace. Any other path (the server's own files, another user's folder) is refused."""
    from backend.app.services.document_service import global_document_service
    from backend.app.tools.impl._common import ToolBlocked, ToolNeedsInput, resolve_readable
    try:
        file_path = resolve_readable(str(payload.get("file_path", "")), user_id=_run_owner(principal))
    except (ToolBlocked, ToolNeedsInput) as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found in your workspace.")     # never echo a server path
    return global_document_service.parse_document(file_path)

@system_router.get("/health")
def system_health_status():
    from backend.app.config import settings
    from backend.app.services.llm_gateway import global_llm_gateway
    return {
        "status": "healthy",
        "env": settings.ENV,
        "llm_gateway": global_llm_gateway.get_gateway_status(),
        "database": "postgresql_pgvector_active",
        "redis": "active",
        "search": "searxng_ddg_active"
    }

@voice_router.get("/livekit/token")
def get_livekit_vad_token(identity: str = "user", room: str = "maya_voice_room", principal: Principal = Depends(current_principal)):
    owner = _run_owner(principal)
    if owner != LOCAL_OWNER.user_id:
        # A signed-in user is who their token says, in a room of their own; they cannot claim another identity or join another's room.
        identity, room = owner, f"{room}-{owner}"
    token = global_livekit_vad_service.generate_token(room_name=room, identity=identity)
    return {"token": token, "identity": identity, "room": room, "vad_enabled": True}

# --- Memory API ---
@memory_router.get("/{agent_key}")
def query_agent_memory(agent_key: str, query: str = "", limit: int = 5, session: Session = Depends(get_session),
                       principal: Principal = Depends(current_principal)):
    memories = global_memory_manager.search_memories(session, agent_key, query, limit, user_id=_run_owner(principal))
    return memories

# --- Continuous Knowledge Intelligence API ---
knowledge_router = APIRouter(prefix="/knowledge", tags=["Knowledge Intelligence"])

@knowledge_router.get("")
def query_knowledge_base(q: str = "", category: Optional[str] = None, limit: int = 10, session: Session = Depends(get_session),
                         principal: Principal = Depends(current_principal)):
    from backend.app.knowledge.manager import global_knowledge_manager
    items = global_knowledge_manager.query_knowledge(session, query=q, category=category, limit=limit, user_id=_run_owner(principal))
    return {"query": q, "count": len(items), "items": [i.model_dump() for i in items]}

@research_router.post("/deep")
async def trigger_deep_research(payload: Dict[str, Any], session: Session = Depends(get_session), principal: Principal = Depends(current_principal)):
    query = payload.get("query", "").strip()
    agent_key = payload.get("agent_key", "aria")
    if not query:
        raise HTTPException(status_code=400, detail="Query is required for deep research.")
    from backend.app.research.engine import global_research_engine
    result = await global_research_engine.run_deep_research(session, query, originating_agent=agent_key, user_id=_run_owner(principal))
    return result

@voice_router.get("/telemetry", dependencies=[Depends(require_admin)])
def get_voice_telemetry(session: Session = Depends(get_session)):
    from backend.app.models.entities import STTTelemetry
    logs = session.exec(select(STTTelemetry).order_by(STTTelemetry.created_at.desc()).limit(20)).all()
    return logs

